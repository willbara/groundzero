"""Take shopping posts, roundups and puzzle pages out of stories they joined before `cluster.stands_alone` existed.

    uv run python scripts/detach_alone.py report [--db data/inbox.db]
    uv run python scripts/detach_alone.py apply --db data/inbox.db
    uv run python scripts/detach_alone.py undo --db data/inbox.db --event 1234

Today's grouping never lets such a page join a story, and never lets anything join a story one of them started.
Assigned articles never move, so stories built before the rule kept them (two Tech stories of 44 and 20 deal posts,
2026-11-25). This applies today's rule to stories at least half made of such pages (the rule also matches the odd
news headline, such as an obituary with a semicolon, so a news story with one such page is left alone): a page that stands alone becomes a story of its own
(`s<article id>`, as the grouping would have made it); in a story a stand-alone page started, every later page
does too. Stories with saved facts are left as they are, so no story is read again. Each story's change is one
"split" story event holding all an undo needs. Back the database up first (`scripts/backup_db.py`).
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from gz import repo  # noqa: E402
from gz.pipeline.cluster import stands_alone  # noqa: E402
from gz.time import parse_iso  # noqa: E402

KIND = "split"


def plan(c: sqlite3.Connection) -> dict[str, list[sqlite3.Row]]:
    """{story: the articles to take out}, for stories of 2+ articles without saved facts, at least half of them pages
    that stand alone."""
    rows = c.execute(
        "SELECT sa.story_id, sa.article_id, sa.sim, sa.joined_at, a.title, a.published_at FROM story_articles sa "
        "JOIN articles a ON a.id=sa.article_id WHERE sa.story_id IN (SELECT story_id FROM story_articles "
        "GROUP BY story_id HAVING COUNT(*) >= 2) AND sa.story_id NOT IN (SELECT story_id FROM story_facts) "
        "ORDER BY sa.story_id, a.published_at, a.id").fetchall()
    by: dict[str, list[sqlite3.Row]] = {}
    for r in rows:
        by.setdefault(r["story_id"], []).append(r)
    out = {}
    for sid, arts in by.items():
        if 2 * sum(stands_alone(a["title"]) for a in arts) < len(arts):
            continue  # a news story with an odd page in it: the rule also matches some news headlines
        # the page that started the story gave it its id (later batches can hold earlier-published pages)
        first = next((a for a in arts if f"s{a['article_id']}" == sid), arts[0])
        rest = [a for a in arts if a is not first]
        out_of = rest if stands_alone(first["title"]) else [a for a in rest if stands_alone(a["title"])]
        if out_of:
            out[sid] = out_of
    return out


def apply(c: sqlite3.Connection, sid: str, arts: list[sqlite3.Row]) -> int:
    story = c.execute("SELECT * FROM stories WHERE id=?", (sid,)).fetchone()
    moved = []
    for a in arts:
        new = f"s{a['article_id']}"
        if c.execute("SELECT 1 FROM stories WHERE id=?", (new,)).fetchone():
            raise ValueError(f"story {new} exists already")
        at = parse_iso(a["published_at"])
        c.execute("DELETE FROM story_articles WHERE article_id=?", (a["article_id"],))
        repo.create_story(c, new, story["folder_id"], at)
        repo.add_to_story(c, new, a["article_id"], at)
        moved.append({"article_id": a["article_id"], "to": new, "sim": a["sim"], "joined_at": a["joined_at"]})
    left = c.execute("SELECT MIN(a.published_at), MAX(a.published_at), MIN(a.id) FROM story_articles sa "
                     "JOIN articles a ON a.id=sa.article_id WHERE sa.story_id=?", (sid,)).fetchone()
    lead = story["lead_article_id"] if story["lead_article_id"] not in {m["article_id"] for m in moved} else left[2]
    c.execute("UPDATE stories SET last_at=?, lead_article_id=? WHERE id=?", (left[1], lead, sid))
    detail = {"detached": moved, "story": dict(story)}
    cur = c.execute("INSERT INTO story_events(story_id,kind,detail,at) VALUES(?,?,?,strftime('%Y-%m-%dT%H:%M:%SZ'))",
                    (sid, KIND, json.dumps(detail)))
    return int(cur.lastrowid)


def undo(c: sqlite3.Connection, event_id: int) -> str:
    ev = c.execute("SELECT story_id, kind, detail FROM story_events WHERE id=?", (event_id,)).fetchone()
    d = json.loads(ev["detail"]) if ev else {}
    if ev is None or ev["kind"] != KIND or "detached" not in d:
        raise ValueError(f"event {event_id} is not a detach")
    for m in d["detached"]:
        c.execute("DELETE FROM stories WHERE id=?", (m["to"],))  # cascades its story_articles row
        c.execute("INSERT INTO story_articles(story_id,article_id,sim,joined_at) VALUES(?,?,?,?)",
                  (ev["story_id"], m["article_id"], m["sim"], m["joined_at"]))
    s = d["story"]
    c.execute("UPDATE stories SET last_at=?, lead_article_id=? WHERE id=?", (s["last_at"], s["lead_article_id"], ev["story_id"]))
    return ev["story_id"]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=("report", "apply", "undo"))
    ap.add_argument("--db", default=str(ROOT / "data" / "inbox.db"))
    ap.add_argument("--event", type=int)
    a = ap.parse_args()
    with closing(sqlite3.connect(a.db, timeout=30)) as c:
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys=ON")
        if a.action == "undo":
            with c:
                print("restored", undo(c, a.event))
            return
        todo = plan(c)
        for sid, arts in sorted(todo.items(), key=lambda kv: -len(kv[1])):
            n = c.execute("SELECT COUNT(*) FROM story_articles WHERE story_id=?", (sid,)).fetchone()[0]
            print(f"{sid}: {len(arts)} of {n} out · " + " | ".join(x["title"][:50] for x in arts[:3]))
            if a.action == "apply":
                with c:
                    c.execute("BEGIN IMMEDIATE")
                    print("  event", apply(c, sid, arts))
        print(f"{len(todo)} stories, {sum(map(len, todo.values()))} articles")


if __name__ == "__main__":
    main()
