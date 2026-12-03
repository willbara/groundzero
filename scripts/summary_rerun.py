"""Send the summary request of each story in a summary_test.py run again, exactly as frozen, and check the reply with
today's code: for repeat runs (does the same input give the same card?) and for timing on the target CPU emulation.

    uv run python scripts/summary_rerun.py RUN.json OUT.json [--limit N]

One call at a time, as on the target. Writes per story: the card, the seconds and the token counts.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from gz import config  # noqa: E402
from gz.llm import services  # noqa: E402
from gz.pipeline import summary  # noqa: E402


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("run")
    ap.add_argument("out")
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    run = json.loads(Path(a.run).read_text())
    version = run.get("summary_version", "sum1")
    todo = [s for s in run["stories"] if len(s["lines"]) >= 2 and len({x["o"] for x in s["lines"]}) >= 2]
    if a.limit:
        todo = todo[:a.limit]
    llm = services.build(config.get_config())
    out = []
    for s in todo:
        msgs = [{"role": "system", "content": summary.prompt_for(version)}, {"role": "user", "content": s["input"]}]
        t0 = time.perf_counter()
        res = await llm.chat.chat(msgs, schema=summary.SCHEMA, max_tokens=summary.MAX_TOKENS,
                                  temperature=summary.TEMPERATURE, seed=summary.SEED, no_think=True)
        card = summary.build(res.data if isinstance(res.data, dict) else {}, s["lines"], version)
        if version == summary.CANDIDATE:
            card = await summary.remove_repeated_sentences(card, llm.embedder.embed_texts)
        sec = time.perf_counter() - t0
        out.append({"story": s["story"], "seconds": round(sec, 2), "timings": res.timings, "card": card})
        print(f"{s['story']:8} {card['form'] if card['lines'] else 'none':7} {sec:6.1f}s", flush=True)
    Path(a.out).write_text(json.dumps(out, indent=1, ensure_ascii=False, default=str))


if __name__ == "__main__":
    asyncio.run(main())
