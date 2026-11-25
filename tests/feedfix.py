"""Recorded feed responses for ingest tests, built from the fixture's real RSS items (demo/data.js)."""
from __future__ import annotations

import functools
from email.utils import format_datetime
from xml.sax.saxutils import escape

from gz import fixture, repo
from gz.db import Database
from gz.models import Feed, FeedCfg, Folder


class _OnFirstUse:
    """The demo fixture, read when a test first asks for something in it: importing this module reads nothing,
    so tests that only borrow a helper from here run without demo/."""

    @functools.cached_property
    def _loaded(self) -> fixture.Fixture:
        return fixture.load()

    def __getattr__(self, name: str):
        if name.startswith("_"):  # pytest looks over every object in a test module: that must not read it
            raise AttributeError(name)
        return getattr(self._loaded, name)


FX = _OnFirstUse()
PUBLIC_IP = "93.184.216.34"
FEED_IDS = ("npr", "pbs", "ars")


def feed_url(fid: str) -> str:
    return f"https://feeds.example.test/{fid}.xml"


def rss(fid: str, edits: dict[int, dict] | None = None, extra: str = "") -> str:
    edits = edits or {}
    items = []
    for a in (a for a in FX.articles if a.feed == fid):
        e = edits.get(a.id, {})
        img = f'<media:content url="{escape(a.img)}" medium="image"/>' if a.img else ""
        items.append(f"""<item><title>{escape(e.get("title", a.title))}</title><link>{escape(a.url)}</link>
<guid isPermaLink="true">{escape(a.url)}</guid><pubDate>{format_datetime(a.at)}</pubDate>
<description>{escape(e.get("text", a.text))}</description>{img}</item>""")
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:media="http://search.yahoo.com/mrss/"><channel><title>{fid}</title>
<link>https://{fid}.example.test/</link>{"".join(items)}{extra}</channel></rss>"""


async def fake_resolver(host: str, port: int) -> list[str]:
    if host.endswith(".internal-lan.test"):
        return ["192.168.1.20"]
    if host.endswith(".rebind.test"):
        return ["127.0.0.1"]
    return [PUBLIC_IP]


def seed_feeds(db: Database, ids=FEED_IDS) -> list[Feed]:
    feeds = []
    with db.tx() as c:
        for f in FX.folders:
            repo.upsert_folder(c, f)
        for i, fid in enumerate(ids):
            src = next(f for f in FX.feeds if f.id == fid)
            f = Feed(id=fid, folder=src.folder, name=src.name, domain=src.domain, url=feed_url(fid), type=src.type,
                     country=src.country, cfg=FeedCfg(ft="feed"), sort=i)
            repo.upsert_feed(c, f)
            feeds.append(f)
    return feeds


__all__ = ["FX", "Folder", "rss", "feed_url", "fake_resolver", "seed_feeds", "PUBLIC_IP"]
