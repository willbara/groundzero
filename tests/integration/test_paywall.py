"""Which sources count as paywalled on "Auto" (they are coverage-only: never sent to fact extraction). It follows
what their recent pages did, so one walled page doesn't mark a source and the mark goes when the pages open again."""
from __future__ import annotations

import json
from datetime import timedelta

from conftest import offline_resolver
from fastapi.testclient import TestClient

from gz import repo
from gz.models import Article, Feed, Folder
from gz.server import create_app
from gz.time import to_iso, utc_now

FULL = ("F", "")
WALL = ("T", "subscribe wall")
SHUT = ("T", "HTTP 401")
SILENT = [("T", "ReadTimeout"), ("T", "HTTP 403"), ("P", "only 300 characters extracted"),
          ("T", "page furniture, not the article: kept the feed summary")]


def pages(c, feed: str, outcomes, newest_hours_ago: int = 1, **cfg):
    """A source whose pages have all been tried, with these outcomes, newest first."""
    if not repo.get_feed(c, feed):
        f = Feed(id=feed, folder="news", name=feed, url=f"https://x.test/{feed}.xml")
        repo.upsert_feed(c, f.model_copy(update={"cfg": f.cfg.model_copy(update=cfg)}))
    for i, (quality, note) in enumerate(outcomes):
        at = utc_now() - timedelta(hours=newest_hours_ago, minutes=i)
        aid = repo.insert_article(c, Article(id=0, feed=feed, title=f"{feed} {i}", text=f"{feed} {i} {newest_hours_ago}",
                                             url=f"https://x.test/{feed}/{newest_hours_ago}/{i}", quality=quality,
                                             guid=f"{feed}-{newest_hours_ago}-{i}", at=at, first_seen_at=at))
        c.execute("UPDATE articles SET fulltext_at=?, fulltext_note=? WHERE id=?", (to_iso(at), note, aid))


def marked(cfg, db) -> list[str]:
    """Run the full-text step (nothing is left to fetch) and read the list it leaves."""
    with TestClient(create_app(cfg, db, resolver=offline_resolver)) as client:
        r = client.post("/api/runs", json={"stages": ["quality"], "wait": True}).json()
        assert r["status"] == "ok" and r["stats"]["fulltext_tried"] == 0, r["log"]
        return client.get("/api/state").json()["paywallHint"]


def test_a_source_is_marked_only_when_walls_outnumber_full_pages(cfg, empty_db):
    with empty_db.tx() as c:
        repo.upsert_folder(c, Folder(id="news", name="News"))
        pages(c, "one-wall", [WALL] + [FULL] * 9)
        pages(c, "mostly-walled", [WALL] * 16 + [FULL] * 4)
        pages(c, "refuses", [SHUT] * 5 + [("P", "HTTP 402")] + [FULL])
        pages(c, "even", [WALL] * 3 + [FULL] * 3)
        pages(c, "says-nothing", SILENT * 3)
        pages(c, "walls-among-silence", SILENT * 3 + [WALL])
        pages(c, "never-tried", [])
        pages(c, "told-yes", [WALL] * 3, paywall="yes")
        pages(c, "told-no", [WALL] * 3, paywall="no")
        # whatever an earlier version or a demo list left behind is not evidence
        repo.meta_set(c, "paywall_hint", json.dumps(["never-tried", "one-wall", "says-nothing"]))
    assert marked(cfg, empty_db) == ["mostly-walled", "refuses", "walls-among-silence"]


def test_the_mark_goes_when_the_pages_open_again(cfg, empty_db):
    with empty_db.tx() as c:
        repo.upsert_folder(c, Folder(id="news", name="News"))
        pages(c, "feed", [WALL] * 40, newest_hours_ago=48)
    assert marked(cfg, empty_db) == ["feed"]
    with empty_db.tx() as c:
        pages(c, "feed", [FULL] * 30)  # 30 newer than the walls: of the latest 50, walls are now the fewer
    assert marked(cfg, empty_db) == []
