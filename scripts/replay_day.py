"""Time a day of the live extraction trial's model work on a chat server ( T: "time a full day's articles").

    scripts/llama.sh start chat                      # CPU profile: the i5-8500T emulation (pinned cores, RAM cap)
    uv run python scripts/replay_day.py --start 2026-11-26T19:22:34Z --hours 24 [--out times.json]

Every extraction call the trial made in the window (data/inbox-trial/extractions.jsonl: the article text it sent) is
sent again, built as `extract.extract_story` builds it, one at a time as on the target. Each story's latest saved
facts in the window are then put through today's group check (one or two asks per match). Calls the trial answered
from a saved result are not repeated, as they cost nothing then either. Prints the model time per step and in all.
Reads the inbox only for feed names; writes nothing.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sqlite3
import sys
import time
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from gz.config import get_config  # noqa: E402
from gz.llm import prompts, schema, services  # noqa: E402
from gz.pipeline import groupcheck  # noqa: E402
from gz.pipeline.extract import ExtractOptions  # noqa: E402
from gz.time import parse_iso, to_iso  # noqa: E402


@dataclass
class _Art:
    id: int
    feed: str
    title: str
    text: str
    at: object


async def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--start", required=True)
    ap.add_argument("--hours", type=float, default=24)
    ap.add_argument("--record", default=str(ROOT / "data" / "inbox-trial" / "extractions.jsonl"))
    ap.add_argument("--db", default=str(ROOT / "data" / "inbox.db"))
    ap.add_argument("--out")
    a = ap.parse_args()
    start = parse_iso(a.start)
    end = to_iso(start + timedelta(hours=a.hours))
    recs = [r for r in map(json.loads, Path(a.record).read_text(encoding="utf-8").splitlines())
            if a.start <= r["at"] < end]
    c = sqlite3.connect(f"file:{a.db}?mode=ro", uri=True)
    names = dict(c.execute("SELECT id, name FROM feeds"))
    llm = services.build(get_config())
    st = await llm.chat.status()
    if not st.ok:
        sys.exit(f"chat server {llm.chat.base} is {st.state}: scripts/llama.sh start chat")
    opt = ExtractOptions(model="replay")
    pv = prompts.active()
    facts_schema = schema.facts_schema(pv.FIELDS, pv.MAX_FACTS)
    out = {"extract": [], "group_check": []}
    t_all = time.perf_counter()
    for i, rec in enumerate(recs, 1):
        for art in rec["articles"]:
            if art.get("reused") or art.get("error"):
                continue
            body = f"{art['title']}\n\n{art['text']}"
            t0 = time.perf_counter()
            cut, _, _ = await llm.chat.truncate(body, opt.trunc)
            title, _, text = cut.partition("\n\n")
            messages = pv.messages(names.get(art["feed"], art["feed"]), title, text)
            res = await llm.chat.chat(messages, schema=facts_schema, max_tokens=opt.max_tokens,
                                      temperature=opt.temperature, seed=opt.seed, no_think=opt.no_think)
            out["extract"].append({"article": art["id"], "s": round(time.perf_counter() - t0, 2),
                                   "prompt_tokens": res.timings.prompt_tokens, "completion_tokens": res.timings.completion_tokens})
        print(f"{i}/{len(recs)} {rec['story_id']}: {len(out['extract'])} extraction calls, "
              f"{sum(x['s'] for x in out['extract']) / 60:.1f} min so far", flush=True)
    latest = {}
    for rec in recs:  # the group check runs on each saved version; the last one in the window stands for the day
        latest[rec["story_id"]] = rec
    sem = asyncio.Semaphore(1)
    for sid, rec in latest.items():
        arts = [_Art(int(x["id"]), x["feed"], x["title"], x["text"], parse_iso(x["published_at"])) for x in rec["articles"]]
        asked = groupcheck.asked_about(rec["facts"], arts)
        t0 = time.perf_counter()
        verdict = await groupcheck.check(llm.chat, asked, sem)
        groups = verdict["groups"].values()
        out["group_check"].append({"story": sid, "matches": len(asked), "asks": sum(len(v["asks"]) for v in groups),
                                   "errors": sum(bool(v.get("error")) for v in groups),
                                   "s": round(time.perf_counter() - t0, 2)})
    await llm.aclose()
    ext = sum(x["s"] for x in out["extract"])
    gc = sum(x["s"] for x in out["group_check"])
    print(f"\nwindow {a.start} + {a.hours:g} h: {len(recs)} saved extractions, {len(latest)} stories")
    print(f"extraction: {len(out['extract'])} calls, {ext / 60:.1f} min, {ext / max(1, len(out['extract'])):.1f} s per call")
    print(f"group check: {sum(x['matches'] for x in out['group_check'])} matches, "
          f"{sum(x['asks'] for x in out['group_check'])} asks, {gc / 60:.1f} min, "
          f"{sum(x['errors'] for x in out['group_check'])} failed")
    print(f"model time in all: {(ext + gc) / 60:.1f} min (wall {(time.perf_counter() - t_all) / 60:.1f} min)")
    if a.out:
        Path(a.out).write_text(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
