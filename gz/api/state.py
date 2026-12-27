"""Build the whole-UI snapshot from the database.

`full_state` is what the frontend boots from: the page's article, feed and story data plus everything the
server owns (indep, copyOf, tier, lead headline, post-gate facts, totals), user state (settings,
bookmarks, read) and clock info.

Everything can be computed "as of" an instant: articles published later are left out of the derived
values, and title/summary revisions seen later are un-applied. A frozen clock (test databases) replays
the data this way; with the real clock `asof` is simply now.
"""
from __future__ import annotations

import copy
import hashlib
import json
import marshal
import sqlite3
from collections import defaultdict
from collections.abc import Callable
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
from ..pipeline.cache import BoundedCache
from ..pipeline.digest import DigestResult, Settings, derive
from ..time import fmt_hhmm, local_day_start, long_date, parse_iso, to_iso, tz_abbrev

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
    frozen: bool
    asof: datetime
    articles: list[Article]          # every article, values as of `asof`
    applied: list[Edit]
    pending: list[Edit]
    result: DigestResult             # derived over articles published <= asof
    stories: list[Story]             # those the articles belong to, in creation order
    settings: dict
    checked: dict[str, datetime] = field(default_factory=dict)  # per story: facts last read, or Refresh last pressed


def snapshot(c: sqlite3.Connection, asof: datetime | None = None) -> Snapshot:
    now, frozen = clock(c)
    asof = asof or now
    s = user_settings.load(c)
    since = None if frozen else asof - timedelta(hours=float(s.get("window", 72)))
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
    return Snapshot(now=now, frozen=frozen, asof=asof, articles=arts, applied=applied, pending=pending, result=result,
                    stories=stories, settings=s, checked=repo.story_checked(c, listed))


def full_texts(c: sqlite3.Connection, article_ids: list[int]) -> dict[str, str]:
    """The whole text of these articles, at the same instant the snapshot shows them. Unknown ids are left out."""
    arts = [a for i in dict.fromkeys(article_ids) if (a := repo.get_article(c, i))]
    return {str(a.id): a.text for a in as_of(arts, repo.list_revisions(c, [a.id for a in arts]), clock(c)[0])[0]}


def updated_at(d, checked: dict[str, datetime], edited: dict[int, datetime]) -> datetime | None:
    """When the story last changed or was checked: an article first seen (a fetch), an edit seen, its facts read,
    or Refresh pressed. The reader shows it as "Updated"."""
    times = [a.first_seen_at for a in d.arts if a.first_seen_at] + [edited[a.id] for a in d.arts if a.id in edited]
    if d.id in checked:
        times.append(checked[d.id])
    return max(times, default=None)


def _story_payload(result: DigestResult, applied: list[Edit], checked: dict[str, datetime]) -> dict:
    edited: dict[int, datetime] = {}
    for e in applied:
        if e.seen_at and (e.article_id not in edited or e.seen_at > edited[e.article_id]):
            edited[e.article_id] = e.seen_at
    return {d.id: {"indep": d.indep, "copyOf": d.copy_of, "tier": d.tier, "lead": d.lead.id,
                   "extracted": d.extracted, "facts": d.facts, "pics": [a.id for a in d.pictured],
                   "updated": to_iso(updated_at(d, checked, edited))}
            for d in result.stories.values()}


def derived_payload(snap: Snapshot) -> dict:
    return {"asof": to_iso(snap.asof), "stories": _story_payload(snap.result, snap.applied, snap.checked),
            "totals": snap.result.totals}


def image_path(a: Article) -> str | None:
    """Where the page gets an article's headline image: from the app, or not at all (it shows a placeholder)."""
    return f"api/images/{a.image}" if a.image else None


# Tiers, leads and checks are independent across stories. Keep each story together, in creation
# order, with stable boundaries even when an article enters or leaves the window.
_GROUP_SIZE = 128
_PAGE_CACHE = BoundedCache(max_entries=256, max_weight=32 * 1024 * 1024)


@dataclass
class _PageGroup:
    stories: list[sqlite3.Row] = field(default_factory=list)
    articles: list[tuple[sqlite3.Row, bool]] = field(default_factory=list)
    evidence: list[tuple] = field(default_factory=list)
    checked: dict[str, datetime] = field(default_factory=dict)
    edits: list[Edit] = field(default_factory=list)

    def key(self, options: tuple, asof: datetime) -> bytes:
        # The window query, publication and revision cutoffs capture all effects of asof on
        # this group. Include the actual text, even if an edit left content_hash unchanged.
        inputs = (options, [tuple(r) for r in self.stories], [(tuple(r), live) for r, live in self.articles],
                  self.evidence, [(sid, t.isoformat()) for sid, t in self.checked.items()],
                  [(e.article_id, e.field, e.old, e.new, e.seen_at.isoformat(), e.seen_at <= asof) for e in self.edits])
        # Length-delimited primitive values. Format 2 ignores Python object sharing.
        return hashlib.sha256(marshal.dumps(inputs, 2)).digest()


def _page_groups(c: sqlite3.Connection, rows: list[sqlite3.Row], revs: list[Edit], asof: datetime
                 ) -> tuple[list[_PageGroup], int]:
    listed = {r["story_id"] for r in rows if r["story_id"]}
    story_rows = repo.page_stories(c, listed)
    groups: dict[int | None, _PageGroup] = defaultdict(_PageGroup)
    by_story = {}
    for r in story_rows:
        group = groups[r["seq"] // _GROUP_SIZE]
        group.stories.append(r)
        by_story[r["id"]] = group
    by_article = {}
    visible = set()
    for r in rows:
        group = by_story.get(r["story_id"]) or groups[None]  # ungrouped articles are sent too
        by_article[r["id"]] = group
        live = parse_iso(r["published_at"]) <= asof
        if live:
            visible.add(r["id"])
        group.articles.append((r, live))
    for e in revs:
        if e.article_id in by_article:
            by_article[e.article_id].edits.append(e)
    for r in repo.page_evidence(c, listed):
        by_story[r["story_id"]].evidence.append(tuple(r))
    for sid, at in repo.story_checked(c, listed).items():
        by_story[sid].checked[sid] = at

    return list(groups.values()), sum(e.article_id in visible and e.seen_at <= asof for e in revs)


def _build_group(c: sqlite3.Connection, group: _PageGroup, feeds: list[Feed], settings: Settings,
                 asof: datetime, art: Callable[[Article], dict]) -> tuple[list[dict], dict, dict]:
    stories = repo.list_stories(c, ids=[r["id"] for r in group.stories])
    arts, applied, _ = as_of([repo.article_from_row(r) for r, _ in group.articles], group.edits, asof)
    result = derive(stories, (a for a in arts if a.at <= asof), feeds, settings,
                    extracted={r["id"] for r in group.stories if r["extracted"]})
    return [art(a) for a in arts], _story_payload(result, applied, group.checked), result.totals


def full_state(c: sqlite3.Connection, cfg: Config, asof: datetime | None = None, *, defer_previews: bool = False) -> dict:
    # The route already has a read transaction. Direct callers also need the key and a cache
    # miss's story reads to see exactly the same database, even during a concurrent commit.
    if c.in_transaction:
        return _full_state(c, cfg, asof, defer_previews)
    with c:
        c.execute("BEGIN")
        return _full_state(c, cfg, asof, defer_previews)


def _full_state(c: sqlite3.Connection, cfg: Config, asof: datetime | None, defer_previews: bool) -> dict:
    now, frozen = clock(c)
    asof = asof or now
    settings = copy.deepcopy(user_settings.load(c))  # nested defaults are otherwise shared
    since = None if frozen else asof - timedelta(hours=float(settings.get("window", 72)))
    tz = user_settings.zone(settings, cfg.time.display_tz)
    rows = repo.page_articles(c, since)
    bookmarks = repo.bookmarks(c)
    sent = {r["id"] for r in rows}
    revs = repo.list_revisions(c, [*sent, *(r["article_id"] for r in bookmarks)])
    applied, pending = [e for e in revs if e.seen_at <= asof], [e for e in revs if e.seen_at > asof]
    applied_by: dict[int, list[dict]] = {}
    for e in applied:
        applied_by.setdefault(e.article_id, []).append({"field": e.field, "was": e.old, "now": e.new,
                                                        "seen": to_iso(e.seen_at)})

    def mark(r: sqlite3.Row) -> dict:
        """A bookmark. One whose article has left the window carries it, for the Saved view only."""
        d = {"id": r["article_id"], "savedAt": r["saved_at"]}
        if d["id"] not in sent and (a := repo.get_article(c, d["id"])) and a.at <= asof:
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

    groups, edits_count = _page_groups(c, rows, revs, asof)
    feeds = repo.list_feeds(c)
    rules = Settings.from_dict(settings)
    options = (tz, defer_previews, vars(rules), [(f.id, f.type, f.publisher) for f in feeds])
    stories, articles, derived = [], [], {}
    # Health and edit counts are window-wide, including edits of articles outside any story.
    totals = derive([], [], feeds, rules, edits_count=edits_count).totals
    for group in groups:
        stories.extend({"id": r["id"], "folder": r["folder_id"], "topic": r["topic"]} for r in group.stories)
        key = group.key(options, asof)
        hit = _PAGE_CACHE.get(key)
        if hit is None:
            part = _build_group(c, group, feeds, rules, asof, art)
            data = marshal.dumps(part)
            _PAGE_CACHE.put(key, data, weight=len(data))
        else:
            # Only decode bytes generated here, never external data. Each caller owns its
            # entire result, down to individual quotes, article edits and picture lists.
            part = marshal.loads(hit)
        batch, items, counts = part
        articles.extend(batch)
        derived.update(items)
        for name, count in counts.items():
            if name not in ("healthy", "edits"):
                totals[name] += count

    return {
        "date": long_date(now, tz),
        "now": fmt_hhmm(now, tz),
        "nowIso": to_iso(now),
        "day0": to_iso(local_day_start(now, tz)),
        "tzName": tz,
        "tz": tz_abbrev(now, tz),
        "frozenClock": frozen,
        "folders": [{"id": f.id, "name": f.name, "tone": f.tone} for f in repo.list_folders(c)],
        "feeds": [feed_out(c, f, cfg) for f in feeds],
        "stories": stories,
        "articles": sorted(articles, key=lambda a: a["id"]),
        "edits": [{"id": e.article_id, "field": e.field, "now": e.new, "seen": fmt_hhmm(e.seen_at, tz),
                   "seenIso": to_iso(e.seen_at)} for e in pending],
        "derived": {"asof": to_iso(asof), "stories": derived, "totals": totals},
        "settings": settings,
        "groupingModel": bool(cfg.grouping.dir),
        "bookmarks": [mark(r) for r in bookmarks],
        "read": repo.read_ids(c, [s["id"] for s in stories]),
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
    now, frozen = clock(c)
    asof = asof or now
    since = "" if frozen else to_iso(asof - timedelta(hours=float(user_settings.load(c).get("window", 72))))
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
    d = {"id": f.id, "name": f.name, "domain": f.domain, "publisher": f.publisher, "url": f.url, "folder": f.folder, "type": f.type,
         "country": f.country, "health": f.health, "note": f.note, "paused": f.paused, "cfg": f.cfg.model_dump(),
         "fetch": fetch_summary(c, f.id), "next_try_at": row["next_try_at"], "last_ok_at": row["last_ok_at"],
         "icon": icon_path(cfg, f.domain, row)}
    if f.video:
        d["video"] = True
    return d
