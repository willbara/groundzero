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
latest.json.

    uv run python scripts/bench.py --corpus data/corpus.db   # all candidates, CPU profile
    uv run python scripts/bench.py --corpus data/corpus.db --only qwen3-1.7b-q4_k_m
    uv run python scripts/bench.py --corpus data/corpus.db --gpu   # optional extra GPU columns (needs the GPU build)

    uv run python scripts/build_corpus.py             # once: snapshot of live feeds -> data/corpus.db
    uv run python scripts/bench.py --corpus data/corpus.db --per-feed 3
        # same extraction + gate over real full-text articles (up to 3 per feed), the same for every model;
        # every proposed fact and its verdict goes to data/bench/facts-<model>.json for reading side by side
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import shutil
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
from gz.llm import prompts  # noqa: E402
from gz.llm.client import LlamaClient  # noqa: E402
from gz.llm.services import LLM  # noqa: E402
from gz.pipeline import facts_job  # noqa: E402
from gz.pipeline.digest import Settings, derive  # noqa: E402
from gz.pipeline.extract import ExtractOptions, pick_articles  # noqa: E402
from gz.seed import seed_fixture  # noqa: E402

OUT = ROOT / "tests" / "golden" / "bench"
BENCH_PORT = 8091
STACK_OVERHEAD_GB = 0.35   # embed server (~0.2 GB RSS) + app (~0.1 GB RSS), measured 2026-11-24
SCHEDULE_RUNS = {"Every 30 min": 48, "Hourly": 24, "Every 3 hours": 8}


def model_path(p: str) -> Path:
    q = Path(os.path.expanduser(p))
    return q if q.is_absolute() else ROOT / q


def vm_hwm_mb(pid: int) -> float | None:
    try:
        for line in Path(f"/proc/{pid}/status").read_text().splitlines():
            if line.startswith("VmHWM:"):
                return int(line.split()[1]) / 1024
    except OSError:
        return None
    return None


def rss_split_gb(pid: int) -> tuple[float | None, float | None]:
    """(anonymous, file-backed) resident GB now. Anonymous is what the process really holds (heap, KV, compute
    buffers); file-backed is mostly the memory-mapped model, which the OS can reclaim under a cgroup cap."""
    try:
        v = {ln.split(":")[0]: int(ln.split()[1]) for ln in Path(f"/proc/{pid}/status").read_text().splitlines()
             if ln.startswith(("RssAnon", "RssFile"))}
        return round(v["RssAnon"] / 1048576, 2), round(v["RssFile"] / 1048576, 2)
    except (OSError, KeyError):
        return None, None


def fit(peak_gb: float | None, soft: float, hard: float) -> str:
    """Whole-stack verdict from the chat server's peak RSS plus the embed server and app (measured ~0.25 + 0.1 GB).
    Peak RSS counts mapped model pages, so this is the conservative reading."""
    if peak_gb is None:
        return "unknown"
    total = peak_gb + STACK_OVERHEAD_GB
    return "under soft" if total <= soft else ("over soft, under hard" if total <= hard else "over hard")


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


def sample_corpus_stories(result, feeds: dict, hint: set[str], per_feed: int, min_chars: int = 600) -> list:
    """Stories whose lead pick is a real full-text article, at most `per_feed` per outlet, in a fixed order.
    Capping per outlet keeps one prolific feed from deciding the result."""
    chosen: dict[str, list] = {}
    for sid in sorted(result.stories):
        d = result.stories[sid]
        picks, _ = pick_articles(d, feeds, hint)
        if not picks or picks[0].quality != "F" or len(picks[0].text) < min_chars:
            continue
        lst = chosen.setdefault(picks[0].feed, [])
        if len(lst) < per_feed:
            lst.append(d)
    return [d for fid in sorted(chosen) for d in chosen[fid]]


def vsuffix(profile: str = "cpu") -> str:
    """Results for the baseline prompt on the CPU keep their plain names. Other prompt versions get `-<version>`
    and the GPU build gets `-gpu`, so a bench never overwrites the run it is compared against (GPU output
    differs in the last digits from the CPU's, so the two are kept apart)."""
    v, seed = prompts.active().VERSION, get_config().chat.seed
    return ("" if v == "v1" else f"-{v}") + ("-gpu" if profile == "gpu" else "") + ("" if seed == 42 else f"-s{seed}")


def dump_facts(c, name: str, profile: str = "cpu") -> None:
    rows = [dict(r) for r in c.execute(
        "SELECT f.story_id, f.article_id, f.feed_id, a.title, f.kind, f.status, f.drop_reason, f.text, f.quote, f.who "
        "FROM facts f JOIN articles a ON a.id=f.article_id ORDER BY f.article_id, f.ord")]
    d = ROOT / "data" / "bench"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"facts-{name}{vsuffix(profile)}.json").write_text(json.dumps(rows, indent=1, ensure_ascii=False) + "\n")


async def measure(chat: LlamaClient, name: str, file: str, no_think: bool, profile: str, cap: int,
                  pid: int | None = None, corpus: Path | None = None, per_feed: int = 3,
                  seed_fx=None) -> dict:
    """Extraction + support check on a ready chat server: over real full-text articles sampled from a database built
    by scripts/build_corpus.py (`corpus`), or over the stories in `seed_fx` (fixture-shaped data, for tests)."""
    cfg = get_config()
    st = await chat.status()
    with tempfile.TemporaryDirectory() as d:
        if corpus:
            for suffix in ("", "-wal", "-shm"):
                if Path(f"{corpus}{suffix}").exists():
                    shutil.copyfile(f"{corpus}{suffix}", Path(d) / f"bench.db{suffix}")
            db = Database(Path(d) / "bench.db")
            with db.tx() as c:
                c.execute("DELETE FROM facts")
            fact_ids = None
        else:
            if seed_fx is None:
                raise SystemExit("bench needs --corpus: build one with scripts/build_corpus.py")
            db = Database(Path(d) / "bench.db")
            seed_fixture(db, fx=seed_fx)
            with db.tx() as c:
                fact_ids = [r[0] for r in c.execute("SELECT DISTINCT story_id FROM facts")]
                c.execute("DELETE FROM facts")
        c = db.conn
        result = derive(repo.list_stories(c), repo.list_articles(c), repo.list_feeds(c), Settings())
        if corpus:
            stories = sample_corpus_stories(result, {f.id: f for f in repo.list_feeds(c)}, facts_job.paywall_hint(db),
                                            per_feed)
        else:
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
        reasons = {r[0] or "ok": r[1] for r in c.execute(
            "SELECT CASE WHEN status='verified' THEN NULL WHEN status='moved' THEN 'moved' ELSE drop_reason END, "
            "COUNT(*) FROM facts GROUP BY 1")}
        in_tok = c.execute("SELECT AVG(prompt_tokens) FROM llm_calls WHERE kind='extract' AND ok=1").fetchone()[0]
        dump_facts(c, name, profile)
        anon, filemap = rss_split_gb(pid) if pid else (None, None)
    proposed = sum(counts.values())
    per_story = n_art / max(1, len(jobs))
    s_art = (avg_ms or 0) / 1000
    pct = lambda k: round(100 * counts[k] / proposed, 1) if proposed else 0.0  # noqa: E731
    return {
        "model": name, "file": file, "profile": profile, "n_ctx": st.n_ctx,
        "stories": len(stories), "articles": n_art, "corpus": bool(corpus), "reasons": reasons,
        "avg_prompt_tokens": round(in_tok or 0), "failed_calls": n_art - (ok or 0),
        "verified_pct": pct("verified"), "moved_pct": pct("moved"), "dropped_pct": pct("dropped"),
        "facts_per_article": round(counts["verified"] / max(1, n_art), 2),
        "sec_per_article": round(s_art, 2),
        "prompt_share": round(p_ms / max(1, p_ms + g_ms), 3) if p_ms is not None else None,
        "gen_tok_s": round(gen_tok / (g_ms / 1000), 1) if g_ms else None,
        "peak_rss_gb": round((vm_hwm_mb(pid) or 0) / 1024, 2) if pid else None,
        "anon_gb": anon, "file_gb": filemap,
        "fit": fit(round((vm_hwm_mb(pid) or 0) / 1024, 2) if pid else None, cfg.budget.soft_ram_gb, cfg.budget.hard_ram_gb),
        "wall_s": round(wall, 1),
        "daily": {"cap": cap, "articles_per_story": round(per_story, 2), "seconds": round(cap * per_story * s_art),
                  "runs_per_day": sched},
        "warnings": [h for h in log_lines if "truncated" in h or "failed" in h],
    }


async def bench_one(cand, profile: str, cap: int, corpus: Path | None = None, per_feed: int = 3,
                    port: int = BENCH_PORT, no_reasoning_format: bool = False) -> dict:
    """Start the candidate on a spare port (CPU profile + target emulation), measure, stop it."""
    cfg = get_config()
    tag = "-bench" if port == BENCH_PORT else f"-bench{port}"  # own pid and log files per parallel run
    env = {**os.environ, "GZ_CHAT_MODEL": str(model_path(cand.path)), "GZ_CHAT_URL": f"http://127.0.0.1:{port}",
           "GZ_RUN_TAG": tag, "GZ_PROFILE": profile, "GZ_REASONING": "off" if cand.no_think else "on",
           "GZ_EMULATE": "1", "GZ_EMULATE_CPUS": cfg.emulate.cpus, "GZ_EMULATE_MEMORY_MAX_GB": str(cfg.emulate.memory_max_gb),
           "GZ_EMULATE_SPEED_PCT": os.environ.get("GZ_EMULATE_SPEED_PCT", str(cfg.emulate.speed_pct))}
    subprocess.run([str(ROOT / "scripts" / "llama.sh"), "start", "chat"], env=env, check=True)
    chat = LlamaClient(f"http://127.0.0.1:{port}", cfg.chat.timeout_s)
    chat.reasoning_format_none = not no_reasoning_format
    try:
        await wait_ready(chat)
        return await measure(chat, cand.name, model_path(cand.path).name, cand.no_think, profile, cap, server_pid(tag),
                             corpus=corpus, per_feed=per_feed)
    finally:
        await chat.aclose()
        subprocess.run([str(ROOT / "scripts" / "llama.sh"), "stop", "chat"], env=env, check=False)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--gpu", action="store_true", help="also run each candidate on the GPU build")
    ap.add_argument("--max-tokens", type=int, help="output token limit (default [chat] max_tokens); a prompt that allows more facts needs more")
    ap.add_argument("--seed", type=int, help="sampling seed (default [chat] seed, 42); other seeds add -s<seed> to the output names")
    ap.add_argument("--gpu-only", action="store_true", help="run on the GPU build only (fast prompt A/B); writes *-gpu files")
    ap.add_argument("--cap", type=int, default=10)
    ap.add_argument("--corpus", help="database from scripts/build_corpus.py: bench real full-text articles")
    ap.add_argument("--per-feed", type=int, default=3, help="with --corpus: max articles per feed")
    ap.add_argument("--prompt", help="prompt version to bench (a module in gz/llm/prompts/); default: [chat] prompt")
    ap.add_argument("--cpus", help="taskset core list for this run (default [emulate] cpus); give parallel runs disjoint sets, e.g. 6-11")
    ap.add_argument("--port", type=int, default=BENCH_PORT, help="port for this run's server; parallel runs need different ports")
    ap.add_argument("--mem-gb", type=float, help="memory cap for this run (default [emulate] memory_max_gb); the cap is shared by runs in parallel")
    ap.add_argument("--no-reasoning-format", action="store_true",
                    help="omit reasoning_format: none on schema calls; needed for LFM2.5 (grammar sampler fails with it). "
                         "The server already starts with --reasoning off, so the thinking block closes at once")
    args = ap.parse_args()
    cfg = get_config()
    if args.prompt:
        prompts.get(args.prompt)  # fail now, not after the first server start
        cfg.chat.prompt = args.prompt
    if args.seed is not None:
        cfg.chat.seed = args.seed
    if args.max_tokens:
        cfg.chat.max_tokens = args.max_tokens
    if args.cpus:
        cfg.emulate.cpus = args.cpus
    if args.mem_gb:
        cfg.emulate.memory_max_gb = args.mem_gb
    pver = prompts.active().VERSION
    corpus = (ROOT / args.corpus) if args.corpus else None
    if corpus is None:
        raise SystemExit("bench needs --corpus: build one with scripts/build_corpus.py")
    if corpus and not corpus.exists():
        raise SystemExit(f"{args.corpus} not found: run scripts/build_corpus.py first")
    cands = [c for c in cfg.candidates if not args.only or c.name in args.only]
    missing = [c.name for c in cands if not model_path(c.path).exists()]
    cands = [c for c in cands if c.name not in missing]
    if missing:
        print("skipping (model file not found):", ", ".join(missing))
    if not cands:
        raise SystemExit("no candidate model files found; see [[candidates]] in config/models.toml")
    rows = []
    for c in cands:
        for profile in (["gpu"] if args.gpu_only else ["cpu"] + (["gpu"] if args.gpu else [])):
            print(f"… {c.name} [{profile}]", flush=True)
            rows.append(asyncio.run(bench_one(c, profile, args.cap, corpus, args.per_feed, args.port,
                                                  args.no_reasoning_format)))
    stamp = time.strftime("%Y%m%d-%H%M")
    latest = OUT / f"latest{vsuffix('gpu' if args.gpu_only else 'cpu')}.json"
    if args.only and latest.exists():
        # A partial run (--only) updates its own rows and keeps the others from the same corpus and prompt.
        prev = json.loads(latest.read_text())
        if prev.get("corpus") == args.corpus and prev.get("prompt_version") == pver:
            key = lambda r: (r["model"], r["profile"])  # noqa: E731
            fresh = {key(r) for r in rows}
            rows = [r for r in prev["rows"] if key(r) not in fresh] + rows
    out = {"when": stamp, "prompt_version": pver, "emulation": cfg.emulate.model_dump(),
           "soft_gb": cfg.budget.soft_ram_gb, "hard_gb": cfg.budget.hard_ram_gb, "cache_ram_mb": cfg.chat.cache_ram_mb, "corpus": args.corpus, "rows": rows}
    OUT.mkdir(parents=True, exist_ok=True)
    latest.write_text(json.dumps(out, indent=1) + "\n")
    (OUT / f"bench-{stamp}{vsuffix('gpu' if args.gpu_only else 'cpu')}.json").write_text(json.dumps(out, indent=1) + "\n")
    print(f"\n{'model':32} {'prof':4} {'arts':>4} {'fail':>4} {'gate%':>6} {'drop%':>6} {'facts/art':>9} {'s/art':>7} {'RSS GB':>7} {'anon':>5} {'daily':>8}  fit")
    for r in rows:
        print(f"{r['model']:32} {r['profile']:4} {r['articles']:>4} {r['failed_calls']:>4} {r['verified_pct']:>6.1f} "
              f"{r['dropped_pct']:>6.1f} {r['facts_per_article']:>9.2f} "
              f"{r['sec_per_article']:>7.1f} {r['peak_rss_gb']:>7.2f} {r['anon_gb'] or 0:>5.1f} {r['daily']['seconds'] / 60:>6.0f} m  {r['fit']}")
    print(f"\nwrote {latest.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
