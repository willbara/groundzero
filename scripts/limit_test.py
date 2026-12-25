"""Item limit 5 vs 8, scored on what the page shows: today's extraction, support check, diff and
group check, on copies of a database, for stories no earlier step used. Only the limit and the output cap differ
(640 vs 1024 tokens, as the first test, docs/research/TRIAL.md item 10).

    scripts/llama.sh start chat     # GZ_PROFILE=gpu
    uv run python scripts/limit_test.py data/gz.db OUT_DIR [--n 40] [--seeds 42 43 44] [--skip-dir DIR ...]

Stories: 3+ independent sources in the page's window, no saved facts, none in a --skip-dir's run.json, every
article first seen before the final-test cut-off, most sources first. Writes OUT_DIR/{limit}-{seed}.json:
per story the matched groups the page would show, counts and model output sizes. The database is never written.
"""
from __future__ import annotations

import argparse
import asyncio
import copy
import json
import shutil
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
from gz.llm import prompts, services  # noqa: E402
from gz.pipeline import facts_job  # noqa: E402
from gz.pipeline.verify import check_lines  # noqa: E402

CUTOFF = datetime(2026, 12, 2, 6, 0, tzinfo=UTC)


async def no_summary(*a, **k):
    return facts_job.summary.Draft(result={"v": "skipped", "lines": []})


async def one_run(master: Path, ids: list[str], limit: int, seed: int, out: Path) -> None:
    pv = prompts.active()
    pv.SYSTEM, pv.MAX_FACTS = pv.build_system(max_facts=limit), limit
    cfg = config.get_config()
    llm = services.build(cfg)
    with tempfile.TemporaryDirectory() as tmp:
        dst = Path(tmp) / "run.db"
        shutil.copyfile(master, dst)
        with closing(Database(dst)) as db:
            c = db.conn
            c.execute("DELETE FROM model_outputs")  # every answer is asked for, so each seed is its own run
            snap = snapshot(c)
            stories = [snap.result.stories[i] for i in ids if i in snap.result.stories]
            feeds = {f.id: f for f in repo.list_feeds(c)}
            opt = await facts_job.options(llm, cfg, user_settings.load(c))
            opt.seed, opt.max_tokens = seed, 640 if limit == 5 else 1024
            t0 = time.perf_counter()
            jobs = await facts_job.do_extract(db, llm, opt, stories, feeds, None, lambda *a, **k: None)
            t_ext = time.perf_counter() - t0
            facts_job.do_verify(db, jobs, None, lambda *a, **k: None)
            await facts_job.do_diff(db, llm, jobs, None, opt.model, lambda *a, **k: None)
            saved = repo.story_facts_raw(c, [j.story.id for j in jobs])
            rows = {}
            for j in jobs:
                f = saved.get(j.story.id, ({}, None))[0]
                if not f:
                    continue
                page = check_lines(copy.deepcopy(f), j.story.arts, require_check=True, verify_rows=False)
                calls = j.result.articles
                rows[j.story.id] = {
                    "title": j.story.title,
                    "groups": [[[x["o"], x["t"]] for x in r["lines"]] for r in page["shared"]],
                    "voices": len(page["unique"]), "claims": len(page["claims"]),
                    "items": [len(a.items) for a in calls], "out_tokens": [a.completion_tokens for a in calls],
                    "cut_off": sum(a.cut_off for a in calls),
                    "rows": {k: sum(1 for r in j.rows if r["status"] == k) for k in ("verified", "moved", "dropped")}}
    out.write_text(json.dumps({"limit": limit, "seed": seed, "extract_s": round(t_ext, 1), "stories": rows},
                              indent=1, ensure_ascii=False))
    print(f"limit {limit} seed {seed}: {len(rows)} stories, "
          f"{sum(len(r['groups']) for r in rows.values())} groups shown, {t_ext:.0f}s extraction", flush=True)


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("db")
    ap.add_argument("out")
    ap.add_argument("--n", type=int, default=40)
    ap.add_argument("--seeds", type=int, nargs="*", default=[42, 43, 44])
    ap.add_argument("--skip-dir", nargs="*", default=[])
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    facts_job.summary.draft = no_summary  # not what is measured; keeps the runs to the extraction's own work
    skip = {s["story"] for d in a.skip_dir for s in json.loads((Path(d) / "run.json").read_text())["stories"]}
    with tempfile.TemporaryDirectory() as tmp:
        master = Path(tmp) / "master.db"
        src = sqlite3.connect(f"file:{a.db}?mode=ro", uri=True)
        with closing(sqlite3.connect(master)) as d:
            src.backup(d)
        src.close()
        with closing(Database(master)) as db:
            c = db.conn
            used = {r[0] for r in c.execute("SELECT story_id FROM story_facts")} | skip
            snap = snapshot(c)
            late = {x.story for x in snap.articles if x.first_seen_at and x.first_seen_at >= CUTOFF}
            pool = [d for d in snap.result.stories.values()
                    if d.indep >= 3 and d.id not in used and d.id not in late]
            pool.sort(key=lambda d: (-d.indep, -len(d.feeds), d.first))
            ids = [d.id for d in pool[:a.n]]
        (out / "stories.json").write_text(json.dumps(ids))
        print(f"{len(ids)} of {len(pool)} unused stories with 3+ sources", flush=True)
        for seed in a.seeds:
            for limit in (5, 8):
                await one_run(master, ids, limit, seed, out / f"{limit}-{seed}.json")


if __name__ == "__main__":
    asyncio.run(main())
