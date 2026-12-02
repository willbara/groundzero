"""The story summary's test on new stories: today's extraction, support check, group
check and summary, run on a copy of a database, for stories no earlier step used; then what is needed to judge it.

    scripts/llama.sh start chat     # GZ_PROFILE=gpu for speed
    uv run python scripts/summary_test.py data/inbox.db OUT_DIR [--n 70] [--min-sources 3]

Stories: 3+ independent sources (by default) in the page's window, none with saved facts in the database (the
tuning set), every article first seen before the final-test cut-off, most sources first. Writes OUT_DIR/
run.json (per story: the lines the model was given, the saved summary, the baseline pick, timings) and
OUT_DIR/log.txt. The copy is thrown away; the database is never written.

Baseline (no model): the matched lines, newest first, then the newest other lines, up to 3, from 2+ outlets.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import re
import sqlite3
import sys
import tempfile
import time
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from gz import config, repo  # noqa: E402
from gz import settings as user_settings  # noqa: E402
from gz.api.state import snapshot  # noqa: E402
from gz.db import Database  # noqa: E402
from gz.llm import services  # noqa: E402
from gz.pipeline import facts_job, summary  # noqa: E402
from gz.pipeline.verify import check_lines  # noqa: E402

CUTOFF = datetime(2026, 12, 2, 6, 0, tzinfo=UTC)


def baseline(lines: list[dict], arts) -> list[dict]:
    at = {a.id: a.at for a in arts}
    newest = lambda xs: sorted(xs, key=lambda x: at.get(x["a"]), reverse=True)  # noqa: E731
    pick = newest([x for x in lines if x["k"] == "matched"])[:3]
    for x in newest([x for x in lines if x["k"] != "matched"]):
        if len(pick) >= 3:
            break
        if len({y["o"] for y in pick}) < 2 or len(pick) < 2 or x["o"] not in {y["o"] for y in pick}:
            pick.append(x)
    return pick if len(pick) >= 2 and len({x["o"] for x in pick}) >= 2 else []


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("db")
    ap.add_argument("out")
    ap.add_argument("--n", type=int, default=70)
    ap.add_argument("--min-sources", type=int, default=3)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    logs: list[str] = []

    def log(html: str, level: str = "info") -> None:
        logs.append(re.sub(r"<[^>]+>", "", html))
        print(logs[-1], flush=True)

    cfg = config.get_config()
    llm = services.build(cfg)
    with tempfile.TemporaryDirectory() as tmp:
        src = sqlite3.connect(f"file:{a.db}?mode=ro", uri=True)
        dst = Path(tmp) / "copy.db"
        with closing(sqlite3.connect(dst)) as d:
            src.backup(d)
        src.close()
        with closing(Database(dst)) as db:
            c = db.conn
            used = {r[0] for r in c.execute("SELECT story_id FROM story_facts")}
            snap = snapshot(c)
            late = {a.story for a in snap.articles if a.first_seen_at and a.first_seen_at >= CUTOFF}
            stories = [d for d in snap.result.stories.values()
                       if d.indep >= a.min_sources and d.id not in used and d.id not in late]
            stories.sort(key=lambda d: (-d.indep, -len(d.feeds), d.first))
            stories = stories[:a.n]
            log(f"{len(stories)} stories with {a.min_sources}+ independent sources, never extracted, before the cut-off")
            feeds = {f.id: f for f in repo.list_feeds(c)}
            names = {f.id: f.name for f in feeds.values()}
            opt = await facts_job.options(llm, cfg, user_settings.load(c))
            t0 = time.perf_counter()
            jobs = await facts_job.do_extract(db, llm, opt, stories, feeds, None, log)
            t_extract = time.perf_counter() - t0
            facts_job.do_verify(db, jobs, None, log)
            await facts_job.do_diff(db, llm, jobs, None, opt.model, log)
            saved = repo.story_facts_raw(c, [j.story.id for j in jobs])
            rows = []
            for j in jobs:
                d = j.story
                f = saved.get(d.id, ({}, None))[0]
                if not f:
                    continue
                shown = check_lines(json.loads(json.dumps(f)), d.arts, require_check=True, verify_rows=False)
                lines = summary.lines_of(shown, d.arts)
                rows.append({"story": d.id, "title": d.title, "indep": d.indep, "articles": len(j.result.picks),
                             "extract_s": round(j.result.seconds, 1),
                             "input": summary.prompt_text(d.title, lines, names, d.arts), "lines": lines,
                             "summary": f.get("summary"), "baseline": baseline(lines, d.arts),
                             "names": names_of(lines, names)})
    (out / "run.json").write_text(json.dumps({"extract_s": round(t_extract, 1), "model": opt.model, "stories": rows},
                                             indent=1, ensure_ascii=False, default=str))
    (out / "log.txt").write_text("\n".join(logs))
    print(f"wrote {len(rows)} stories to {out / 'run.json'}")


def names_of(lines, names):
    return {x["o"]: names.get(x["o"], x["o"]) for x in lines}


if __name__ == "__main__":
    asyncio.run(main())
