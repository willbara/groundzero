"""Run the story summary (gz/pipeline/summary.py) over stories with saved facts, on a copy of a database, and write
what the model wrote, what the code check said, and the input lines, for judging.

    uv run python scripts/summary_eval.py data/inbox.db OUT.json [--stories ID ...] [--limit N] [--skip N]
                                         [--extracted] [--candidate | --write]
    uv run python scripts/summary_eval.py data/inbox.db --inventory

Only stories with saved facts and no articles at or after the locked cut-off are used. The inventory counts them
without loading article text or contacting a model. The copy is thrown away; --write saves each summary back into
the database if its underlying facts are still current. A candidate run can only use a copy.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sqlite3
import sys
import tempfile
import time
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from gz import config, repo  # noqa: E402
from gz.api.state import as_of, clock  # noqa: E402
from gz.db import Database  # noqa: E402
from gz.llm import services  # noqa: E402
from gz.pipeline import summary  # noqa: E402
from gz.pipeline.digest import Settings, derive  # noqa: E402
from gz.pipeline.verify import check_lines  # noqa: E402
from gz.time import to_iso  # noqa: E402
from scripts.summary_test import CUTOFF, keep_pool, read_only  # noqa: E402


def saved_pool(c: sqlite3.Connection, extracted: bool) -> dict[str, bool]:
    """Story IDs in extraction order and whether a summary is already saved."""
    return dict(c.execute(
        "SELECT f.story_id, coalesce(json_array_length(f.facts, '$.summary.lines'), 0) > 0 "
        "FROM story_facts f JOIN stories s ON s.id=f.story_id WHERE (NOT ? OR s.extracted=1) "
        "AND NOT EXISTS (SELECT 1 FROM story_articles sa JOIN articles a ON a.id=sa.article_id "
        "WHERE sa.story_id=s.id AND a.first_seen_at >= ?) ORDER BY f.created_at, f.story_id",
        (extracted, to_iso(CUTOFF)),
    ))


def load(db: Database):
    c = db.conn
    raw = repo.story_facts_raw(c, [r[0] for r in c.execute("SELECT story_id FROM story_facts")])
    arts = repo.list_articles(c)
    arts, _, _ = as_of(arts, repo.list_revisions(c, [a.id for a in arts]), clock(c)[0])
    stories = repo.list_stories(c, ids=set(raw))
    res = derive(stories, arts, repo.list_feeds(c), Settings(), check_facts=False)
    names = {f.id: f.name for f in repo.list_feeds(c)}
    return raw, res.stories, names


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("db", type=Path)
    ap.add_argument("out", nargs="?", type=Path)
    ap.add_argument("--stories", nargs="*")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--skip", type=int, default=0)
    ap.add_argument("--extracted", action="store_true")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--inventory", action="store_true")
    ap.add_argument("--candidate", action="store_true")
    a = ap.parse_args()
    if a.inventory:
        with closing(read_only(a.db)) as src:
            pool = saved_pool(src, a.extracted)
        print(f"{len(pool)} stories with saved facts before the cut-off, {sum(not done for done in pool.values())} "
              "without a nonempty summary")
        return
    if a.out is None:
        ap.error("provide an output file")
    if a.out.resolve() == a.db.resolve():
        ap.error("the output file must be separate from the database")
    if a.candidate and a.write:
        ap.error("the sum2 candidate can only run on a copy")
    version = summary.CANDIDATE if a.candidate else summary.VERSION
    with tempfile.TemporaryDirectory() as tmp:
        dst = Path(tmp) / "copy.db"
        with closing(read_only(a.db)) as src, closing(sqlite3.connect(dst)) as d:
            src.backup(d)
            pool = saved_pool(d, a.extracted)
            ids = a.stories or list(pool)[a.skip:]
            if any(sid not in pool for sid in ids):
                ap.error("each requested story needs saved facts, the requested extracted status and pre-cut-off articles")
            if a.limit:
                ids = ids[:a.limit]
            keep_pool(d, set(ids))
        with closing(Database(dst)) as db:
            raw, derived, names = load(db)
    ids = [sid for sid in ids if sid in derived]
    if not ids:
        a.out.write_text("[]\n")
        print("no eligible stories with saved facts")
        return
    llm = services.build(config.get_config())
    st = await llm.chat.status()
    model = st.model or config.get_config().chat.name
    sem = asyncio.Semaphore(2)
    out, writes = [], []
    for sid in ids:
        d = derived[sid]
        t0 = time.perf_counter()
        f, _ = raw[sid]
        shown = check_lines(json.loads(json.dumps(f)), d.arts, require_check=True, verify_rows=False)
        lines = summary.lines_of(shown, d.arts, version)
        got, new = await summary.make(llm.chat, f, d.arts, d.title, names, sem, model,
                                      version=version, embedder=llm.embedder)
        writes.append((sid, got, new))
        out.append({"story": sid, "title": d.title, "seconds": round(time.perf_counter() - t0, 2), "lines": lines,
                    "input": summary.prompt_text(d.title, lines, names, d.arts), "n_lines": len(lines),
                    "result": got, "names": {x["o"]: names.get(x["o"], x["o"]) for x in lines}})
        r = got
        print(f"{sid[:8]} {r.get('form', '-'):7} {len(r.get('lines', []))} lines  {r.get('fail') or r.get('error') or ''}"
              f"  · {d.title[:60]}", flush=True)
    a.out.write_text(json.dumps(out, indent=1, ensure_ascii=False))
    if a.write:
        n = 0
        with closing(Database(a.db)) as db, db.tx() as c:
            for sid, got, new in writes:
                f, made = raw[sid]
                if got.get("error") or repo.story_facts_raw(c, [sid]).get(sid) != (f, made):
                    continue
                if new:
                    repo.save_model_output(c, new[0], new[1], new[2], False)
                n += repo.update_story_facts(c, sid, {**f, "summary": got}, made)
        print(f"saved {n} of {len(writes)} summaries into {a.db}")


if __name__ == "__main__":
    asyncio.run(main())
