"""The everyday steps read what they need, not the whole archive. Cost is counted in SQLite's own work (virtual
machine steps), not time, so the check is the same on any machine."""
from __future__ import annotations

import asyncio
from datetime import timedelta

import pytest
from conftest import offline_resolver
from fastapi.testclient import TestClient

from gz import repo, settings
from gz.api.routes_data import export
from gz.api.state import full_state, full_texts
from gz.config import Config
from gz.ingest import fetch
from gz.models import Article, Edit, Feed, Folder
from gz.pipeline import cluster, runner
from gz.server import create_app
from gz.time import to_iso, utc_now

FEEDS = ("a", "b", "c")


def add(c, feed: str, name: str, at, story: str | None = None, **over) -> int:
    aid = repo.insert_article(c, Article(id=0, feed=feed, title=name, text=f"{name} " + "word " * 80, quality="F",
                                         url=f"https://x.test/{name}", guid=name, at=at, first_seen_at=at, **over))
    if story:
        if not c.execute("SELECT 1 FROM stories WHERE id=?", (story,)).fetchone():
            repo.create_story(c, story, "news", at)
        repo.add_to_story(c, story, aid, at)
    return aid


def archive(c, n: int, start: int = 0):
    """`n` old articles, each its own story, with a compared story, a read mark and an edit here and there."""
    long_ago = utc_now() - timedelta(days=200)
    for i in range(start, start + n):
        at = long_ago + timedelta(minutes=i)
        aid = add(c, FEEDS[i % 3], f"old{i}", at, f"s-old{i}", img=f"https://x.test/old{i}.jpg")
        if FEEDS[i % 3] != "c":  # "c" stands for a coverage-only source: its pages are never fetched
            c.execute("UPDATE articles SET fulltext_at=? WHERE id=?", (to_iso(at), aid))
        if i % 5 == 0:
            repo.read_set(c, f"s-old{i}", True)
            repo.add_revision(c, Edit(article_id=aid, field="title", old="was", new="now", seen_at=at))
            repo.save_story_facts(c, f"s-old{i}", {"shared": [], "numbers": [], "unique": [], "claims": [], "dropped": []},
                                  None, "m", "v", "sig")
            c.execute("INSERT INTO facts(story_id,article_id,feed_id,kind,text,quote) VALUES(?,?,'a','unique','t','q')",
                      (f"s-old{i}", aid))


@pytest.fixture
def live(empty_db):
    """A live-clock database: two recent stories, one saved article from long ago, and a small archive."""
    now = utc_now()
    with empty_db.tx() as c:
        repo.upsert_folder(c, Folder(id="news", name="News"))
        for f in FEEDS:
            repo.upsert_feed(c, Feed(id=f, folder="news", name=f, url=f"https://x.test/{f}.xml"))
        for f in FEEDS:
            add(c, f, f"fresh-{f}", now - timedelta(hours=2), "s-fresh")
        solo = add(c, "a", "fresh-solo", now - timedelta(hours=3), "s-solo")
        repo.add_revision(c, Edit(article_id=solo, field="title", old="solo before", new="fresh-solo",
                                  seen_at=now - timedelta(hours=1)))
        saved = add(c, "b", "kept-from-long-ago", now - timedelta(days=90), "s-saved")
        repo.add_revision(c, Edit(article_id=saved, field="title", old="saved before", new="kept-from-long-ago",
                                  seen_at=now - timedelta(days=89)))
        repo.bookmark_set(c, saved, True)
        repo.read_set(c, "s-fresh", True)
        archive(c, 40)
    return empty_db


def test_the_page_gets_only_what_it_shows(live, cfg):
    state = full_state(live.conn, cfg)
    assert {s["id"] for s in state["stories"]} == {"s-fresh", "s-solo"} == set(state["derived"]["stories"])
    assert state["read"] == ["s-fresh"]
    assert {a["h"] for a in state["articles"]} == {"fresh-a", "fresh-b", "fresh-c", "fresh-solo"}
    assert [a["ed"][0]["was"] for a in state["articles"] if "ed" in a] == ["solo before"]
    (mark,) = state["bookmarks"]  # the saved article outside the window still comes whole, edit included
    assert mark["article"]["h"] == "kept-from-long-ago" and mark["article"]["ed"][0]["was"] == "saved before"
    assert export(live.conn).body.count(b"kept-from-long-ago") >= 1
    old = live.conn.execute("SELECT id FROM articles WHERE title='old0'").fetchone()[0]
    assert full_texts(live.conn, [old])[str(old)].startswith("old0 ")


class Ctx:
    """What the tally stage reads from a run."""

    def __init__(self, db):
        self.db, self.settings, self.now = db, settings.load(db.conn), utc_now()
        self.services, self.stats = {}, {}

    def log(self, *a, **k):
        pass


def work(db, step) -> int:
    """SQLite virtual machine steps (in hundreds) that `step` takes; whatever it writes is undone."""
    n = [0]

    def tick():
        n[0] += 1

    c = db.conn
    c.execute("BEGIN")
    try:
        c.set_progress_handler(tick, 100)
        step()
    finally:
        c.set_progress_handler(None, 0)
        c.execute("ROLLBACK")
    return n[0]


def steps(db) -> dict:
    c, cfg, now = db.conn, Config(), utc_now()
    feeds = repo.list_feeds(c)
    entry = lambda name: fetch.Entry(guid=name, url=f"https://x.test/{name}", title=name, summary="s", content="",  # noqa: E731
                                     published=now, img=None)
    fresh = c.execute("SELECT id FROM articles WHERE title='fresh-a'").fetchone()[0]

    def new_story():
        aid = add(c, "a", "unplaced", now)
        repo.create_story(c, f"s{aid}", "news", now)

    return {
        "the page's data": lambda: full_state(c, cfg),
        "export": lambda: export(c),
        "full text of a listed article": lambda: full_texts(c, [fresh]),
        "storing a changed feed": lambda: [fetch.store_result(c, f, fetch.FetchResult(
            feed_id=f.id, status=200, entries=[entry(f"fresh-{f.id}"), entry(f"brand-new-{f.id}")]), now) for f in feeds],
        "storing an unchanged feed": lambda: [fetch.store_result(c, f, fetch.FetchResult(
            feed_id=f.id, status=304, not_modified=True), now) for f in feeds],
        "pages waiting for full text": lambda: runner.full_text_queue(c, ["a", "b"], ["c"], 600, now - timedelta(hours=72)),
        "counting text quality": lambda: repo.article_text_counts(c, now - timedelta(hours=72)),
        "page furniture": lambda: repo.drop_page_furniture(
            c, since=now - timedelta(days=settings.DEFAULTS["furnitureDays"])),
        # 10, not the usual 50, so even the small archive has more per source than are read
        "which feeds are paywalled": lambda: repo.walled_feeds(c, FEEDS, recent=10),
        # what the embed and grouping steps look at: the window's articles and any still waiting for a story
        "articles to embed and group": lambda: repo.article_ids_in_play(c, now - timedelta(hours=72)),
        "headline images to fetch": lambda: repo.image_queue(c, now - timedelta(hours=72), 3, 600),
        "tidying stored images": lambda: (repo.forget_missing_images(c, []),
                                          repo.drop_old_images(c, now - timedelta(hours=72)), repo.images_in_use(c)),
        "numbering a new story": new_story,
        # one article must be waiting, or grouping returns before it looks for stories
        "stories still open to join": lambda: (add(c, "a", "waiting", now), cluster.cluster_new(c, {}, cluster.Params())),
        "tally": lambda: asyncio.run(runner.STAGE_FUNCS["tally"](Ctx(db))),
    }


def test_everyday_steps_do_not_grow_with_the_archive(live):
    small = {name: work(live, step) for name, step in steps(live).items()}
    with live.tx() as c:
        archive(c, 1500, start=40)
    big = {name: work(live, step) for name, step in steps(live).items()}
    # Grouping still looks through the archive for articles without a story (in cluster.py, which is frozen for the
    # grouping tests): through an index, so each old article costs little, but not nothing.
    waiting = big.pop("stories still open to join") - small.pop("stories still open to join")
    assert waiting * 100 / 1500 < 25, f"{waiting * 100 / 1500:.0f} steps per old article"
    grew = {k: (small[k], big[k]) for k in big if big[k] > 1.5 * small[k] + 20}
    assert not grew, f"work grew with the archive (before, after): {grew}"


def test_a_furniture_page_is_still_caught_when_the_check_looks_only_at_recent_ones(empty_db):
    now = utc_now()
    block = "Most read this week: " + "another headline · " * 30

    def page(c, name, days, text=block):
        aid = add(c, "a", name, now - timedelta(days=days))
        c.execute("UPDATE articles SET text=?, summary=? WHERE id=?", (text, f"summary of {name}", aid))
        return aid

    with empty_db.tx() as c:
        repo.upsert_folder(c, Folder(id="news", name="News"))
        repo.upsert_feed(c, Feed(id="a", folder="news", name="a"))
        old = [page(c, "old-1", 40), page(c, "old-2", 40, "Something else entirely. " * 30)]
        recent = [page(c, "new-1", 1), page(c, "new-2", 2)]
        backdated = page(c, "backdated", 45)  # published long ago, page fetched just now
        got = repo.drop_page_furniture(c, since=now - timedelta(days=14), also=[backdated])
        assert sorted(got) == sorted([*recent, backdated]) and not set(got) & set(old)
        later = page(c, "new-3", 0)  # one more copy alone: the opening is remembered
        assert repo.drop_page_furniture(c, since=now - timedelta(days=14)) == [later]


def test_how_far_back_the_furniture_check_looks_is_a_setting(cfg, empty_db):
    block = "Most read this week: " + "another headline · " * 30
    at = utc_now() - timedelta(days=20)
    with empty_db.tx() as c:
        repo.upsert_folder(c, Folder(id="news", name="News"))
        repo.upsert_feed(c, Feed(id="a", folder="news", name="a"))
        for name in ("one", "two"):
            aid = add(c, "a", name, at)
            c.execute("UPDATE articles SET text=?, summary=?, fulltext_at=? WHERE id=?",
                      (block, f"summary of {name}", to_iso(at), aid))
    texts = lambda: {r[0] for r in empty_db.conn.execute("SELECT text FROM articles")}  # noqa: E731
    with TestClient(create_app(cfg, empty_db, resolver=offline_resolver)) as client:
        def check():
            r = client.post("/api/runs", json={"stages": ["quality"], "wait": True}).json()
            assert r["status"] == "ok", r["log"]

        assert client.get("/api/state").json()["settings"]["furnitureDays"] == 14
        assert client.put("/api/settings", json={"furnitureDays": 3}).status_code == 422
        check()  # both are older than 14 days and neither was just fetched
        assert texts() == {block}
        client.put("/api/settings", json={"furnitureDays": 30}).raise_for_status()
        check()
        assert texts() == {"summary of one", "summary of two"}
