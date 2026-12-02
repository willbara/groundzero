"""Run the story summary (gz/pipeline/summary.py) over stories with saved facts, on a copy of a database, and write
what the model wrote, what the code check said, and the input lines, for judging.

    uv run python scripts/summary_eval.py data/inbox.db OUT.json [--stories ID ...] [--limit N] [--skip N]
                                         [--extracted] [--write]

The copy is thrown away; without --write the database itself is never opened for writing. --extracted takes only
the stories marked extracted (the ones a page shows facts for while the model is off). --write saves each summary
into the database's saved facts, unless the story was extracted again meanwhile: a backfill, so only when asked.
Needs the chat server (config/models.toml).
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


def load(db: Database):
    c = db.conn
    raw = {sid: f for sid, (f, _) in repo.story_facts_raw(c, [r[0] for r in c.execute(
        "SELECT story_id FROM story_facts ORDER BY created_at")]).items()}
    arts = repo.list_articles(c)
    arts, _, _ = as_of(arts, repo.list_revisions(c, [a.id for a in arts]), clock(c)[0])
    stories = repo.list_stories(c, ids=set(raw))
    res = derive(stories, arts, repo.list_feeds(c), Settings(), check_facts=False)
    names = {f.id: f.name for f in repo.list_feeds(c)}
    return raw, res.stories, names


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("db")
    ap.add_argument("out")
    ap.add_argument("--stories", nargs="*")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--skip", type=int, default=0)
    ap.add_argument("--extracted", action="store_true")
    ap.add_argument("--write", action="store_true")
    a = ap.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        src = sqlite3.connect(f"file:{a.db}?mode=ro", uri=True)
        dst = Path(tmp) / "copy.db"
        with closing(sqlite3.connect(dst)) as d:
            src.backup(d)
        src.close()
        with closing(Database(dst)) as db:
            raw, derived, names = load(db)
            marked = {r[0] for r in db.conn.execute("SELECT id FROM stories WHERE extracted=1")}
    ids = a.stories or [s for s in raw if s in derived and (not a.extracted or s in marked)][a.skip:]
    if a.limit:
        ids = ids[:a.limit]
    llm = services.build(config.get_config())
    st = await llm.chat.status()
    model = st.model or config.get_config().chat.name
    sem = asyncio.Semaphore(2)
    out, writes = [], []
    for sid in ids:
        d = derived[sid]
        t0 = time.perf_counter()
        shown = check_lines(json.loads(json.dumps(raw[sid])), d.arts, require_check=True, verify_rows=False)
        lines = summary.lines_of(shown, d.arts)
        got, new = await summary.make(llm.chat, raw[sid], d.arts, d.title, names, sem, model)
        writes.append((sid, got, new))
        out.append({"story": sid, "title": d.title, "seconds": round(time.perf_counter() - t0, 2),
                    "input": summary.prompt_text(d.title, lines, names, d.arts), "n_lines": len(lines),
                    "result": got, "names": {x["o"]: names.get(x["o"], x["o"]) for x in lines}})
        r = got
        print(f"{sid[:8]} {r.get('form', '-'):7} {len(r.get('lines', []))} lines  {r.get('fail') or r.get('error') or ''}"
              f"  · {d.title[:60]}", flush=True)
    Path(a.out).write_text(json.dumps(out, indent=1, ensure_ascii=False))
    if a.write:
        n = 0
        with closing(Database(Path(a.db))) as db, db.tx() as c:
            for sid, got, new in writes:
                if new:
                    repo.save_model_output(c, new[0], new[1], new[2], False)
                f, made = repo.story_facts_raw(c, [sid]).get(sid, (None, None))
                if f is not None:
                    n += repo.update_story_facts(c, sid, {**f, "summary": got}, made)
        print(f"saved {n} of {len(writes)} summaries into {a.db}")


if __name__ == "__main__":
    asyncio.run(main())
