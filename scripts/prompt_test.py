"""Extraction prompts compared on what the page shows: today's extraction, support check, diff and
group check, on copies of a database, for stories no earlier step used. Only the prompt version differs; the output
cap is [chat] max_tokens. scripts/limit_test.py is the same test for the item limit.

    scripts/llama.sh start chat     # GZ_PROFILE=gpu
    uv run python scripts/prompt_test.py data/gz.db OUT_DIR --prompts v4l8 v13 [--n 40] [--seeds 42 43 44]
                                     [--skip-dir DIR ...]

Stories: 3+ independent sources in the page's window, no saved facts, none in a --skip-dir's run.json or
stories.json, every article first seen before the final-test cut-off, most sources first. Writes OUT_DIR/{prompt}-{seed}.json:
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


async def one_run(master: Path, ids: list[str], version: str, seed: int, out: Path) -> None:
    cfg = config.get_config()
    cfg.chat.prompt = version
    prompts.get(version)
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
            opt.seed = seed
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
    out.write_text(json.dumps({"arm": version, "seed": seed, "extract_s": round(t_ext, 1), "stories": rows},
                              indent=1, ensure_ascii=False))
    print(f"{version} seed {seed}: {len(rows)} stories, "
          f"{sum(len(r['groups']) for r in rows.values())} groups shown, {t_ext:.0f}s extraction", flush=True)


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("db")
    ap.add_argument("out")
    ap.add_argument("--prompts", nargs="+", required=True)
    ap.add_argument("--n", type=int, default=40)
    ap.add_argument("--seeds", type=int, nargs="*", default=[42, 43, 44])
    ap.add_argument("--skip-dir", nargs="*", default=[])
    ap.add_argument("--window", type=int, help="hours of stories to choose from (the copy's setting; the page's is 72)")
    ap.add_argument("--corpus", default="data/corpus.db", help="the tuning corpus: stories with its articles are left out")
    ap.add_argument("--pick-only", action="store_true", help="write stories.json and stop")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    facts_job.summary.draft = no_summary  # not what is measured; keeps the runs to the extraction's own work
    skip = set()
    for d in map(Path, a.skip_dir):  # a summary test's run.json, or a limit or prompt test's stories.json
        if (d / "run.json").exists():
            skip |= {s["story"] for s in json.loads((d / "run.json").read_text())["stories"]}
        if (d / "stories.json").exists():
            skip |= set(json.loads((d / "stories.json").read_text()))
    with tempfile.TemporaryDirectory() as tmp:
        master = Path(tmp) / "master.db"
        src = sqlite3.connect(f"file:{a.db}?mode=ro", uri=True)
        with closing(sqlite3.connect(master)) as d:
            src.backup(d)
        src.close()
        with closing(Database(master)) as db:
            c = db.conn
            with db.tx() as t:  # the final test's articles are never read; the stories keep the rest
                t.execute("DELETE FROM articles WHERE first_seen_at >= ?", (CUTOFF.strftime("%Y-%m-%dT%H:%M:%SZ"),))
            if a.window:  # the copy only: older stories, never extracted, to have enough new ones
                repo.settings_put(c, {**user_settings.load(c), "window": a.window})
            tuned = {r[0] for r in sqlite3.connect(f"file:{a.corpus}?mode=ro", uri=True).execute("SELECT url FROM articles")}
            used = {r[0] for r in c.execute("SELECT story_id FROM story_facts")} | skip
            snap = snapshot(c)
            late = {x.story for x in snap.articles if x.first_seen_at and x.first_seen_at >= CUTOFF}
            seen_in_tuning = {x.story for x in snap.articles if x.url in tuned}
            pool = [d for d in snap.result.stories.values()
                    if d.indep >= 3 and d.id not in used | late | seen_in_tuning]
            pool.sort(key=lambda d: (-d.indep, -len(d.feeds), d.first))
            ids = [d.id for d in pool[:a.n]]
        if (out / "stories.json").exists():  # a fixed set: chosen once, before the cut-off moves the window
            ids = json.loads((out / "stories.json").read_text())
        (out / "stories.json").write_text(json.dumps(ids))
        print(f"{len(ids)} of {len(pool)} unused stories with 3+ sources; "
              f"{sum(i in snap.result.stories for i in ids)} in this copy", flush=True)
        if a.pick_only:
            return
        for seed in a.seeds:
            for version in a.prompts:
                await one_run(master, ids, version, seed, out / f"{version}-{seed}.json")


if __name__ == "__main__":
    asyncio.run(main())
