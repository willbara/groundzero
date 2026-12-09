"""A source's address can be edited: it is checked like a new one, and what was learned from the old one goes."""
from __future__ import annotations

import pytest
from conftest import serve_app
from fastapi.testclient import TestClient
from ui_nav import open_view

from gz import repo
from gz.ingest import opml


async def resolver(host: str, port: int) -> list[str]:
    """Every .test name is a public address, except the one that points back at this machine."""
    return ["127.0.0.1" if host == "inside.test" else "93.184.216.34"]


@pytest.fixture
def app(cfg, empty_db):
    from gz.server import create_app
    return create_app(cfg, empty_db, resolver=resolver)


def add(client, url, name):
    folders = client.get("/api/state").json()["folders"]  # the first source makes the first one
    r = client.post("/api/feeds", json={"url": url, "name": name, "folder": folders[0]["id"] if folders else None})
    assert r.status_code == 200, r.text
    return r.json()


def test_a_new_address_is_checked_and_starts_over(app, empty_db):
    with TestClient(app) as client:
        a = add(client, "https://one.test/rss", "A")
        add(client, "https://two.test/rss", "B")
        edit = lambda url: client.patch(f"/api/feeds/{a['id']}", json={"url": url})  # noqa: E731
        with empty_db.tx() as c:
            repo.update_feed_fetch_state(c, a["id"], etag="old", last_modified="then", fail_count=3,
                                         last_fetch_at="2026-11-01T00:00:00Z", next_try_at="2030-01-01T00:00:00Z",
                                         health="err", health_note="cannot resolve")
            c.execute("INSERT INTO feed_fetch_log(feed_id,at,status,ms) VALUES(?,'2026-11-01T00:00:00Z',500,1)",
                      (a["id"],))
            c.execute("UPDATE feeds SET domain='site.test' WHERE id=?", (a["id"],))  # as an OPML file can name it

        for url, status in (("ftp://one.test/rss", 422), ("https://inside.test/rss", 422), ("", 422),
                            ("https://two.test/rss", 409)):
            assert edit(url).status_code == status, url
        assert repo.feed_row(empty_db.conn, a["id"])["etag"] == "old"  # a refused edit changes nothing

        # the same address again is no change
        assert edit("https://one.test/rss").json()["health"] == "err"

        out = edit("https://one.test/feed.xml").json()
        assert (out["url"], out["domain"], out["health"], out["note"]) == ("https://one.test/feed.xml", "site.test", "ok", "")
        assert out["fetch"] == {"n": 0} and out["next_try_at"] is None
        row = repo.feed_row(empty_db.conn, a["id"])
        assert [row[k] for k in ("etag", "last_modified", "last_fetch_at", "fail_count")] == [None, None, None, 0]

        assert edit("https://www.moved.test/rss").json()["domain"] == "moved.test"  # another host, another site


def test_the_old_address_added_again_is_a_second_source(app, empty_db):
    with TestClient(app) as client:
        first = add(client, "https://one.test/rss", "A")
        client.patch(f"/api/feeds/{first['id']}", json={"url": "https://moved.test/rss"})
        second = add(client, "https://one.test/rss", "B")
        assert second["id"] != first["id"]
        client.patch(f"/api/feeds/{second['id']}", json={"url": "https://moved-too.test/rss"})
    # and by OPML import
    with empty_db.tx() as c:
        st = opml.import_outlines(c, [opml.Outline(title="C", xml_url="https://one.test/rss", html_url="", folder="News")])
    assert len(st.added) == 1
    assert sorted((f.name, f.url) for f in repo.list_feeds(empty_db.conn)) == [
        ("A", "https://moved.test/rss"), ("B", "https://moved-too.test/rss"), ("C", "https://one.test/rss")]


@pytest.mark.ui
def test_the_address_is_edited_in_feed_settings(app, empty_db):
    sync_api = pytest.importorskip("playwright.sync_api")
    from shots import new_page

    with TestClient(app) as client:
        fid = add(client, "https://one.test/rss", "A")["id"]
    server = serve_app(app)
    url = next(server)
    try:
        with sync_api.sync_playwright() as p:
            browser = p.chromium.launch()
            _, page = new_page(browser, (url,))
            errors: list[str] = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(url)
            open_view(page, "sources")
            page.click(f'#view [data-act="feedcfg"][data-f="{fid}"]')
            field, go = page.locator("#furlIn"), page.locator("#furlForm .btn")
            toasted = lambda text: page.wait_for_function(  # noqa: E731
                "t => document.querySelector('#toast').textContent.includes(t)", arg=text)
            assert field.input_value() == "https://one.test/rss" and go.is_hidden()

            # Save shows once it differs; a redraw of the dialog keeps what was typed
            field.fill("https://inside.test/rss")
            assert go.is_visible()
            page.click('#modal [data-act="fcfg"][data-k="ua"][data-val="browser"]')
            assert field.input_value() == "https://inside.test/rss" and go.is_visible()

            go.click()  # refused: says why and keeps the text
            toasted("refused")
            assert field.input_value() == "https://inside.test/rss" and go.is_enabled()
            assert repo.get_feed(empty_db.conn, fid).url == "https://one.test/rss"

            field.fill("https://moved.test/rss")
            field.press("Enter")
            toasted("A has a new address")
            assert repo.get_feed(empty_db.conn, fid).url == "https://moved.test/rss"
            assert field.input_value() == "https://moved.test/rss" and go.is_hidden()
            assert "moved.test" in page.inner_text("#view .src-row")  # the page behind follows

            # closing drops an unsaved edit
            field.fill("https://other.test/rss")
            page.click('.modal [data-act="close"] >> nth=0')
            page.click(f'#view [data-act="feedcfg"][data-f="{fid}"]')
            assert field.input_value() == "https://moved.test/rss"
            browser.close()
    finally:
        next(server, None)
    assert not errors, errors
