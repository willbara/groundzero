"""Model benchmark on the CPU profile under the emulated target limits.

For each candidate in config/models.toml ([[candidates]], file must exist) this starts a chat
llama-server on a spare port (pinned cores + RAM cap, as scripts/llama.sh does), runs extraction and
the support check over the 10 fixture stories that have facts, and reports:

  gate %        quotes that pass the gate (verified / all proposed)
  facts/art     verified facts per article sent
  s/art         seconds per article from llama-server's own timings (prompt + generation)
  peak RSS      the model server's high-water resident memory (VmHWM)
  daily cost    cap × articles per story × s/art, against the schedule

Writes tests/golden/bench/latest.json (+ a dated copy) and prints a table. The Pipeline view reads
latest.json; these numbers replace the demo's invented BENCH list.

    uv run python scripts/bench.py                    # all candidates, CPU profile
    uv run python scripts/bench.py --only qwen3-1.7b-q4_k_m
    uv run python scripts/bench.py --gpu              # optional extra GPU columns (needs the GPU build)
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from gz import repo  # noqa: E402
from gz.config import get_config  # noqa: E402
from gz.db import Database  # noqa: E402
from gz.llm.client import LlamaClient  # noqa: E402
from gz.llm.prompts import v1 as prompt  # noqa: E402
from gz.llm.services import LLM  # noqa: E402
from gz.pipeline import facts_job  # noqa: E402
from gz.pipeline.digest import Settings, derive  # noqa: E402
from gz.pipeline.extract import ExtractOptions  # noqa: E402
from gz.seed import seed_fixture  # noqa: E402

OUT = ROOT / "tests" / "golden" / "bench"
BENCH_PORT = 8091
SCHEDULE_RUNS = {"Every 30 min": 48, "Hourly": 24, "Every 3 hours": 8}


def vm_hwm_mb(pid: int) -> float | None:
    try:
        for line in Path(f"/proc/{pid}/status").read_text().splitlines():
            if line.startswith("VmHWM:"):
                return int(line.split()[1]) / 1024
    except OSError:
        return None
    return None


def server_pid(tag: str) -> int | None:
    p = ROOT / "data" / "run" / f"chat{tag}.pid"
    if not p.exists():
        return None
    pid = int(p.read_text().strip())
    # systemd-run/taskset exec the server, but look for a llama-server child just in case
    kids = subprocess.run(["pgrep", "-P", str(pid)], capture_output=True, text=True).stdout.split()
    for k in [str(pid), *kids]:
        try:
            if "llama-server" in Path(f"/proc/{k}/cmdline").read_text():
                return int(k)
        except OSError:
            pass
    return pid


async def wait_ready(c: LlamaClient, timeout_s: float = 300) -> None:
    t0 = time.time()
    while time.time() - t0 < timeout_s:
        st = await c.status()
        if st.ok:
            return
        await asyncio.sleep(1)
    raise SystemExit(f"{c.base} did not become ready in {timeout_s:.0f}s")


async def measure(chat: LlamaClient, name: str, file: str, no_think: bool, profile: str, cap: int,
                  pid: int | None = None) -> dict:
    """Extraction + support check over the fixture stories that have facts, on a ready chat server."""
    cfg = get_config()
    st = await chat.status()
    with tempfile.TemporaryDirectory() as d:
        db = Database(Path(d) / "bench.db")
        seed_fixture(db)
        with db.tx() as c:
            fact_ids = [r[0] for r in c.execute("SELECT DISTINCT story_id FROM facts")]
            c.execute("DELETE FROM facts")
        c = db.conn
        result = derive(repo.list_stories(c), repo.list_articles(c), repo.list_feeds(c), Settings())
        stories = [result.stories[s] for s in fact_ids if s in result.stories]
        llm = LLM(chat=chat, embed_client=chat, embedder=None)  # type: ignore[arg-type]  # no diff stage here
        opt = ExtractOptions(model=st.model or name, trunc=1000, max_tokens=cfg.chat.max_tokens,
                             temperature=cfg.chat.temperature, seed=cfg.chat.seed, no_think=no_think,
                             slot_ctx=st.n_ctx or cfg.chat.ctx, parallel=st.slots or 1)
        log_lines: list[str] = []
        t0 = time.time()
        jobs = await facts_job.do_extract(db, llm, opt, stories, {f.id: f for f in repo.list_feeds(c)}, None,
                                          lambda h, level="info": log_lines.append(h))
        wall = time.time() - t0
        counts = facts_job.do_verify(db, jobs, None, lambda h, level="info": log_lines.append(h))
        n_art, avg_ms, p_ms, g_ms, gen_tok, ok = c.execute(
            "SELECT COUNT(*), AVG(prompt_ms+gen_ms), SUM(prompt_ms), SUM(gen_ms), SUM(completion_tokens), SUM(ok) "
            "FROM llm_calls WHERE kind='extract'").fetchone()
        sched = SCHEDULE_RUNS.get(repo.settings_get(c).get("schedule", "Hourly"), 24)
    proposed = sum(counts.values())
    per_story = n_art / max(1, len(jobs))
    s_art = (avg_ms or 0) / 1000
    pct = lambda k: round(100 * counts[k] / proposed, 1) if proposed else 0.0  # noqa: E731
    return {
        "model": name, "file": file, "profile": profile, "n_ctx": st.n_ctx,
        "stories": len(stories), "articles": n_art, "failed_calls": n_art - (ok or 0),
        "verified_pct": pct("verified"), "moved_pct": pct("moved"), "dropped_pct": pct("dropped"),
        "facts_per_article": round(counts["verified"] / max(1, n_art), 2),
        "sec_per_article": round(s_art, 2),
        "prompt_share": round(p_ms / max(1, p_ms + g_ms), 3) if p_ms is not None else None,
        "gen_tok_s": round(gen_tok / (g_ms / 1000), 1) if g_ms else None,
        "peak_rss_gb": round((vm_hwm_mb(pid) or 0) / 1024, 2) if pid else None,
        "wall_s": round(wall, 1),
        "daily": {"cap": cap, "articles_per_story": round(per_story, 2), "seconds": round(cap * per_story * s_art),
                  "runs_per_day": sched},
        "warnings": [h for h in log_lines if "truncated" in h or "failed" in h],
    }


async def bench_one(cand, profile: str, cap: int) -> dict:
    """Start the candidate on a spare port (CPU profile + target emulation), measure, stop it."""
    cfg = get_config()
    tag = "-bench"
    env = {**os.environ, "GZ_CHAT_MODEL": os.path.expanduser(cand.path), "GZ_CHAT_URL": f"http://127.0.0.1:{BENCH_PORT}",
           "GZ_RUN_TAG": tag, "GZ_PROFILE": profile}
    subprocess.run([str(ROOT / "scripts" / "llama.sh"), "start", "chat"], env=env, check=True)
    chat = LlamaClient(f"http://127.0.0.1:{BENCH_PORT}", cfg.chat.timeout_s)
    try:
        await wait_ready(chat)
        return await measure(chat, cand.name, Path(cand.path).name, cand.no_think, profile, cap, server_pid(tag))
    finally:
        await chat.aclose()
        subprocess.run([str(ROOT / "scripts" / "llama.sh"), "stop", "chat"], env=env, check=False)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--gpu", action="store_true", help="also run each candidate on the GPU build")
    ap.add_argument("--cap", type=int, default=10)
    args = ap.parse_args()
    cfg = get_config()
    cands = [c for c in cfg.candidates if not args.only or c.name in args.only]
    missing = [c.name for c in cands if not Path(os.path.expanduser(c.path)).exists()]
    cands = [c for c in cands if c.name not in missing]
    if missing:
        print("skipping (model file not found):", ", ".join(missing))
    if not cands:
        raise SystemExit("no candidate model files found; see [[candidates]] in config/models.toml")
    rows = []
    for c in cands:
        for profile in ["cpu"] + (["gpu"] if args.gpu else []):
            print(f"… {c.name} [{profile}]", flush=True)
            rows.append(asyncio.run(bench_one(c, profile, args.cap)))
    stamp = time.strftime("%Y%m%d-%H%M")
    out = {"when": stamp, "prompt_version": prompt.VERSION, "emulation": cfg.emulate.model_dump(),
           "budget_gb": cfg.budget.total_ram_gb, "rows": rows}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "latest.json").write_text(json.dumps(out, indent=1) + "\n")
    (OUT / f"bench-{stamp}.json").write_text(json.dumps(out, indent=1) + "\n")
    print(f"\n{'model':32} {'prof':4} {'gate%':>6} {'facts/art':>9} {'s/art':>7} {'RSS GB':>7} {'daily':>8}")
    for r in rows:
        print(f"{r['model']:32} {r['profile']:4} {r['verified_pct']:>6.1f} {r['facts_per_article']:>9.2f} "
              f"{r['sec_per_article']:>7.1f} {r['peak_rss_gb']:>7.2f} {r['daily']['seconds'] / 60:>6.0f} m")
    print(f"\nwrote {(OUT / 'latest.json').relative_to(ROOT)}")


if __name__ == "__main__":
    main()
