"""Build the whole-UI snapshot from the database in the shape of the demo's `window.GZ_DATA`."""
from __future__ import annotations

import sqlite3
from datetime import datetime

from .. import repo
from ..config import Config
from ..time import fmt_hhmm, long_date, parse_iso, tz_abbrev, utc_now


def clock(c: sqlite3.Connection) -> tuple[datetime, bool]:
    """(now, is_demo_clock). A fixture DB carries a frozen demo clock; a live one uses real time."""
    demo = repo.meta_get(c, "demo_now")
    return (parse_iso(demo), True) if demo else (utc_now(), False)


def is_listed_story(story_id: str, topic: str | None, facts: dict | None, n_arts: int) -> bool:
    """The demo lists only real clusters in `stories`; a lone article without topic or facts has `s: null`."""
    return n_arts > 1 or bool(topic) or bool(facts)


def demo_shape(c: sqlite3.Connection, cfg: Config) -> dict:
    tz = cfg.time.display_tz
    now, _ = clock(c)
    articles = sorted(repo.list_articles(c), key=lambda a: a.id)
    revs = repo.list_revisions(c)
    # Un-apply revisions not yet seen at `now`; those are pending edits the client replays.
    pending = [e for e in revs if e.seen_at > now]
    as_of: dict[int, dict[str, str]] = {}
    for e in sorted(pending, key=lambda e: e.seen_at, reverse=True):
        as_of.setdefault(e.article_id, {})[e.field] = e.old
    stories = repo.list_stories(c)
    n_arts: dict[str, int] = {}
    for a in articles:
        n_arts[a.story] = n_arts.get(a.story, 0) + 1
    listed = {s.id for s in stories if is_listed_story(s.id, s.topic, s.facts, n_arts.get(s.id, 0))}

    def feed(f):
        d = {"id": f.id, "name": f.name, "domain": f.domain, "url": f.url, "folder": f.folder, "type": f.type,
             "country": f.country, "health": f.health, "note": f.note}
        if f.video:
            d["video"] = True
        return d

    def art(a):
        old = as_of.get(a.id, {})
        return {"id": a.id, "f": a.feed, "t": fmt_hhmm(a.at, tz), "h": old.get("title", a.title), "link": a.url,
                "img": a.img, "q": a.quality, "text": old.get("text", a.text),
                "s": a.story if a.story in listed else None}

    def story(s):
        d = {"id": s.id, "folder": s.folder, "topic": s.topic}
        if s.facts:
            d["facts"] = s.facts
        return d

    return {
        "date": long_date(now, tz),
        "now": fmt_hhmm(now, tz),
        "tz": tz_abbrev(now, tz),
        "folders": [{"id": f.id, "name": f.name, "tone": f.tone} for f in repo.list_folders(c)],
        "feeds": [feed(f) for f in repo.list_feeds(c)],
        "stories": [story(s) for s in stories if s.id in listed],
        "articles": [art(a) for a in articles],
        "edits": [{"id": e.article_id, "field": e.field, "now": e.new, "seen": fmt_hhmm(e.seen_at, tz)}
                  for e in pending],
    }
