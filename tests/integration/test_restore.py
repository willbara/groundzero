"""Export and restore (JSON), sources as OPML, and the database copy. A restore only adds, changes settings only when
asked, previews exactly what it will do, and takes nothing from a file on trust."""
from __future__ import annotations

import json
import sqlite3
from datetime import timedelta

import pytest
from conftest import make_cfg, offline_resolver, serve_app
from fastapi.testclient import TestClient
from ui_nav import open_view, settings_at

from gz import backup, repo, settings
from gz.db import Database
from gz.ingest import opml
from gz.models import Article, Feed, FeedCfg, Folder
from gz.server import create_app
from gz.time import to_iso, utc_now

JSON = {"content-type": "application/json"}


def fill(db: Database) -> None:
    """News holds two sources (one paused, with its own fetch profile), Tech one, Empty none. One article is saved."""
    with db.tx() as c:
        for i, (key, name, tone) in enumerate((("news", "News", "sky"), ("tech", "Tech", "pink"),
                                               ("empty", "Empty", "slate"))):
            repo.upsert_folder(c, Folder(id=key, name=name, tone=tone, sort=i))
        repo.upsert_feed(c, Feed(id="alpha", folder="news", name="Alpha", domain="alpha.test",
                                 url="https://alpha.test/feed.xml", type="Newspaper", country="US", sort=0))
        repo.upsert_feed(c, Feed(id="beta", folder="news", name='Beta & "Co"', domain="beta.test",
                                 url="https://beta.test/rss?a=1&b=2", paused=True, video=True, sort=1,
                                 cfg=FeedCfg(ua="reader", ft="selector", sel="article .body", paywall="yes",
                                             interval="Every 3 hours", tags=["local"])))
        repo.upsert_feed(c, Feed(id="gamma", folder="tech", name="Gamma", domain="gamma.test",
                                 url="https://gamma.test/feed", sort=2))
        at = utc_now() - timedelta(days=40)
        aid = repo.insert_article(c, Article(id=0, feed="beta", title="Kept story", text="The whole article.\n\nTwo.",
                                             url="https://beta.test/1", guid="g1", img="https://beta.test/1.jpg",
                                             quality="F", at=at, first_seen_at=at), summary="A line.")
        repo.bookmark_set(c, aid, True)
        settings.save(c, {"folderTones": {"tech": "rose"}, "folderRules": {"news": {"cutoff": "3", "sort": "most"}},
                          "folderOrder": ["tech", "news"], "mySources": ["beta"], "mute": ["GTA"], "cap": 7, "deleteAfter": 30, "theme": "light"})


@pytest.fixture
def full(empty_db):
    fill(empty_db)
    return empty_db


@pytest.fixture
def other(tmp_path):
    """A second, new install."""
    (tmp_path / "other").mkdir()
    db = Database(tmp_path / "other" / "gz.db")
    yield db
    db.close()


def dump(db: Database) -> dict:
    tables = ("folders", "feeds", "articles", "bookmarks", "settings")
    return {t: sorted(tuple(r) for r in db.conn.execute(f"SELECT * FROM {t}")) for t in tables}


def exported(db: Database) -> dict:
    return backup.export_config(db.conn)


def run(db: Database, data: dict, **kw) -> dict:
    return backup.restore(db, backup.read(json.dumps(data).encode()), **kw)


def test_exports_round_trip_different_feeds_with_the_same_publisher_and_name(full, other, tmp_path):
    with full.tx() as c:
        alpha = repo.get_feed(c, "alpha")
        sports = alpha.model_copy(update={"id": "sports", "url": "https://alpha.test/sports.xml", "folder": "tech"})
        repo.upsert_feed(c, sports)
        aid = repo.insert_article(c, Article(id=0, feed=sports.id, title="Match result", url="https://alpha.test/sports/1",
                                             at=utc_now()))
        repo.bookmark_set(c, aid, True)
    assert len(run(other, exported(full), apply=True)["feeds"]["add"]) == 4
    restored = repo.article_row_by_url(other.conn, "https://alpha.test/sports/1")
    assert repo.get_feed(other.conn, restored["feed_id"]).url == sports.url
    opml_db = Database(tmp_path / "opml.db")
    with opml_db.tx() as c:
        xml = opml.export(repo.list_folders(full.conn), repo.list_feeds(full.conn))
        assert len(opml.import_outlines(c, opml.parse(xml)).added) == 4
    opml_db.close()


def test_a_new_install_gets_everything_back(full, other):
    report = run(other, exported(full), apply=True, replace_settings=True)
    assert report["folders"] == {"add": ["News", "Tech", "Empty"], "have": 0, "invalid": 0}
    assert [f["name"] for f in report["feeds"]["add"]] == ["Alpha", 'Beta & "Co"', "Gamma"]
    assert report["saved"] == {"add": 1, "have": 0, "invalid": 0} and report["settings"]["replaced"]
    folders = {f.name: f for f in repo.list_folders(other.conn)}
    assert [folders[n].tone for n in ("News", "Tech", "Empty")] == ["sky", "rose", "slate"]
    old, new = repo.list_feeds(full.conn), repo.list_feeds(other.conn)
    same = {"id", "name", "domain", "url", "type", "country", "video", "paused", "cfg"}
    assert [f.model_dump(include=same) for f in new] == [f.model_dump(include=same) for f in old]
    assert [f.folder for f in new] == [folders["News"].id] * 2 + [folders["Tech"].id]
    row = other.conn.execute("SELECT a.*, b.saved_at FROM articles a JOIN bookmarks b ON b.article_id=a.id").fetchone()
    mine = full.conn.execute("SELECT a.*, b.saved_at FROM articles a JOIN bookmarks b ON b.article_id=a.id").fetchone()
    for col in ("feed_id", "guid", "url", "title", "summary", "text", "text_quality", "img", "published_at",
                "content_hash", "saved_at"):
        if col != "content_hash":
            assert row[col] == mine[col], col
    assert row["fulltext_at"], "a restored full text isn't fetched again and overwritten"
    got = settings.load(other.conn)
    assert (got["cap"], got["deleteAfter"], got["theme"], got["mute"], got["mySources"]) == (7, 30, "light", ["GTA"], ["beta"])
    assert got["folderRules"] == {folders["News"].id: {"cutoff": "3", "sort": "most"}}
    assert got["folderOrder"] == [folders["Tech"].id, folders["News"].id]  # under the ids they have here


def test_a_preview_changes_nothing_and_says_what_a_restore_does(full, other):
    data, before = exported(full), dump(other)
    preview = run(other, data)
    assert dump(other) == before
    done = run(other, data, apply=True)
    for key in ("folders", "feeds", "saved"):
        assert preview[key] == done[key], key
    assert preview["settings"]["changes"] == done["settings"]["changes"] and not preview["settings"]["replaced"]


def test_settings_stay_unless_asked_but_what_is_new_brings_its_own(full, other):
    with other.tx() as c:
        settings.save(c, {"cap": 3, "mute": ["Mine"]})
    report = run(other, exported(full), apply=True)
    got = settings.load(other.conn)
    assert (got["cap"], got["mute"], got["deleteAfter"], got["theme"]) == (3, ["Mine"], 0, "dark")
    news = next(f.id for f in repo.list_folders(other.conn) if f.name == "News")
    assert got["folderRules"] == {news: {"cutoff": "3", "sort": "most"}} and got["mySources"] == ["beta"]  # they came with them
    changed = {x["key"]: (x["from"], x["to"]) for x in report["settings"]["changes"]}
    assert changed["cap"] == (3, 7) and changed["deleteAfter"] == (0, 30) and changed["mute"] == (["Mine"], ["GTA"])
    assert "folderRules" not in changed and "mySources" not in changed
    again = run(other, exported(full), apply=True, replace_settings=True)
    assert again["settings"]["replaced"] and settings.load(other.conn)["cap"] == 7


def test_what_is_here_stays_as_it_is_and_a_second_restore_adds_nothing(full):
    data = exported(full)
    with full.tx() as c:
        folder = repo.list_folders(c)[0].model_copy(update={"name": "World"})  # renamed since the export
        repo.upsert_folder(c, folder)
        feed = repo.get_feed(c, "alpha").model_copy(update={"name": "Alpha, renamed", "folder": "tech"})
        repo.upsert_feed(c, feed)
        repo.upsert_feed(c, Feed(id="later", folder="tech", name="Added later", url="https://later.test/f"))
    before = dump(full)
    report = run(full, data, apply=True, replace_settings=True)
    assert report["folders"] == {"add": [], "have": 3, "invalid": 0}
    assert report["feeds"] == {"add": [], "have": 3, "invalid": 0}
    assert report["saved"] == {"add": 0, "have": 1, "invalid": 0} and report["settings"]["changes"] == []
    assert dump(full) == before


def test_settings_for_folders_and_sources_the_file_never_knew_are_kept(full):
    data = exported(full)
    with full.tx() as c:
        repo.upsert_folder(c, Folder(id="mine", name="Mine", tone="teal", sort=9))
        repo.upsert_feed(c, Feed(id="local", folder="mine", name="Local", url="https://local.test/f"))
        settings.save(c, {"folderRules": {"mine": {"cutoff": "2"}, "news": {"cutoff": "6"}},
                          "folderTones": {"mine": "amber"}, "mySources": ["local"]})
    run(full, data, apply=True, replace_settings=True)
    got = settings.load(full.conn)
    assert got["folderRules"] == {"mine": {"cutoff": "2"}, "news": {"cutoff": "3", "sort": "most"}}
    assert got["folderTones"]["mine"] == "amber" and got["folderTones"]["tech"] == "rose"
    assert got["mySources"] == ["local", "beta"]


def test_an_older_export_still_restores(full, other):
    """Version 2 named no source ids and kept only a saved article's title and address."""
    data = exported(full)
    for f in data["feeds"]:
        for k in ("id", "paused", "video"):
            del f[k]
    derived = opml.slug("u", "https://beta.test/rss?a=1&b=2")
    data["bookmarks"] = [{"link": "https://beta.test/1", "h": "Kept story", "f": derived, "at": to_iso(utc_now()),
                          "savedAt": to_iso(utc_now())},
                         {"link": "https://beta.test/2", "h": "Source unknown", "f": "bbc", "at": to_iso(utc_now())}]
    data["settings"] |= {"ntfy": "gz", "perFolder": True}
    data["version"] = 2
    report = run(other, data, apply=True, replace_settings=True)
    assert len(report["feeds"]["add"]) == 3 and report["saved"] == {"add": 1, "have": 0, "invalid": 1}
    art = other.conn.execute("SELECT * FROM articles").fetchone()
    assert art["feed_id"] == derived and art["text_quality"] == "T" and not art["fulltext_at"]
    changed = {x["key"] for x in report["settings"]["changes"]}
    assert not changed & {"ntfy", "perFolder"} and not report["settings"]["ignored"]


HOSTILE_ID = '"><img src=x onerror=alert(1)>'


def test_nothing_in_a_file_is_taken_on_trust(other):
    now = to_iso(utc_now())
    data = {
        "app": "groundzero", "version": 3,
        "folders": [{"id": HOSTILE_ID, "name": "<b>Bold</b>", "tone": 'x" onmouseover="y'}, 7, {"name": ""},
                    {"id": ["list"], "name": "Plain", "tone": ["sky"]}],
        "feeds": [
            {"id": HOSTILE_ID, "name": "Hostile", "url": "https://h.test/f", "folder": HOSTILE_ID,
             "domain": "../../etc/passwd", "ua": "nonsense", "interval": "Every second", "tags": "no", "extra": "kept?",
             "ft": "selector", "sel": ">>>", "paused": "yes"},
            {"name": "Script", "url": "javascript:alert(1)", "folder": HOSTILE_ID},
            {"name": "File", "url": "file:///etc/passwd", "folder": HOSTILE_ID},
            {"name": "No folder", "url": "https://n.test/f", "folder": "nowhere"},
            {"name": "Control", "url": "https://c.test/\u0000", "folder": HOSTILE_ID},
            {"name": ["x"], "url": {"a": 1}}, None, "text"],
        "bookmarks": [{"link": "javascript:alert(1)", "h": "x", "f": HOSTILE_ID, "at": now},
                      {"link": "https://h.test/a", "h": "No date", "f": HOSTILE_ID, "at": "yesterday"},
                      {"link": "https://h.test/b", "h": "Future", "f": HOSTILE_ID, "at": "9999-12-31T23:59:59Z",
                       "q": ["F"], "text": 5, "img": "javascript:1"}, 4],
        "settings": {"theme": ["dark"], "cap": 10**9, "cutoff": "x", "schedule": {"a": 1}, "evil": 1,
                     "folderTones": [1], "folderRules": {HOSTILE_ID: {"cutoff": "99", "schedule": ["x"]}},
                     "mySources": "all", "mute": ["", "  ", 4, "ok"]},
    }
    report = run(other, data, apply=True, replace_settings=True)
    assert report["folders"]["add"] == ["Bold", "Plain"] and report["folders"]["invalid"] == 2
    assert [f["name"] for f in report["feeds"]["add"]] == ["Hostile"] and report["feeds"]["invalid"] == 7
    feed = repo.list_feeds(other.conn)[0]
    assert feed.id.isalnum() and feed.domain == "h.test" and not feed.paused
    assert feed.cfg == FeedCfg() and "extra" not in feed.cfg.model_dump()
    assert report["saved"] == {"add": 1, "have": 0, "invalid": 3}
    art = other.conn.execute("SELECT * FROM articles").fetchone()
    assert art["published_at"] <= to_iso(utc_now()) and art["text_quality"] == "T" and art["img"] is None
    assert set(report["settings"]["ignored"]) == {"theme", "cap", "cutoff", "schedule", "evil"}
    got = settings.load(other.conn)
    assert got["mute"] == ["ok"] and got["folderRules"] == {} and got["folderTones"] == {}
    assert all(f.tone in opml.TONES and HOSTILE_ID not in f.id for f in repo.list_folders(other.conn))


@pytest.mark.parametrize("raw", [
    b"", b"not json", b"[]", b'{"app": "other", "version": 3}', b'{"app": "groundzero", "version": 99}',
    b'{"app": "groundzero", "version": 3, "feeds": {}}', b'{"app": "groundzero", "version": 3, "settings": []}',
    b'{"app": "groundzero", "version": 3, "settings": {"glow": NaN}}',
    b'{"app": "groundzero", "version": 3, "settings": {"v": 1e999}}',
    b'{"app": "groundzero", "version": 3, "settings": {"mute": ["\\ud800"]}}', b"[" * 100_000,
    json.dumps({"app": "groundzero", "version": 3, "folders": [{}] * 501}).encode()])
def test_a_file_that_cannot_be_read_is_refused(cfg, empty_db, raw):
    with TestClient(create_app(cfg, empty_db, resolver=offline_resolver)) as client:
        for query in ("", "?apply=true&settings=true"):
            r = client.post("/api/restore" + query, content=raw, headers=JSON)
            assert r.status_code == 422, (raw[:60], r.text)
        assert client.get("/api/state").status_code == 200


def test_the_endpoints(cfg, full, monkeypatch):
    with TestClient(create_app(cfg, full, resolver=offline_resolver)) as client:
        body = client.get("/api/export")
        assert "attachment" in body.headers["content-disposition"] and body.json()["version"] == backup.VERSION
        # a page on another site can send plain text without asking first; that is refused
        for kind in ("text/plain", "text/xml", "multipart/form-data; boundary=x", ""):
            r = client.post("/api/restore?apply=true", content=body.content, headers={"content-type": kind})
            assert r.status_code == 415, kind
        r = client.post("/api/restore", content=body.content, headers=JSON)
        assert r.status_code == 200 and r.json()["applied"] is False and r.json()["feeds"]["have"] == 3
        monkeypatch.setattr(backup, "MAX_BYTES", 100)
        assert client.post("/api/restore", content=body.content, headers=JSON).status_code == 413


def test_sources_go_out_as_opml_and_come_back(cfg, full, tmp_path):
    with TestClient(create_app(cfg, full, resolver=offline_resolver)) as client:
        r = client.get("/api/export/opml")
    assert r.headers["content-disposition"].endswith('.opml"') and r.text.startswith("<?xml")
    assert 'text="Empty"' in r.text  # a folder with nothing in it is still listed
    (tmp_path / "again").mkdir()
    there = make_cfg(tmp_path / "again")
    db = Database(there.db_path)
    with TestClient(create_app(there, db, resolver=offline_resolver)) as client:
        got = client.post("/api/opml", content=r.content, headers={"content-type": "text/xml"}).json()
    assert got["added"] == 3 and got["invalid"] == got["skipped"] == 0 and got["new_folders"] == ["News", "Tech"]
    both = [sorted((f.name, f.url, f.domain) for f in repo.list_feeds(d.conn)) for d in (full, db)]
    assert both[0] == both[1]


def test_the_database_copy_is_whole_and_leaves_nothing_behind(cfg, full, tmp_path):
    with TestClient(create_app(cfg, full, resolver=offline_resolver)) as client:
        r = client.get("/api/backup")
    assert r.status_code == 200 and r.headers["content-disposition"].endswith('.db"')
    assert r.content.startswith(b"SQLite format 3\x00")
    out = tmp_path / "downloaded.db"
    out.write_bytes(r.content)
    c = sqlite3.connect(out)
    assert c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert c.execute("SELECT COUNT(*) FROM feeds").fetchone()[0] == 3
    assert c.execute("PRAGMA journal_mode").fetchone()[0] == "delete"  # one file is all of it
    c.close()
    put_back = Database(out)  # and the app can run on it as it is
    assert [f.id for f in repo.list_feeds(put_back.conn)] == ["alpha", "beta", "gamma"]
    put_back.close()
    assert not list(full.path.parent.glob(".download-*"))


def settled(page):
    """Settings draws itself again once the servers have answered, and a file chosen or a click made before that is
    lost with the old elements. Wait for the answer."""
    page.wait_for_function("document.querySelector('#srvBoard')?.textContent.includes('Running')")


@pytest.mark.ui
def test_export_and_restore_on_the_page(cfg, full, tmp_path):
    sync_api = pytest.importorskip("playwright.sync_api")
    from shots import new_page

    data = exported(full)
    (tmp_path / "there").mkdir()
    there = make_cfg(tmp_path / "there")
    db = Database(there.db_path)
    with db.tx() as c:
        repo.upsert_folder(c, Folder(id="news", name="News", tone="sky"))
        repo.upsert_feed(c, Feed(id="alpha", folder="news", name="Alpha", domain="alpha.test",
                                 url="https://alpha.test/feed.xml"))
    file = tmp_path / "export.json"
    file.write_text(json.dumps(data))
    server = serve_app(create_app(there, db, resolver=offline_resolver))
    url = next(server)
    try:
        with sync_api.sync_playwright() as p:
            browser = p.chromium.launch()
            _, page = new_page(browser, (url,))
            errors: list[str] = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(url)
            open_view(page, "settings")
            settings_at(page, "data")
            settled(page)
            for act, ending in (("export", ".json"), ("exportopml", ".opml"), ("dbcopy", ".db")):
                with page.expect_download() as got:
                    page.click(f'[data-act="{act}"]')
                assert got.value.suggested_filename.endswith(ending) and not got.value.failure(), act

            # the preview counts what would happen, and nothing has happened yet
            page.set_input_files("#restoreIn", str(file))
            page.wait_for_selector("#modal[open] .rs")
            rows = page.locator(".rs-row").all_inner_texts()
            assert "2 to add" in rows[0] and "1 already here" in rows[0]
            assert "2 to add" in rows[1] and "1 to add" in rows[2]
            assert len(repo.list_feeds(db.conn)) == 1
            page.locator(".rs-more summary").nth(1).click()
            assert "https://gamma.test/feed" in page.inner_text(".rs")

            # settings are a separate choice; turning on deletion is spelled out
            assert page.locator("#rsChanges").is_hidden()
            page.check("#rsSettings")
            shown = page.inner_text("#rsChanges")
            assert "Delete old articles" in shown and "Never → 30 days" in shown and "Stories per run" in shown and "10/run → 7/run" in shown
            # the warning stays in view however far the dialog is scrolled, on a phone too
            page.set_viewport_size({"width": 390, "height": 700})
            for top in (0, 10_000):
                page.eval_on_selector("#modal .m-body", f"e => e.scrollTop = {top}")
                inside = page.evaluate("""() => { const m = document.querySelector('#modal').getBoundingClientRect();
                    return ['#rsWarn', '#modal [data-act=restoreapply]'].every(q => {
                        const r = document.querySelector(q).getBoundingClientRect();
                        return r.height > 0 && r.top >= m.top && r.bottom <= m.bottom }) }""")
                assert inside, top
            assert "for good" in page.inner_text("#rsWarn")
            page.set_viewport_size({"width": 1440, "height": 900})
            page.uncheck("#rsSettings")
            assert page.locator("#rsWarn").is_hidden()
            page.click('#modal [data-act="close"] >> nth=0')
            assert len(repo.list_feeds(db.conn)) == 1

            page.set_input_files("#restoreIn", str(file))
            page.wait_for_selector("#modal[open] .rs")
            page.click('[data-act="restoreapply"]')
            page.wait_for_function("document.querySelector('#toast').textContent.includes('Restored 2 sources')")
            page.wait_for_selector('.sp-toc [data-val="data"][aria-current="true"]')  # back where it was
            assert [f.id for f in repo.list_feeds(db.conn)] == ["alpha", "beta", "gamma"]
            assert settings.load(db.conn)["deleteAfter"] == 0 and settings.load(db.conn)["theme"] == "dark"
            open_view(page, "saved")
            assert "Kept story" in page.inner_text("#view")

            # with nothing left to add, Restore waits for the settings to be chosen
            open_view(page, "settings")
            page.set_input_files("#restoreIn", str(file))
            page.wait_for_selector("#modal[open] .rs")
            go = page.locator('[data-act="restoreapply"]')
            assert go.is_disabled()
            page.check("#rsSettings")
            go.click()
            page.wait_for_function("document.querySelector('#toast').textContent.includes('settings replaced')")
            page.wait_for_function("document.documentElement.dataset.theme === 'light'")
            settled(page)

            bad = tmp_path / "bad.json"
            bad.write_text("{}")
            page.set_input_files("#restoreIn", str(bad))
            page.wait_for_function("document.querySelector('#toast').textContent.includes('isn\\u2019t') || "
                                   "document.querySelector('#toast').textContent.includes(\"isn't a Groundzero export\")")
            assert page.locator("#modal[open]").count() == 0
            browser.close()
    finally:
        next(server, None)
    got = settings.load(db.conn)
    assert (got["cap"], got["deleteAfter"], got["theme"]) == (7, 30, "light")
    assert not errors, errors
