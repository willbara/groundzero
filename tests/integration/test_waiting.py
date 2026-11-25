"""`articles.waiting` marks the articles that are in no story, so the pipeline can find them without reading every
article. The database keeps it: it must stay right however a story gains or loses an article."""
from __future__ import annotations

import shutil
from datetime import timedelta

from gz import db as gzdb
from gz import repo
from gz.models import Article, Feed, Folder
from gz.time import utc_now

WRONG = ("SELECT a.title FROM articles a WHERE a.waiting <> "
         "NOT EXISTS (SELECT 1 FROM story_articles s WHERE s.article_id=a.id)")


def world(c):
    repo.upsert_folder(c, Folder(id="news", name="News"))
    for f in ("a", "b"):
        repo.upsert_feed(c, Feed(id=f, folder="news", name=f, url=f"https://x.test/{f}.xml"))


def article(c, feed: str, name: str, days: float = 0, story: str | None = None) -> int:
    at = utc_now() - timedelta(days=days)
    aid = repo.insert_article(c, Article(id=0, feed=feed, title=name, text=name, url=f"https://x.test/{name}",
                                         guid=name, at=at, first_seen_at=at))
    assert c.execute("SELECT title FROM articles WHERE id=?", (aid,)).fetchone()[0] == name  # the id is this article's
    if story:
        join(c, story, aid, at)
    return aid


def join(c, story: str, aid: int, at=None):
    at = at or utc_now()
    if not c.execute("SELECT 1 FROM stories WHERE id=?", (story,)).fetchone():
        repo.create_story(c, story, "news", at)
    repo.add_to_story(c, story, aid, at)


def waiting(c) -> set[str]:
    assert not [r[0] for r in c.execute(WRONG)]
    return {r[0] for r in c.execute("SELECT title FROM articles WHERE waiting=1")}


def test_the_mark_follows_stories(empty_db):
    with empty_db.tx() as c:
        world(c)
        lone = article(c, "a", "new")
        article(c, "a", "a1", story="s1")
        article(c, "b", "b1", story="s1")
        article(c, "a", "a2", story="s2")
        article(c, "b", "old", days=90, story="s3")
        assert waiting(c) == {"new"}
        join(c, "s4", lone)
        assert waiting(c) == set()
        c.execute("DELETE FROM stories WHERE id='s1'")  # its articles are in no story again
        assert waiting(c) == {"a1", "b1"}
        repo.delete_feed(c, "a")  # takes its articles and their story links
        assert waiting(c) == {"b1"}
        c.execute("DELETE FROM story_articles")  # what a regrouping script does
        assert waiting(c) == {"b1", "old"}
        repo.delete_old(c, utc_now() - timedelta(days=30))
        waiting(c)


def test_what_the_pipeline_gets_is_recent_articles_and_old_ones_still_waiting(empty_db):
    with empty_db.tx() as c:
        world(c)
        old_waiting = article(c, "a", "old-waiting", days=40)
        article(c, "a", "old-grouped", days=50, story="s-old")
        recent_grouped = article(c, "b", "recent-grouped", days=1, story="s-new")
        recent_waiting = article(c, "b", "recent-waiting", days=0.5)
        got = repo.article_ids_in_play(c, utc_now() - timedelta(days=3))
    assert got == [old_waiting, recent_grouped, recent_waiting]  # oldest first, each once


def test_adding_the_mark_to_a_database_that_has_articles(tmp_path):
    before = tmp_path / "migrations"
    before.mkdir()
    for p in gzdb.MIGRATIONS.glob("[0-9]*.sql"):
        if int(p.name[:4]) < 5:
            shutil.copy(p, before / p.name)
    c = gzdb.connect(tmp_path / "old.db")
    assert gzdb.init_schema(c, before) == 4
    world(c)
    c.execute("INSERT INTO stories(id,folder_id,created_at,last_at,seq) VALUES('s','news','2026','2026',0)")
    for i, name in enumerate(("grouped", "left-over"), 1):
        c.execute("INSERT INTO articles(id,feed_id,url,title,published_at,first_seen_at) VALUES(?,'a',?,?,'2026','2026')",
                  (i, f"https://x.test/{name}", name))
    c.execute("INSERT INTO story_articles(story_id,article_id,joined_at) VALUES('s',1,'2026')")
    assert gzdb.init_schema(c) >= 5
    assert waiting(c) == {"left-over"}
    article(c, "b", "after")
    assert waiting(c) == {"left-over", "after"}
