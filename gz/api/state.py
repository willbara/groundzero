"""Build the whole-UI snapshot from the database.

`full_state` is what the frontend boots from: the demo's `window.GZ_DATA` shape plus everything the
server now owns (indep, copyOf, tier, lead headline, post-gate facts, totals), user state (settings,
bookmarks, read) and clock info. `demo_shape` is the exact GZ_DATA round-trip of phase 2.

Everything can be computed "as of" an instant: articles published later are left out of the derived
values, and title/summary revisions seen later are un-applied. The demo clock replays the fixture
this way; with the real clock `asof` is simply now.
"""
from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np

from .. import repo
from .. import settings as user_settings
from ..config import Config, bench_file
from ..ingest import icons, images
from ..llm.embed import from_blob, normalize
from ..models import Article, Edit, Feed, Story
from ..pipeline.digest import DigestResult, Settings, derive
from ..time import fmt_hhmm, local_day_start, long_date, to_iso, tz_abbrev

clock = repo.clock
# The page lists only the start of an article; it fetches the rest where the whole text is read. Sending every
# article whole made the snapshot about 11 MB at 2,400 articles.
PREVIEW_CHARS = 500


def as_of(articles: list[Article], revs: list[Edit], asof: datetime) -> tuple[list[Article], list[Edit], list[Edit]]:
    """Articles with revisions seen after `asof` un-applied; (articles, applied, pending)."""
    pending = [e for e in revs if e.seen_at > asof]
    applied = [e for e in revs if e.seen_at <= asof]
    old: dict[int, dict[str, str]] = {}
    for e in sorted(pending, key=lambda e: e.seen_at, reverse=True):
        old.setdefault(e.article_id, {})["title" if e.field == "title" else "text"] = e.old
    return [a.model_copy(update=old[a.id]) if a.id in old else a for a in articles], applied, pending


@dataclass
class Snapshot:
    now: datetime
    demo: bool
    asof: datetime
    articles: list[Article]          # every article, values as of `asof`
    applied: list[Edit]
    pending: list[Edit]
    result: DigestResult             # derived over articles published <= asof
    stories: list[Story]             # those the articles belong to, in creation order
    settings: dict
    checked: dict[str, datetime] = field(default_factory=dict)  # per story: facts last read, or Refresh last pressed


def snapshot(c: sqlite3.Connection, asof: datetime | None = None) -> Snapshot:
    now, demo = clock(c)
    asof = asof or now
    s = user_settings.load(c)
    since = None if demo else asof - timedelta(hours=float(s.get("window", 72)))
    # Only what the window shows is read, however much is stored: its articles, their stories and their edits
    # (and the edits of saved articles, which the page also gets when they are older).
    arts = repo.list_articles(c, since=since)
    wanted = [a.id for a in arts] + [r["article_id"] for r in repo.bookmarks(c)]
    arts, applied, pending = as_of(arts, repo.list_revisions(c, wanted), asof)
    visible = [a for a in arts if a.at <= asof]
    vis_ids = {a.id for a in visible}
    listed = {a.story for a in arts if a.story}
    stories = repo.list_stories(c, ids=listed)
    flags = repo.story_flags(c, listed)
    result = derive(stories, visible, repo.list_feeds(c), Settings.from_dict(s),
                    extracted={sid for sid, r in flags.items() if r["extracted"]},
                    edits_count=sum(1 for e in applied if e.article_id in vis_ids))
    return Snapshot(now=now, demo=demo, asof=asof, articles=arts, applied=applied, pending=pending, result=result,
                    stories=stories, settings=s, checked=repo.story_checked(c, listed))


def full_texts(c: sqlite3.Connection, article_ids: list[int]) -> dict[str, str]:
    """The whole text of these articles, at the same instant the snapshot shows them. Unknown ids are left out."""
    arts = [a for i in dict.fromkeys(article_ids) if (a := repo.get_article(c, i))]
    return {str(a.id): a.text for a in as_of(arts, repo.list_revisions(c, [a.id for a in arts]), clock(c)[0])[0]}


def updated_at(d, snap: Snapshot, edited: dict[int, datetime]) -> datetime | None:
    """When the story last changed or was checked: an article first seen (a fetch), an edit seen, its facts read,
    or Refresh pressed. The reader shows it as "Updated"."""
    times = [a.first_seen_at for a in d.arts if a.first_seen_at] + [edited[a.id] for a in d.arts if a.id in edited]
    if d.id in snap.checked:
        times.append(snap.checked[d.id])
    return max(times, default=None)


def derived_payload(snap: Snapshot) -> dict:
    edited: dict[int, datetime] = {}
    for e in snap.applied:
        if e.seen_at and (e.article_id not in edited or e.seen_at > edited[e.article_id]):
            edited[e.article_id] = e.seen_at
    return {
        "asof": to_iso(snap.asof),
        "stories": {d.id: {"indep": d.indep, "copyOf": d.copy_of, "tier": d.tier, "lead": d.lead.id,
                           "extracted": d.extracted, "facts": d.facts, "pics": [a.id for a in d.pictured],
                           "updated": to_iso(updated_at(d, snap, edited))}
                    for d in snap.result.stories.values()},
        "totals": snap.result.totals,
    }


def image_path(a: Article) -> str | None:
    """Where the page gets an article's headline image: from the app, or not at all (it shows a placeholder)."""
    return f"api/images/{a.image}" if a.image else None


def full_state(c: sqlite3.Connection, cfg: Config, asof: datetime | None = None, *, defer_previews: bool = False) -> dict:
    tz = cfg.time.display_tz
    snap = snapshot(c, asof)
    now = snap.now
    applied_by: dict[int, list[dict]] = {}
    for e in snap.applied:
        applied_by.setdefault(e.article_id, []).append({"field": e.field, "was": e.old, "now": e.new,
                                                        "seen": to_iso(e.seen_at)})

    sent = {a.id for a in snap.articles}

    def mark(r: sqlite3.Row) -> dict:
        """A bookmark. One whose article has left the window carries it, for the Saved view only."""
        d = {"id": r["article_id"], "savedAt": r["saved_at"]}
        if d["id"] not in sent and (a := repo.get_article(c, d["id"])) and a.at <= snap.asof:
            d["article"] = art(a)
        return d

    def art(a: Article) -> dict:
        deferred = defer_previews and bool(a.text)
        d = {"id": a.id, "f": a.feed, "t": fmt_hhmm(a.at, tz), "at": to_iso(a.at), "seen": to_iso(a.first_seen_at or a.at),
             "h": a.title, "link": a.url,
             "img": image_path(a), "q": a.quality, "text": None if deferred else a.text[:PREVIEW_CHARS],
             "s": a.story, "sim": a.sim}
        if deferred or len(a.text) > PREVIEW_CHARS:
            d["cut"] = True
        if a.id in applied_by:
            d["ed"] = applied_by[a.id]
        return d

    return {
        "date": long_date(now, tz),
        "now": fmt_hhmm(now, tz),
        "nowIso": to_iso(now),
        "day0": to_iso(local_day_start(now, tz)),
        "tzName": tz,
        "tz": tz_abbrev(now, tz),
        "demoClock": snap.demo,
        "folders": [{"id": f.id, "name": f.name, "tone": f.tone} for f in repo.list_folders(c)],
        "feeds": [feed_out(c, f, cfg) for f in repo.list_feeds(c)],
        "stories": [{"id": s.id, "folder": s.folder, "topic": s.topic} for s in snap.stories],
        "articles": [art(a) for a in sorted(snap.articles, key=lambda a: a.id)],
        "edits": [{"id": e.article_id, "field": e.field, "now": e.new, "seen": fmt_hhmm(e.seen_at, tz),
                   "seenIso": to_iso(e.seen_at)} for e in snap.pending],
        "derived": derived_payload(snap),
        "settings": snap.settings,
        "bookmarks": [mark(r) for r in repo.bookmarks(c)],
        "read": repo.read_ids(c, [s.id for s in snap.stories]),
        "paywallHint": json.loads(repo.meta_get(c, "paywall_hint") or "[]"),
        **ops_state(c, cfg),
    }


def closest_articles(c: sqlite3.Connection, model: str, story_id: str, feeds: list[str],
                     asof: datetime | None = None) -> dict[str, dict]:
    """For each feed, its article in the window nearest to a story it isn't in: {feed: {"id", "sim"}}.

    Nearest is not the same as related. Embeddings put articles on one topic close together, so the page shows
    this only on request, says it may be unrelated, and counts nothing from it. A feed with nothing to compare
    (or no stored vectors) is left out.
    """
    now, demo = clock(c)
    asof = asof or now
    since = "" if demo else to_iso(asof - timedelta(hours=float(user_settings.load(c).get("window", 72))))
    own = [from_blob(r["vec"]) for r in c.execute(
        "SELECT e.vec FROM story_articles s JOIN articles a ON a.id=s.article_id "
        "JOIN embeddings e ON e.article_id=a.id AND e.model=? WHERE s.story_id=? AND a.published_at<=?",
        (model, story_id, to_iso(asof)))]
    if not own or not feeds:
        return {}
    centre = normalize(np.mean(own, axis=0))
    best: dict[str, dict] = {}
    for r in c.execute(
            "SELECT a.id, a.feed_id, e.vec FROM articles a JOIN embeddings e ON e.article_id=a.id AND e.model=? "
            f"WHERE a.feed_id IN ({','.join('?' * len(feeds))}) AND a.published_at>=? AND a.published_at<=? "
            "AND a.id NOT IN (SELECT article_id FROM story_articles WHERE story_id=?)",
            (model, *feeds, since, to_iso(asof), story_id)):
        sim = float(centre @ from_blob(r["vec"]))
        if r["feed_id"] not in best or sim > best[r["feed_id"]]["sim"]:
            best[r["feed_id"]] = {"id": r["id"], "sim": round(sim, 3)}
    return best


def storage(c: sqlite3.Connection, db_path: Path) -> dict:
    """What the app keeps on disk, measured: the database (with its write-ahead log) and the pictures beside it."""
    def size(paths) -> int:
        total = 0
        for p in paths:
            try:
                total += p.stat().st_size
            except FileNotFoundError:  # swept away while being counted
                pass
        return total

    shots, marks = (list(d.glob("*")) if d.is_dir() else [] for d in (images.directory(db_path), icons.directory(db_path)))
    r = c.execute("SELECT COUNT(*), MIN(published_at) FROM articles").fetchone()
    return {"db_bytes": size(db_path.with_name(db_path.name + end) for end in ("", "-wal", "-shm")),
            "picture_bytes": size(shots + marks), "pictures": len(shots),
            "articles": r[0], "oldest": r[1], "saved": c.execute("SELECT COUNT(*) FROM bookmarks").fetchone()[0]}


def timing_split(c: sqlite3.Connection, n: int = 200) -> dict:
    """Where extraction time goes, measured: prompt processing vs generation over recent calls."""
    r = c.execute("SELECT COUNT(*), SUM(prompt_ms), SUM(gen_ms), AVG(prompt_ms+gen_ms) FROM (SELECT prompt_ms, gen_ms "
                  "FROM llm_calls WHERE kind='extract' AND ok=1 ORDER BY id DESC LIMIT ?)", (n,)).fetchone()
    return {"n": r[0], "prompt_ms": r[1] or 0, "gen_ms": r[2] or 0, "avg_ms": r[3] or 0}


def bench_latest() -> dict:
    p = bench_file()
    return json.loads(p.read_text()) if p.exists() else {"rows": [], "missing": True}


def ops_state(c: sqlite3.Connection, cfg: Config) -> dict:
    """Pipeline view data: runs, the last run's log, workers, model servers, benchmark, timing."""
    runs = repo.runs_list(c, 10)
    last = repo.run_get(c, runs[0]["id"]) if runs else None
    return {
        "runs": runs,
        "lastRun": last,
        "rankRuns": repo.rank_run_times(c),
        "workers": repo.workers(c),
        "llm": {"chat_url": cfg.chat.url, "chat_name": cfg.chat.name, "embed_url": cfg.embed.url,
                "embed_name": cfg.embed.name, "max_tokens": cfg.chat.max_tokens, "profile": cfg.runtime.profile},
        "bench": bench_latest(),
        "fetchDefaults": {k: getattr(cfg.ingest, field) for k, field in user_settings.INGEST.items()},
        "timing": timing_split(c),
    }


def fetch_summary(c: sqlite3.Connection, feed_id: str, n: int = 8) -> dict[str, Any]:
    rows = c.execute("SELECT status, ms, error, at FROM feed_fetch_log WHERE feed_id=? ORDER BY id DESC LIMIT ?",
                     (feed_id, n)).fetchall()
    if not rows:
        return {"n": 0}
    last = rows[0]
    return {"n": len(rows), "n304": sum(1 for r in rows if r["status"] == 304), "status": last["status"],
            "ms": last["ms"], "error": last["error"], "at": last["at"]}


def icon_path(cfg: Config, domain: str, row: sqlite3.Row) -> str | None:
    """Where the page gets a source's icon: the one shipped with the app, or the app's fetched copy, or nowhere
    (it shows the source's initials)."""
    fetched = row["icon"] if "icon" in row.keys() else None
    return icons.bundled(cfg.web_dir, domain) or (f"api/icons/{fetched}" if fetched else None)


def feed_out(c: sqlite3.Connection, f: Feed, cfg: Config) -> dict:
    row = repo.feed_row(c, f.id)
    d = {"id": f.id, "name": f.name, "domain": f.domain, "url": f.url, "folder": f.folder, "type": f.type,
         "country": f.country, "health": f.health, "note": f.note, "paused": f.paused, "cfg": f.cfg.model_dump(),
         "fetch": fetch_summary(c, f.id), "next_try_at": row["next_try_at"], "last_ok_at": row["last_ok_at"],
         "icon": icon_path(cfg, f.domain, row)}
    if f.video:
        d["video"] = True
    return d


def is_listed_story(story_id: str, topic: str | None, facts: dict | None, n_arts: int) -> bool:
    """The demo lists only real clusters in `stories`; a lone article without topic or facts has `s: null`."""
    return n_arts > 1 or bool(topic) or bool(facts)


def demo_shape(c: sqlite3.Connection, cfg: Config) -> dict:
    """Exactly the demo's window.GZ_DATA (phase 2 round-trip; also a handy export)."""
    tz = cfg.time.display_tz
    now, _ = clock(c)
    articles, _, pending = as_of(sorted(repo.list_articles(c), key=lambda a: a.id), repo.list_revisions(c), now)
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

    def story(s):
        d = {"id": s.id, "folder": s.folder, "topic": s.topic}
        if s.facts:
            d["facts"] = s.facts
        return d

    return {
        "date": long_date(now, tz), "now": fmt_hhmm(now, tz), "tz": tz_abbrev(now, tz),
        "folders": [{"id": f.id, "name": f.name, "tone": f.tone} for f in repo.list_folders(c)],
        "feeds": [feed(f) for f in repo.list_feeds(c)],
        "stories": [story(s) for s in stories if s.id in listed],
        "articles": [{"id": a.id, "f": a.feed, "t": fmt_hhmm(a.at, tz), "h": a.title, "link": a.url, "img": a.img,
                      "q": a.quality, "text": a.text, "s": a.story if a.story in listed else None} for a in articles],
        "edits": [{"id": e.article_id, "field": e.field, "now": e.new, "seen": fmt_hhmm(e.seen_at, tz)}
                  for e in pending],
    }
