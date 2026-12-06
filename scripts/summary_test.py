"""The story summary's test on new stories (docs/research/SUMMARY.md): today's extraction, support check, group
check and summary, run on a copy of a database, for stories no earlier step used; then what is needed to judge it.

    uv run python scripts/summary_test.py data/inbox.db --inventory [--window HOURS]
    scripts/llama.sh start chat     # GZ_PROFILE=gpu for speed
    uv run python scripts/summary_test.py data/inbox.db OUT_DIR [--n 70] [--min-sources 3]

Stories: 3+ independent sources (by default) in the window ending at the cut-off, with no previously
tested articles or facts. The whole story is excluded when any article was first seen at or after the cut-off.
The inventory counts possible stories from metadata alone, before syndicated copies are discounted. The run
prunes a disposable copy before loading article text, then records the picked stories in OUT_DIR/stories.json
before requesting any model responses. OUT_DIR/run.json records the input, resulting cards and timings.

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
from datetime import UTC, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from gz import config, repo  # noqa: E402
from gz import settings as user_settings  # noqa: E402
from gz.api.state import snapshot  # noqa: E402
from gz.db import Database  # noqa: E402
from gz.llm import services  # noqa: E402
from gz.pipeline import facts_job, summary  # noqa: E402
from gz.pipeline.verify import check_lines  # noqa: E402
from gz.time import to_iso  # noqa: E402

CUTOFF = datetime(2026, 12, 2, 6, 0, tzinfo=UTC)
MIN_STORIES = 50
DATA = Path(__file__).resolve().parents[1] / "data"


def prior_stories(data: Path, additional: list[Path]) -> set[str]:
    paths = {
        *(data / "summary-test").rglob("stories.json"),
        *(data / "summary-test").rglob("run.json"),
        *(data / "summary-test").glob("tune-*.json"),
        *(data / "prompt-test").glob("*/stories.json"),
        *(data / "limit-test").glob("*/stories.json"),
        *(p for p in (data / "summary-test/live-extracted.json", data / "inbox-trial/testset/stories.json")
          if p.is_file()),
        *additional,
    }
    used = set()
    for path in paths:
        rows = json.loads(path.read_text())
        if isinstance(rows, dict):
            rows = rows.get("stories", list(rows))
        used.update(row["story"] if isinstance(row, dict) else row for row in rows)
    return used


def metadata_pool(c: sqlite3.Connection, used: set[str], corpus_urls: set[str], window: int,
                  min_sources: int) -> set[str]:
    """Eligible story IDs using article metadata only. Count feeds as an upper bound on independent outlets."""
    excluded = used | {r[0] for r in c.execute(
        "SELECT story_id FROM story_facts UNION SELECT story_id FROM facts")}
    if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='model_outputs'").fetchone():
        excluded.update(r[0] for r in c.execute(
            "SELECT sa.story_id FROM model_outputs m JOIN story_articles sa ON sa.article_id=m.article_id"))
    feeds: dict[str, set[str]] = {}
    end = to_iso(CUTOFF)
    start = to_iso(CUTOFF - timedelta(hours=window))
    for sid, feed, url, seen, published in c.execute(
            "SELECT sa.story_id, a.feed_id, a.url, a.first_seen_at, a.published_at "
            "FROM story_articles sa JOIN articles a ON a.id=sa.article_id"):
        if not seen or seen >= end or url in corpus_urls:
            excluded.add(sid)
        elif start <= published <= end:
            feeds.setdefault(sid, set()).add(feed)
    return {sid for sid, sources in feeds.items() if len(sources) >= min_sources and sid not in excluded}


def keep_pool(c: sqlite3.Connection, pool: set[str]) -> None:
    """Prune the disposable copy before any migration or snapshot reads article bodies."""
    c.execute("PRAGMA foreign_keys = ON")
    with c:
        c.execute("CREATE TEMP TABLE summary_pool(id TEXT PRIMARY KEY)")
        c.executemany("INSERT INTO summary_pool(id) VALUES (?)", ((sid,) for sid in pool))
        c.execute("DELETE FROM articles WHERE first_seen_at >= ? OR id NOT IN ("
                  "SELECT sa.article_id FROM story_articles sa JOIN summary_pool p ON p.id=sa.story_id)",
                  (to_iso(CUTOFF),))
        c.execute("DELETE FROM stories WHERE id NOT IN (SELECT id FROM summary_pool)")


def read_only(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)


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
    ap.add_argument("db", type=Path)
    ap.add_argument("out", nargs="?", type=Path)
    ap.add_argument("--n", type=int, default=70)
    ap.add_argument("--min-sources", type=int, default=3)
    ap.add_argument("--window", type=int, default=72, help="hours before the cut-off")
    ap.add_argument("--corpus", type=Path, default=DATA / "corpus.db", help="exclude stories with tuning corpus URLs")
    ap.add_argument("--skip", nargs="*", type=Path, default=[], help="additional prior result or story-list JSON files")
    ap.add_argument("--inventory", action="store_true", help="count possible stories without fetching text or using a model")
    ap.add_argument("--candidate", action="store_true", help="use the sum2 candidate")
    a = ap.parse_args()
    if a.window < 1 or a.min_sources < 2:
        ap.error("set a positive window and at least two sources")
    used = prior_stories(DATA, a.skip)
    with closing(read_only(a.corpus)) as corpus:
        corpus_urls = {r[0] for r in corpus.execute("SELECT url FROM articles")}
    if a.inventory:
        with closing(read_only(a.db)) as src:
            pool = metadata_pool(src, used, corpus_urls, a.window, a.min_sources)
        print(f"{len(pool)} possible unused pre-cut-off stories in {a.window} hours with {a.min_sources}+ feeds "
              "(metadata only, before copy detection)")
        return

    out = a.out
    if out is None or a.n < MIN_STORIES:
        ap.error(f"provide an output directory and request at least {MIN_STORIES} stories")
    if (out / "stories.json").exists() or (out / "run.json").exists():
        ap.error("use a new output directory and pass earlier results outside data/summary-test to --skip")
    version = summary.CANDIDATE if a.candidate else summary.VERSION
    logs: list[str] = []

    def log(html: str, level: str = "info") -> None:
        logs.append(re.sub(r"<[^>]+>", "", html))
        print(logs[-1], flush=True)

    with tempfile.TemporaryDirectory() as tmp:
        dst = Path(tmp) / "copy.db"
        with closing(read_only(a.db)) as src, closing(sqlite3.connect(dst)) as d:
            src.backup(d)
            pool = metadata_pool(d, used, corpus_urls, a.window, a.min_sources)
            if len(pool) < MIN_STORIES:
                ap.error(f"only {len(pool)} possible stories from metadata, need {MIN_STORIES}; increase --window")
            keep_pool(d, pool)
        with closing(Database(dst)) as db:
            c = db.conn
            repo.settings_put(c, {**user_settings.load(c), "window": a.window})
            snap = snapshot(c, CUTOFF)
            stories = [d for d in snap.result.stories.values() if d.indep >= a.min_sources]
            stories.sort(key=lambda d: (-d.indep, -len(d.feeds), d.first))
            stories = stories[:a.n]
            if len(stories) < MIN_STORIES:
                ap.error(f"only {len(stories)} eligible stories after copy detection, need {MIN_STORIES}; no model used")
            log(f"{len(stories)} unused stories with {a.min_sources}+ independent sources before the cut-off")
            cfg = config.get_config()
            llm = services.build(cfg)
            opt = await facts_job.options(llm, cfg, snap.settings)
            out.mkdir(parents=True, exist_ok=True)
            with (out / "stories.json").open("x") as manifest:
                json.dump([d.id for d in stories], manifest)
            feeds = {f.id: f for f in repo.list_feeds(c)}
            names = {f.id: f.name for f in feeds.values()}
            t0 = time.perf_counter()
            jobs = await facts_job.do_extract(db, llm, opt, stories, feeds, None, log)
            t_extract = time.perf_counter() - t0
            facts_job.do_verify(db, jobs, None, log)
            await facts_job.do_diff(db, llm, jobs, None, opt.model, log, summary_version=version)
            saved = repo.story_facts_raw(c, [j.story.id for j in jobs])
            rows = []
            for j in jobs:
                d = j.story
                f = saved.get(d.id, ({}, None))[0]
                if not f:
                    continue
                shown = check_lines(json.loads(json.dumps(f)), d.arts, require_check=True, verify_rows=False)
                lines = summary.lines_of(shown, d.arts, version)
                rows.append({"story": d.id, "title": d.title, "indep": d.indep, "articles": len(j.result.picks),
                             "extract_s": round(j.result.seconds, 1),
                             "input": summary.prompt_text(d.title, lines, names, d.arts), "lines": lines,
                             "summary": f.get("summary"), "baseline": baseline(lines, d.arts),
                             "names": names_of(lines, names)})
    (out / "run.json").write_text(json.dumps({
        "extract_s": round(t_extract, 1), "model": opt.model, "summary_version": version, "stories": rows,
    }, indent=1, ensure_ascii=False, default=str))
    (out / "log.txt").write_text("\n".join(logs))
    print(f"wrote {len(rows)} stories to {out / 'run.json'}")


def names_of(lines, names):
    return {x["o"]: names.get(x["o"], x["o"]) for x in lines}


if __name__ == "__main__":
    asyncio.run(main())
