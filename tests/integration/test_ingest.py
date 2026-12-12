"""Phase 4 acceptance: real ingest against recorded feed responses (respx), no network."""
from __future__ import annotations

import re
from datetime import timedelta
from urllib.parse import urlsplit

import httpx
import pytest
import respx
from fastapi.testclient import TestClient
from feedfix import FX, fake_resolver, feed_ids, feed_url, rss, seed_feeds

from gz import repo
from gz.models import Article
from gz.server import create_app
from gz.time import utc_now

FEED_IDS = feed_ids()
NEWS, WALLED, TECH = FEED_IDS  # the stand-in's feeds; WALLED's article pages stop at a paywall


class FeedServer:
    """Serves recorded RSS with ETags; a changed body gets a new ETag; matching If-None-Match → 304."""

    def __init__(self):
        self.bodies = {fid: rss(fid) for fid in FEED_IDS}
        self.version = dict.fromkeys(FEED_IDS, 1)
        self.hits: list[tuple[str, int]] = []
        self.fail: int | None = None          # answer every request with this status
        self.redirect: str | None = None      # answer every request with a 302 to this URL

    def set(self, fid: str, body: str):
        self.bodies[fid] = body
        self.version[fid] += 1

    def handler(self, request: httpx.Request) -> httpx.Response:
        if self.fail:
            return httpx.Response(self.fail)
        if self.redirect:
            return httpx.Response(302, headers={"Location": self.redirect})
        fid = request.url.path.strip("/").removesuffix(".xml")
        etag = f'"{fid}-v{self.version[fid]}"'
        if request.headers.get("if-none-match") == etag:
            self.hits.append((fid, 304))
            return httpx.Response(304, headers={"ETag": etag})
        self.hits.append((fid, 200))
        return httpx.Response(200, text=self.bodies[fid], headers={"ETag": etag, "Content-Type": "application/rss+xml"})


@pytest.fixture
def ingest_client(cfg, empty_db):
    seed_feeds(empty_db)
    srv = FeedServer()
    with respx.mock(assert_all_called=False) as mock:
        mock.get(url__regex=r"https://feeds\.example\.test/.*").mock(side_effect=srv.handler)
        srv.metadata = mock.get(url__regex=r"http://169\.254\.169\.254/.*").mock(return_value=httpx.Response(200, text="SECRET"))
        app = create_app(cfg, empty_db, resolver=fake_resolver)
        with TestClient(app) as client:
            yield client, srv, empty_db


def run_ingest(client, force=True):
    r = client.post("/api/runs", json={"stages": ["ingest"], "force": force, "wait": True})
    assert r.status_code == 200, r.text
    return r.json()


def test_ingest_fetches_configured_feeds(ingest_client):
    client, srv, db = ingest_client
    run = run_ingest(client)
    assert run["status"] == "ok", run["log"]
    assert sorted(f for f, _ in srv.hits) == sorted(FEED_IDS)
    n = db.conn.execute("SELECT COUNT(*) FROM articles").fetchone()[0]
    assert n == sum(1 for a in FX.articles if a.feed in FEED_IDS)
    assert run["stats"]["new"] == n and run["stats"]["errors"] == 0
    # stored values are the feed's, cleaned; quality classified from the summary
    a = db.conn.execute("SELECT * FROM articles WHERE url=?", (FX.articles[0].url,)).fetchone()
    assert a["title"] == FX.articles[0].title and a["text_quality"] in ("P", "T") and a["img"]
    feeds = {r["id"]: r for r in db.conn.execute("SELECT * FROM feeds")}
    assert all(f["etag"] and f["last_ok_at"] for f in feeds.values())


def test_second_run_is_mostly_304(ingest_client):
    client, srv, db = ingest_client
    run_ingest(client)
    srv.hits.clear()
    run = run_ingest(client)
    assert [s for _, s in srv.hits] == [304] * len(FEED_IDS)
    assert run["stats"]["not_modified"] == len(FEED_IDS) and run["stats"]["new"] == 0
    assert any("3 of 3 feeds answered 304" in line["html"] for line in run["log"])


def test_non_feed_http_200_counts_as_failure_and_preserves_validators(ingest_client):
    client, srv, db = ingest_client
    run_ingest(client)
    old = repo.feed_row(db.conn, NEWS)
    srv.set(NEWS, "<html><title>Maintenance</title></html>")
    assert run_ingest(client)["stats"]["errors"] == 1
    latest = repo.feed_row(db.conn, NEWS)
    assert latest["fail_count"] == 1
    assert latest["etag"] == old["etag"] and latest["last_ok_at"] == old["last_ok_at"]
    srv.set(NEWS, '<rss version="2.0"><channel><title>Empty feed</title></channel></rss>')
    assert run_ingest(client)["stats"]["errors"] == 0
    assert repo.feed_row(db.conn, NEWS)["fail_count"] == 0


def test_global_feed_only_reads_existing_full_feed_content_and_invalidates_vectors(ingest_client):
    client, srv, db = ingest_client
    art = next(a for a in FX.articles if a.feed == NEWS)
    long_text = ("The library opened a new reading room next to the park. " * 40).strip()
    srv.set(NEWS, f'''<rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/">
        <channel><title>News</title><item><title>Library report</title><link>{art.url}</link>
        <description>Short feed summary.</description><content:encoded><![CDATA[<p>{long_text}</p>]]></content:encoded>
        </item></channel></rss>''')
    assert client.patch(f"/api/feeds/{NEWS}", json={"cfg": {"ft": "reader"}}).status_code == 200
    run_ingest(client)
    old = repo.article_row_by_url(db.conn, art.url)
    assert old["text"] == "Short feed summary."
    db.conn.execute("INSERT INTO embeddings(article_id, model, dim, vec) VALUES (?, 'old', 1, ?)",
                    (old["id"], bytes(4)))
    assert client.put("/api/settings", json={"fulltext": "feed"}).status_code == 200
    run_ingest(client)
    latest = repo.article_row_by_url(db.conn, art.url)
    assert latest["text"] == long_text and latest["text_quality"] == "F"
    assert not db.conn.execute("SELECT 1 FROM embeddings WHERE article_id=?", (old["id"],)).fetchone()
    assert client.post(f"/api/feeds/{NEWS}/test").json()["fulltext"]["method"] == "feed content"


async def test_feed_body_limit_stops_reading_the_stream_early(empty_db, monkeypatch):
    from gz.ingest import fetch
    from gz.ingest.ssrf import Guard

    class FeedBody(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b"x" * 65536
            yield b"y" * 65536
            pytest.fail("reader consumed the tail after crossing the byte limit")

    monkeypatch.setattr(fetch, "MAX_BODY", 66000)
    transport = httpx.MockTransport(lambda _: httpx.Response(200, stream=FeedBody()))
    fetcher = fetch.Fetcher(Guard(resolver=fake_resolver), "test")
    async with httpx.AsyncClient(transport=transport) as client:
        result = await fetcher.fetch(client, seed_feeds(empty_db)[0], None, None)
    assert result.error == "feed too large" and not result.entries


def test_not_due_feeds_are_skipped_without_force(ingest_client):
    client, srv, _ = ingest_client
    run_ingest(client)
    srv.hits.clear()
    run_ingest(client, force=False)
    assert srv.hits == []


def test_edited_feed_item_writes_revision(ingest_client):
    client, srv, db = ingest_client
    run_ingest(client)
    target = next(a for a in FX.articles if a.feed == NEWS)
    srv.set(NEWS, rss(NEWS, edits={target.id: {"title": "A rewritten headline", "text": "A new summary."}}))
    run = run_ingest(client)
    assert run["stats"]["revised"] == 1
    revs = db.conn.execute("SELECT field, old, new FROM article_revisions ORDER BY field").fetchall()
    assert [(r["field"], r["old"], r["new"]) for r in revs] == [
        ("text", target.text, "A new summary."), ("title", target.title, "A rewritten headline")]
    row = db.conn.execute("SELECT title, text FROM articles WHERE url=?", (target.url,)).fetchone()
    assert (row["title"], row["text"]) == ("A rewritten headline", "A new summary.")


def test_http_error_marks_feed_err_with_backoff(ingest_client):
    client, srv, db = ingest_client
    srv.fail = 503
    run = run_ingest(client)
    assert run["status"] == "warn" and run["stats"]["errors"] == len(FEED_IDS), (run["status"], run["stats"])
    f = db.conn.execute("SELECT health, health_note, fail_count, next_try_at FROM feeds WHERE id=?", (NEWS,)).fetchone()
    assert (f["health"], f["health_note"], f["fail_count"]) == ("err", "HTTP 503", 1) and f["next_try_at"]


def test_metadata_feed_url_is_refused(ingest_client):
    client, _, _ = ingest_client
    for url in ("http://169.254.169.254/latest/meta-data/", "http://[::ffff:169.254.169.254]/",
                "http://localhost:8000/x", "http://127.0.0.1/", "http://metadata.google.internal/",
                "http://feeds.rebind.test/rss", "http://nas.internal-lan.test/rss", "file:///etc/passwd"):
        r = client.post("/api/feeds", json={"url": url, "name": "x", "folder": "news"})
        assert r.status_code == 422, (url, r.text)
    r = client.post("/api/feeds", json={"url": "https://feeds.example.test/new.xml", "name": "New", "folder": "news"})
    assert r.status_code == 200 and r.json()["domain"] == "feeds.example.test"


def test_redirect_to_metadata_is_refused(ingest_client):
    client, srv, db = ingest_client
    srv.redirect = "http://169.254.169.254/latest/"
    run = run_ingest(client)
    assert not srv.metadata.called
    note = db.conn.execute("SELECT health_note FROM feeds WHERE id=?", (NEWS,)).fetchone()[0]
    assert note.startswith("refused") and run["stats"]["errors"] == len(FEED_IDS)


def test_feed_crud_and_opml(ingest_client):
    client, _, db = ingest_client
    r = client.patch(f"/api/feeds/{NEWS}", json={"paused": True, "country": "us", "cfg": {"ft": "selector", "sel": "article .body"}})
    assert r.status_code == 200 and r.json()["paused"] and r.json()["country"] == "US"
    assert client.patch(f"/api/feeds/{NEWS}", json={"cfg": {"ft": "nope"}}).status_code == 422
    assert client.patch(f"/api/feeds/{NEWS}", json={"cfg": {"ft": "selector", "sel": "div > p"}}).status_code == 422
    opml_doc = f"""<?xml version="1.0"?><opml version="2.0"><body>
      <outline text="Science"><outline text="Nature" xmlUrl="https://www.nature.com/nature.rss" htmlUrl="https://www.nature.com"/>
      <outline text="NPR again" xmlUrl="{feed_url(NEWS)}"/></outline>
      <outline text="Loose" xmlUrl="javascript:alert(1)"/></body></opml>"""
    r = client.post("/api/opml", content=opml_doc, headers={"Content-Type": "text/xml"})
    assert r.json() == {"added": 1, "skipped": 1, "invalid": 1, "new_folders": ["Science"], "feeds": r.json()["feeds"]}
    assert client.post("/api/opml", content="<html/>", headers={"Content-Type": "text/xml"}).status_code == 422
    assert client.delete(f"/api/feeds/{r.json()['feeds'][0]}").status_code == 200


def test_run_conflict_409(ingest_client):
    client, _, _ = ingest_client
    runner = client.app.state.runner
    # hold the lock as an active run would
    client.portal.call(runner._lock.acquire)
    runner.active = 99
    try:
        assert client.post("/api/runs", json={"stages": ["ingest"]}).status_code == 409
    finally:
        runner._lock.release()
        runner.active = None


LONG = " ".join(f"Sentence {i} reports what the officials announced on Monday about the plan." for i in range(40))
PAGE = f"<html><body><nav>menu</nav><article><h1>Story</h1><p>{LONG}</p><p>{LONG}</p></article></body></html>"
WALL = "<html><body><article><p>Only the opening line.</p></article><div class='paywall'>Subscribe to continue</div></body></html>"


def test_fulltext_stage(cfg, empty_db):
    seed_feeds(empty_db)
    with empty_db.tx() as c:
        c.execute("""UPDATE feeds SET cfg=json_set(cfg, '$.ft', 'reader')""")
        c.execute("""UPDATE feeds SET cfg=json_set(cfg, '$.ua', 'browser') WHERE id=?""", (TECH,))
    srv = FeedServer()
    walled_host = urlsplit(next(a.url for a in FX.articles if a.feed == WALLED)).netloc
    with respx.mock(assert_all_called=False) as mock:
        mock.get(url__regex=r"https://feeds\.example\.test/.*").mock(side_effect=srv.handler)
        mock.get(url__regex=rf"https://{re.escape(walled_host)}/.*").mock(return_value=httpx.Response(200, text=WALL))
        # every real article page reads differently (identical openings count as page furniture)
        mock.get(url__regex=r"https://.*").mock(side_effect=lambda req: httpx.Response(
            200, text=PAGE.replace("<p>", f"<p>Report filed at {req.url}. ", 1)))
        cfg.ingest.fulltext_rate_per_host_s = 0
        app = create_app(cfg, empty_db, resolver=fake_resolver)
        with TestClient(app) as client:
            r = client.post("/api/runs", json={"stages": ["ingest", "quality"], "force": True, "wait": True}).json()
            assert r["status"] == "ok", r["log"]
            q = dict(empty_db.conn.execute(
                "SELECT f.id, GROUP_CONCAT(DISTINCT a.text_quality) FROM articles a JOIN feeds f ON f.id=a.feed_id GROUP BY f.id"))
            assert q[NEWS] == "F" and q[TECH] == "F" and "F" not in q[WALLED], [ln["html"] for ln in r["log"]]
            st = client.get("/api/state").json()
            assert WALLED in st["paywallHint"]
            # a second run does not refetch pages already tried
            r2 = client.post("/api/runs", json={"stages": ["quality"], "wait": True}).json()
            assert r2["stats"]["fulltext_tried"] == 0


def test_fulltext_queue_is_not_blocked_by_articles_that_need_no_page(cfg, empty_db):
    """Feeds that carry their own text are never marked as tried, so hundreds of their newer articles must not
    push a page that still needs fetching out of the queue."""
    seed_feeds(empty_db, (NEWS, TECH))
    now = utc_now()

    def add(c, feed, n, at):
        for i in range(n):
            repo.insert_article(c, Article(id=0, feed=feed, title=f"{feed} {i}", text="Short.", guid=f"{feed}-{i}",
                                           url=f"https://{feed}.example.test/{i}", quality="T", at=at, first_seen_at=at))

    with empty_db.tx() as c:
        c.execute("""UPDATE feeds SET cfg=json_set(cfg, '$.ft', 'reader') WHERE id=?""", (NEWS,))
        add(c, NEWS, 1, now - timedelta(hours=2))   # waiting for its page
        add(c, TECH, 600, now)                      # newer, carried by the feed itself
    with respx.mock(assert_all_called=False) as mock:
        mock.get(url__regex=r"https://.*").mock(return_value=httpx.Response(200, text=PAGE))
        cfg.ingest.fulltext_rate_per_host_s = 0
        with TestClient(create_app(cfg, empty_db, resolver=fake_resolver)) as client:
            r = client.post("/api/runs", json={"stages": ["quality"], "wait": True}).json()
    assert r["stats"]["fulltext_tried"] == 1, [ln["html"] for ln in r["log"]]
