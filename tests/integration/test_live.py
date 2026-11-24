"""Opt-in: real network. `uv run pytest -m live`"""
from __future__ import annotations

import pytest

from gz.ingest.fetch import Fetcher
from gz.ingest.ssrf import Guard
from gz.models import Feed, FeedCfg

LIVE_FEEDS = [
    ("npr", "https://feeds.npr.org/1001/rss.xml"),
    ("ars", "https://feeds.arstechnica.com/arstechnica/index"),
    ("guardian", "https://www.theguardian.com/world/rss"),
]


@pytest.mark.live
async def test_three_real_feeds():
    g = Guard()
    fetcher = Fetcher(g, "Groundzero/0.1 (+personal news digest; test run)")
    async with g.client() as client:
        results = await fetcher.fetch_all(client, [(Feed(id=i, folder="x", name=i, url=u, cfg=FeedCfg(ua="reader" if i == "guardian" else "default")), None, None)
                                                   for i, u in LIVE_FEEDS])
    for r in results:
        assert r.error is None, (r.feed_id, r.error)
        assert r.status == 200 and len(r.entries) >= 5, (r.feed_id, r.status, len(r.entries))
        assert all(e.url.startswith("https://") and e.title for e in r.entries)
        print(r.feed_id, r.status, f"{r.ms:.0f} ms", len(r.entries), "items · etag", bool(r.etag), "· last-modified", bool(r.last_modified))
