"""Deleting old articles (off by default): whole stories go once nothing in them is recent. Saved articles and each
source's latest stay, and a deleted item stays deleted while its feed still lists it."""
from __future__ import annotations

from datetime import timedelta
from email.utils import format_datetime

import pytest
from test_ingest import NEWS, ingest_client, run_ingest  # noqa: F401 - ingest_client is a fixture

from gz import repo
from gz.models import Article, Feed, Folder
from gz.time import to_iso, utc_now

OLD, RECENT = 60, 1  # days


def add(c, feed: str, name: str, days: float, story: str | None = None) -> int:
    at = utc_now() - timedelta(days=days)
    aid = repo.insert_article(c, Article(id=0, feed=feed, title=name, text=name, url=f"https://x.test/{name}",
                                         guid=name, at=at, first_seen_at=at))
    if story:
        if not c.execute("SELECT 1 FROM stories WHERE id=?", (story,)).fetchone():
            repo.create_story(c, story, "news", at)
        repo.add_to_story(c, story, aid, at)
    return aid


def titles(c) -> set[str]:
    return {r[0] for r in c.execute("SELECT title FROM articles")}


@pytest.fixture
def aged(empty_db):
    with empty_db.tx() as c:
        repo.upsert_folder(c, Folder(id="news", name="News"))
        for fid in ("a", "b", "quiet"):
            repo.upsert_feed(c, Feed(id=fid, folder="news", name=fid))
        add(c, "a", "old-alone", OLD, "s-old")
        add(c, "b", "old-alone-b", OLD, "s-old")
        add(c, "a", "old-but-ongoing", OLD, "s-live")
        add(c, "b", "newer-in-same-story", RECENT, "s-live")
        saved = add(c, "a", "old-saved", OLD, "s-saved")
        add(c, "b", "old-beside-saved", OLD, "s-saved")
        add(c, "a", "old-never-grouped", OLD)
        add(c, "a", "recent", RECENT, "s-new")
        add(c, "b", "just-inside", 29.9, "s-edge")
        add(c, "quiet", "quiet-earlier", OLD + 10, "s-quiet-1")
        add(c, "quiet", "quiet-latest", OLD + 5, "s-quiet-2")
        repo.bookmark_set(c, saved, True)
        for sid in ("s-old", "s-live"):
            c.execute("INSERT INTO facts(story_id, article_id, feed_id, kind, text, quote) "
                      "SELECT story_id, article_id, 'a', 'unique', 't', 'q' FROM story_articles WHERE story_id=? LIMIT 1", (sid,))
            c.execute("INSERT INTO story_facts(story_id, facts, created_at) VALUES(?, '{}', ?)", (sid, to_iso(utc_now())))
            repo.read_set(c, sid, True)
            repo.log_story_event(c, sid, "refused_join", {})
            repo.meta_set(c, f"facts_flags:{sid}", "{}")
    return empty_db


def test_only_what_is_wholly_old_goes(aged):
    with aged.tx() as c:
        gone = repo.delete_old(c, utc_now() - timedelta(days=30))
    c = aged.conn
    assert titles(c) == {"old-but-ongoing", "newer-in-same-story", "old-saved", "old-beside-saved", "recent",
                         "just-inside", "quiet-latest"}
    assert len(gone) == 4  # old-alone, old-alone-b, old-never-grouped, quiet-earlier
    assert {r[0] for r in c.execute("SELECT id FROM stories")} == {"s-live", "s-saved", "s-new", "s-edge", "s-quiet-2"}
    for table in ("facts", "story_facts", "read_state", "story_events"):
        assert {r[0] for r in c.execute(f"SELECT story_id FROM {table}")} == {"s-live"}, table
    assert repo.meta_get(c, "facts_flags:s-old") is None and repo.meta_get(c, "facts_flags:s-live") == "{}"
    assert c.execute("SELECT COUNT(*) FROM bookmarks").fetchone()[0] == 1
    assert c.execute("PRAGMA foreign_key_check").fetchall() == []
    with aged.tx() as t:
        assert repo.delete_old(t, utc_now() - timedelta(days=30)) == []  # nothing more the second time


def feed_xml(*items: tuple[str, float | None], guids: dict[str, str] | None = None, links: dict[str, str] | None = None) -> str:
    """RSS with these (name, age in days) items; an age of None leaves the date out."""
    body = ""
    for name, days in items:
        date = "" if days is None else f"<pubDate>{format_datetime(utc_now() - timedelta(days=days))}</pubDate>"
        body += (f"<item><title>{name}</title><link>{(links or {}).get(name, f'https://x.test/{name}')}</link>"
                 f"<guid isPermaLink='false'>{(guids or {}).get(name, name)}</guid>{date}<description>{name}</description></item>")
    return f"<?xml version='1.0'?><rss version='2.0'><channel><title>t</title>{body}</channel></rss>"


def keep_days(client, days: int):
    return client.put("/api/settings", json={"deleteAfter": days})


def test_off_by_default_and_only_offered_periods(ingest_client):  # noqa: F811 (an imported fixture)
    client, srv, db = ingest_client
    assert client.get("/api/state").json()["settings"]["deleteAfter"] == 0
    srv.set(NEWS, feed_xml(("fresh", 0.1), ("ancient", 400)))
    run = run_ingest(client)
    assert {"fresh", "ancient"} <= titles(db.conn) and not run["stats"].get("deleted")
    assert keep_days(client, 1).status_code == 422 and keep_days(client, 30).status_code == 200


def test_a_deleted_item_does_not_come_back(ingest_client):  # noqa: F811 (an imported fixture)
    client, srv, db = ingest_client
    keep_days(client, 30)
    items = [("fresh", 0.1), ("stale", 90), ("undated", None)]
    srv.set(NEWS, feed_xml(*items))
    first = run_ingest(client)
    kept = titles(db.conn)
    assert {"fresh", "undated"} <= kept and "stale" not in kept  # arrived already too old
    assert first["stats"]["deleted"] >= 1 and any("over 30 days old" in line["html"] for line in first["log"])
    npr_new = db.conn.execute("SELECT COUNT(*) FROM articles WHERE feed_id=?", (NEWS,)).fetchone()[0]
    assert npr_new == 2 and first["stats"]["new"] == db.conn.execute("SELECT COUNT(*) FROM articles").fetchone()[0]

    with db.tx() as c:  # an item without a date counts from when it arrived; let that day pass
        c.execute("UPDATE articles SET published_at=?, first_seen_at=? WHERE title='undated'",
                  (to_iso(utc_now() - timedelta(days=45)),) * 2)
    srv.set(NEWS, feed_xml(*items))  # the feed changes (new ETag) and still lists everything
    second = run_ingest(client)
    assert "undated" not in titles(db.conn) and second["stats"]["new"] == 0
    # neither a new address with the same ID nor a new ID at the same address brings it back
    for change in ({"links": {"stale": "https://x.test/moved"}}, {"guids": {"stale": "renumbered"}}):
        srv.set(NEWS, feed_xml(*items, **change))
        run = run_ingest(client)
        assert run["stats"]["new"] == 0 and titles(db.conn) & {"stale", "undated"} == set(), change
    keep_days(client, 0)  # turning it off doesn't resurrect what was deleted
    srv.set(NEWS, feed_xml(*items))
    assert run_ingest(client)["stats"]["new"] == 0


def test_a_quiet_source_keeps_its_latest(ingest_client):  # noqa: F811 (an imported fixture)
    client, srv, db = ingest_client
    keep_days(client, 14)
    srv.set(NEWS, feed_xml(("older", 200), ("latest", 100)))
    run_ingest(client)
    assert [r[0] for r in db.conn.execute("SELECT title FROM articles WHERE feed_id=?", (NEWS,))] == ["latest"]
    run_ingest(client)  # 304
    feed = db.conn.execute("SELECT health_note FROM feeds WHERE id=?", (NEWS,)).fetchone()
    assert feed["health_note"] == "No new items in 48 h"
