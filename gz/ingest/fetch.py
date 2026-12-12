"""Feed fetching: conditional GET, per-host concurrency, timeouts, backoff and feed health.

fetch_all() does network I/O only and returns FetchResults; store_result() writes one result to the DB
(new articles, revisions of known URLs, feed health). Keeping them apart makes both easy to test.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import re
import sqlite3
import time
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit
from xml.sax import SAXException

import feedparser
import httpx

from .. import repo
from ..models import Article, Feed
from ..time import parse_iso, to_iso
from . import clean, quality, revisions
from .ssrf import Guard, UnsafeURL

USER_AGENTS = {
    # "default" comes from config (honest, identifies the app)
    "reader": "Mozilla/5.0 (compatible; Groundzero/0.1; RSS reader; +https://github.com/)",
    "browser": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36",
}
ACCEPT = "application/rss+xml, application/atom+xml, application/xml;q=0.9, text/xml;q=0.8, */*;q=0.5"
INTERVALS = {"Every 30 min": 30, "Hourly": 60, "Every 3 hours": 180}
STALE_HOURS = 48
MAX_BODY = 8 * 1024 * 1024


@dataclass
class Entry:
    guid: str
    url: str
    title: str
    summary: str
    content: str            # content:encoded / atom content, as text ("" if none)
    published: datetime | None
    img: str | None


@dataclass
class FetchResult:
    feed_id: str
    status: int | None = None
    ms: float = 0
    not_modified: bool = False
    etag: str | None = None
    last_modified: str | None = None
    entries: list[Entry] = field(default_factory=list)
    error: str | None = None
    skipped: str | None = None


def user_agent(feed: Feed, default_ua: str) -> str:
    return USER_AGENTS.get(feed.cfg.ua, default_ua)


def _dt(struct) -> datetime | None:
    if not struct:
        return None
    try:
        return datetime(*struct[:6], tzinfo=UTC)
    except (TypeError, ValueError):
        return None


_IMG = re.compile(r"""<img[^>]+src=["']([^"']+)["']""", re.I)


def _image(e) -> str | None:
    for key in ("media_content", "media_thumbnail"):
        for m in e.get(key) or []:
            u = clean.safe_url(m.get("url"))
            if u and (key == "media_thumbnail" or (m.get("medium") in (None, "image")) or
                      str(m.get("type", "")).startswith("image")):
                return u
    for enc in e.get("enclosures") or []:
        if str(enc.get("type", "")).startswith("image"):
            if u := clean.safe_url(enc.get("href") or enc.get("url")):
                return u
    for html_ in [e.get("summary", "")] + [c.get("value", "") for c in e.get("content") or []]:
        if m := _IMG.search(html_ or ""):
            if u := clean.safe_url(m.group(1)):
                return u
    return None


def parse_feed(body: bytes | str, base_url: str = "") -> list[Entry]:
    d = feedparser.parse(body, response_headers={"content-location": base_url} if base_url else None)
    # A loosely formed feed can have entries and no recognised version; only a response without entries is in doubt.
    if not d.entries and (not d.get("version") or isinstance(d.get("bozo_exception"), SAXException)):
        raise ValueError("response is not a readable RSS or Atom feed")
    out = []
    for e in d.entries:
        url = clean.safe_url(e.get("link"))
        if not url:
            continue
        url = clean.canonical_url(url)
        title = clean.one_line(e.get("title"), 400)
        if not title:
            continue
        summary = clean.strip_boilerplate(clean.html_to_text(e.get("summary") or e.get("description") or "", 4000))
        content = clean.strip_boilerplate(
            "\n".join(clean.html_to_text(c.get("value", ""), 60000) for c in e.get("content") or []))
        if content.strip() == summary.strip():
            content = ""
        published = _dt(e.get("published_parsed")) or _dt(e.get("updated_parsed"))
        out.append(Entry(guid=(e.get("id") or url)[:1000], url=url, title=title, summary=summary, content=content,
                         published=published, img=_image(e)))
    return out


def feed_interval(feed: Feed, settings: dict) -> int:
    base = INTERVALS.get(settings.get("schedule", "Hourly"), 60)
    rule = (settings.get("folderRules") or {}).get(feed.folder) or {}
    return INTERVALS.get(feed.cfg.interval, INTERVALS.get(rule.get("schedule"), base))


def _cadence_at(row: sqlite3.Row, minutes: int) -> datetime | None:
    last = parse_iso(row["last_fetch_at"])
    return last + timedelta(minutes=minutes) if last else None


def next_fetch_at(c: sqlite3.Connection, settings: dict, now: datetime) -> datetime | None:
    """Earliest persisted deadline among the feeds that can be fetched."""
    deadlines = []
    for feed, row in repo.feeds_with_fetch_state(c):
        if not feed.paused:
            cadence = _cadence_at(row, feed_interval(feed, settings))
            backoff = parse_iso(row["next_try_at"])
            deadlines.append(max((at for at in (cadence, backoff) if at is not None), default=now))
    return min(deadlines, default=None)


def due(row: sqlite3.Row, now: datetime, interval_min: int) -> str | None:
    """Why a feed should not be fetched now, or None if it is due."""
    nt = parse_iso(row["next_try_at"])
    if nt and nt > now:
        return f"backing off until {to_iso(nt)}"
    if (at := _cadence_at(row, interval_min)) and at - timedelta(seconds=30) > now:
        return "not due"
    return None


class Fetcher:
    """Fetch many feeds with a global and a per-host concurrency limit."""

    def __init__(self, guard: Guard, default_ua: str, timeout_s: float = 20, per_host: int = 2, total: int = 8):
        self.guard, self.default_ua, self.timeout = guard, default_ua, timeout_s
        self.per_host, self.total = per_host, asyncio.Semaphore(total)
        self.hosts: dict[str, asyncio.Semaphore] = {}

    def _host_sem(self, url: str) -> asyncio.Semaphore:
        h = urlsplit(url).hostname or ""
        return self.hosts.setdefault(h, asyncio.Semaphore(self.per_host))

    async def fetch(self, client: httpx.AsyncClient, feed: Feed, etag: str | None, last_modified: str | None) -> FetchResult:
        res = FetchResult(feed_id=feed.id)
        headers = {"User-Agent": user_agent(feed, self.default_ua), "Accept": ACCEPT}
        if feed.cfg.cond:
            if etag:
                headers["If-None-Match"] = etag
            if last_modified:
                headers["If-Modified-Since"] = last_modified
        t0 = time.perf_counter()
        async with self.total, self._host_sem(feed.url):
            try:
                async with client.stream("GET", feed.url, headers=headers, timeout=self.timeout, follow_redirects=True) as r:
                    res.status = r.status_code
                    if r.status_code == 304:
                        res.not_modified = True
                        res.etag = r.headers.get("etag") or etag
                        res.last_modified = r.headers.get("last-modified") or last_modified
                        return res
                    if not r.is_success:
                        res.error = f"HTTP {r.status_code}"
                        return res
                    body = bytearray()
                    async for chunk in r.aiter_bytes(65536):
                        if len(body) + len(chunk) > MAX_BODY:
                            res.error = "feed too large"
                            return res
                        body.extend(chunk)
            except UnsafeURL as e:
                res.error = f"refused: {e}"
                return res
            except httpx.TimeoutException:
                res.error = "timeout"
                return res
            except httpx.HTTPError as e:
                res.error = f"{type(e).__name__}: {e}"[:200]
                return res
            finally:
                res.ms = (time.perf_counter() - t0) * 1000
        try:
            res.entries = parse_feed(bytes(body), str(r.url))
        except Exception as e:  # feedparser is lenient; anything else is a broken feed
            res.error = f"parse error: {e}"[:200]
        else:
            res.etag = r.headers.get("etag")
            res.last_modified = r.headers.get("last-modified")
        return res

    async def fetch_all(self, client: httpx.AsyncClient, jobs: Iterable[tuple[Feed, str | None, str | None]]) -> list[FetchResult]:
        return list(await asyncio.gather(*(self.fetch(client, f, et, lm) for f, et, lm in jobs)))


def _age(hours: int) -> str:
    return f"{hours} h" if hours <= 48 else f"{hours // 24} days"


def backoff_minutes(fail_count: int) -> int:
    return min(5 * 2 ** max(0, fail_count - 1), 6 * 60)


@dataclass
class StoreStats:
    new: list[int] = field(default_factory=list)
    revised: list[int] = field(default_factory=list)
    seen: int = 0
    stored: bool = False


def content_hash(title: str, summary: str) -> str:
    return hashlib.sha1(f"{title}\n{summary}".encode()).hexdigest()[:16]


def entry_text(e: Entry, feed_only: bool) -> tuple[str, bool]:
    if feed_only and len(e.content) > len(e.summary):
        return e.content, True
    return e.summary, False


def store_result(c: sqlite3.Connection, feed: Feed, res: FetchResult, now: datetime,
                 stale_hours: int = STALE_HOURS, *, feed_only: bool = False, use_validators: bool = True) -> StoreStats:
    """Write one fetch result: feed state and health, new articles, revisions of known ones."""
    stats = StoreStats()
    row = repo.feed_row(c, feed.id)
    if row is None or row["url"] != feed.url:  # the feed was removed or moved during the request
        return stats
    stats.stored = True
    c.execute("INSERT INTO feed_fetch_log(feed_id,at,status,ms,new_items,error) VALUES(?,?,?,?,?,?)",
              (feed.id, to_iso(now), res.status, round(res.ms, 1), 0, res.error))
    log_id = c.execute("SELECT last_insert_rowid()").fetchone()[0]
    if res.error:
        fails = (row["fail_count"] or 0) + 1
        repo.update_feed_fetch_state(c, feed.id, last_fetch_at=to_iso(now), fail_count=fails,
                                     next_try_at=to_iso(now + timedelta(minutes=backoff_minutes(fails))),
                                     health="err", health_note=res.error)
        return stats
    method = json.loads(row["cfg"]).get("ft", "reader")
    feed_only = feed_only or method == "feed"
    use_validators = use_validators and (method == feed.cfg.ft or not res.not_modified)
    for e in res.entries:
        published = min(e.published or now, now)
        text, full = entry_text(e, feed_only)
        existing = repo.article_row_by_url(c, e.url) or repo.article_row_by_guid(c, feed.id, e.guid)
        if existing:
            stats.seen += 1
            if existing["feed_id"] == feed.id and revisions.record(
                c, existing, e.title, e.summary, now, feed_content=text if full else None,
            ):
                stats.revised.append(existing["id"])
            continue
        if repo.was_deleted(c, feed.id, e.url, e.guid):
            continue
        art = Article(id=0, feed=feed.id, title=e.title, text=text, url=e.url, guid=e.guid, img=e.img,
                      quality=quality.classify(text, full), at=published, first_seen_at=now)
        aid = repo.insert_article(c, art, summary=e.summary, content_hash=content_hash(e.title, e.summary))
        if full:
            repo.update_article(c, aid, fulltext_note="feed content")
        stats.new.append(aid)
    newest = c.execute("SELECT MAX(published_at) FROM articles WHERE feed_id=?", (feed.id,)).fetchone()[0]
    stale = newest is None or parse_iso(newest) < now - timedelta(hours=stale_hours)
    repo.update_feed_fetch_state(
        c, feed.id, last_fetch_at=to_iso(now), last_ok_at=to_iso(now), fail_count=0, next_try_at=None,
        etag=res.etag if use_validators else None, last_modified=res.last_modified if use_validators else None,
        health="warn" if stale else "ok",
        health_note=(f"No new items in {_age(stale_hours)}" if newest else "Feed has no items") if stale else "")
    c.execute("UPDATE feed_fetch_log SET new_items=? WHERE id=?", (len(stats.new), log_id))
    return stats
