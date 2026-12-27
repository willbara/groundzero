"""Folders can be made and renamed, and an empty one deleted. A story only ever holds one folder's articles."""
from __future__ import annotations

from datetime import timedelta

import pytest
from conftest import offline_resolver, serve_app
from fastapi.testclient import TestClient
from ui_nav import open_view, settings_at

from gz import repo, settings
from gz.ingest import opml
from gz.models import Article, Feed, Folder
from gz.server import create_app
from gz.time import utc_now


@pytest.fixture
def world(cfg, empty_db):
    """News holds sources a and b, Tech holds c."""
    with empty_db.tx() as c:
        repo.upsert_folder(c, Folder(id="news", name="News", tone="sky"))
        repo.upsert_folder(c, Folder(id="tech", name="Tech", tone="pink", sort=1))
        for f, folder in (("a", "news"), ("b", "news"), ("c", "tech")):
            repo.upsert_feed(c, Feed(id=f, folder=folder, name=f.upper(), url=f"https://x.test/{f}.xml"))
    return create_app(cfg, empty_db, resolver=offline_resolver), empty_db


def put(c, feed: str, name: str, hours: float, now, story: str) -> None:
    """An article in `story`, which is filed under its first article's folder, as grouping does."""
    at = now - timedelta(hours=hours)
    aid = repo.insert_article(c, Article(id=0, feed=feed, title=name, text=f"{name} " * 20, quality="F", guid=name,
                                         url=f"https://x.test/{name}", at=at, first_seen_at=at))
    if not c.execute("SELECT 1 FROM stories WHERE id=?", (story,)).fetchone():
        repo.create_story(c, story, repo.get_feed(c, feed).folder, at)
    repo.add_to_story(c, story, aid, at)


def names(db) -> list[str]:
    return [f.name for f in repo.list_folders(db.conn)]


def story_folders(db) -> dict[str, str]:
    return dict(db.conn.execute("SELECT id, folder_id FROM stories").fetchall())


def test_creating_and_renaming(world):
    app, db = world
    with TestClient(app) as client:
        r = client.post("/api/folders", json={"name": "  <b>Games</b>  "})
        assert r.status_code == 200, r.text
        games = r.json()
        assert games["name"] == "Games" and games["tone"] not in ("sky", "pink")
        assert names(db) == ["News", "Tech", "Games"]
        for bad, code in ((" ", 422), ("<i></i>", 422), ("games", 409), ("NEWS", 409)):
            assert client.post("/api/folders", json={"name": bad}).status_code == code, bad
        r = client.patch(f"/api/folders/{games['id']}", json={"name": "Play"})
        assert r.status_code == 200 and r.json() == {**games, "name": "Play"}  # same id, colour and place
        assert client.patch(f"/api/folders/{games['id']}", json={"name": "PLAY"}).status_code == 200  # its own name
        assert client.patch(f"/api/folders/{games['id']}", json={"name": "tech"}).status_code == 409
        assert client.patch(f"/api/folders/{games['id']}", json={"name": ""}).status_code == 422
        assert client.patch("/api/folders/nope", json={"name": "X"}).status_code == 404
        client.patch("/api/folders/news", json={"name": "World"}).raise_for_status()
        assert names(db) == ["World", "Tech", "PLAY"]
        assert {f.folder for f in repo.list_feeds(db.conn)} == {"news", "tech"}


def test_a_new_folder_never_takes_over_a_renamed_one(world):
    """A folder's id comes from its first name, so that name coming back must not mean that id coming back."""
    app, db = world
    with TestClient(app) as client:
        first = client.post("/api/folders", json={"name": "Games"}).json()
        client.patch(f"/api/folders/{first['id']}", json={"name": "Play"}).raise_for_status()
        second = client.post("/api/folders", json={"name": "Games"}).json()
        assert second["id"] != first["id"] and names(db) == ["News", "Tech", "Play", "Games"]
    # an OPML import makes folders the same way
    with db.tx() as c:
        client_made = {f.id for f in repo.list_folders(c)}
        repo.upsert_folder(c, repo.list_folders(c)[3].model_copy(update={"name": "Fun"}))
        stats = opml.import_outlines(c, [opml.Outline(folder="Games", title="G", xml_url="https://g.test/f.xml", html_url="")])
    assert stats.new_folders == ["Games"] and names(db) == ["News", "Tech", "Play", "Fun", "Games"]
    assert len({f.id for f in repo.list_folders(db.conn)} - client_made) == 1
    assert len({f.tone for f in repo.list_folders(db.conn)}) == 5


def test_only_an_empty_folder_can_be_deleted(world):
    app, db = world
    with db.tx() as c:
        settings.save(c, {"folderTones": {"tech": "rose", "news": "teal"}, "folderRules": {"tech": {"cutoff": "3"}},
                          "folderOrder": ["tech", "news"]})
    with TestClient(app) as client:
        r = client.delete("/api/folders/tech")
        assert r.status_code == 409 and "sources" in r.json()["detail"]
        assert client.delete("/api/folders/nope").status_code == 404
        client.patch("/api/feeds/c", json={"folder": "news"}).raise_for_status()
        client.delete("/api/folders/tech").raise_for_status()
        assert names(db) == ["News"]
        s = settings.load(db.conn)  # its colour and rules went with it, the others' stayed
        assert s["folderTones"] == {"news": "teal"} and s["folderRules"] == {} and s["folderOrder"] == ["news"]


def test_a_moved_source_takes_its_articles_out_of_shared_stories(world):
    app, db = world
    now = utc_now()
    with db.tx() as c:
        put(c, "a", "only-a", 1, now, "s-only-a")
        put(c, "a", "mixed-a", 2, now, "s-mixed")
        put(c, "b", "mixed-b", 1, now, "s-mixed")
        repo.read_set(c, "s-mixed", True)
        c.execute("UPDATE stories SET extracted=1, extract_sig='x' WHERE id='s-mixed'")

    def where() -> dict[str, str]:
        return dict(db.conn.execute("SELECT a.title, s.folder_id || ' ' || s.id FROM story_articles sa JOIN stories s "
                                    "ON s.id=sa.story_id JOIN articles a ON a.id=sa.article_id").fetchall())

    with TestClient(app) as client:
        games = client.post("/api/folders", json={"name": "Games"}).json()["id"]
        client.patch("/api/feeds/b", json={"name": "B again"}).raise_for_status()  # not a move
        assert where()["mixed-a"] == where()["mixed-b"] == "news s-mixed"
        client.patch("/api/feeds/a", json={"folder": games}).raise_for_status()
        after = where()
        assert after["only-a"] == f"{games} s-only-a" and after["mixed-b"] == "news s-mixed"
        folder, new = after["mixed-a"].split()
        assert folder == games and new != "s-mixed"
        moved = client.get(f"/api/stories/{new}/grouping").json()["articles"]
        assert moved[0]["rule"] == {"method": "split"} and not moved[0]["first"]
        assert db.conn.execute("SELECT extracted, extract_sig FROM stories WHERE id='s-mixed'").fetchone()[:] == (0, None)
        assert {r[0] for r in db.conn.execute("SELECT story_id FROM read_state")} == {"s-mixed", new}
        state = {s["id"]: s["folder"] for s in client.get("/api/state").json()["stories"]}
        assert state["s-mixed"] == "news" and state[new] == games
        client.patch("/api/feeds/b", json={"folder": "tech"}).raise_for_status()  # its only source left: it follows
        assert where()["mixed-b"] == "tech s-mixed"


def test_a_story_still_under_a_deleted_folder_moves_to_its_sources(world):
    """A story can be left under a folder from before moves refiled stories."""
    app, db = world
    now = utc_now()
    with db.tx() as c:
        put(c, "a", "stray", 1, now, "s-stray")
        c.execute("UPDATE stories SET folder_id='tech' WHERE id='s-stray'")
        c.execute("UPDATE feeds SET folder_id='news' WHERE id='c'")
        repo.create_story(c, "s-no-articles", "tech", now)
        repo.read_set(c, "s-no-articles", True)
    with TestClient(app) as client:
        client.delete("/api/folders/tech").raise_for_status()
    assert story_folders(db) == {"s-stray": "news"}
    assert db.conn.execute("SELECT COUNT(*) FROM read_state").fetchone()[0] == 0


@pytest.mark.ui
def test_folders_on_the_page(world):
    sync_api = pytest.importorskip("playwright.sync_api")
    from shots import new_page

    app, db = world
    now = utc_now()
    with db.tx() as c:
        for f in ("a", "b"):
            put(c, f, f"shared-{f}", 1, now, "s-shared")
        put(c, "c", "tech-1", 1, now, "s-tech")
    server = serve_app(app)
    url = next(server)
    try:
        with sync_api.sync_playwright() as p:
            browser = p.chromium.launch()
            _, page = new_page(browser, (url,))
            errors: list[str] = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(url)
            page.evaluate("window.stayed = true")  # lost if the page ever loads again
            _, other = new_page(browser, (url,))  # a second open tab
            other.on("pageerror", lambda e: errors.append(str(e)))
            other.goto(url)
            open_view(other, "sources")
            open_view(page, "sources")
            def follows(js: str) -> None:
                """The other tab catches up from the server's event (its clock is frozen, so run its timers)."""
                for _ in range(100):
                    other.clock.run_for(200)
                    try:
                        if other.evaluate(js):
                            return
                    except sync_api.Error:
                        pass  # it is reloading
                    other.wait_for_timeout(100)
                raise AssertionError(f"the other tab never showed: {js}")

            heads = lambda pg: pg.locator("#view section[data-folder] h2").all_inner_texts()  # noqa: E731
            toasted = lambda text: page.wait_for_function(  # noqa: E731
                "t => document.querySelector('#toast').textContent.includes(t)", arg=text)
            tool = lambda name, act: page.locator(f'#view [data-act="{act}"][aria-label$=" {name}"]')  # noqa: E731
            assert [h.lower() for h in heads(page)] == ["news", "tech"]
            assert tool("News", "askremovefolder").count() == 0  # it has sources

            # create, with Enter in the one field
            page.click('[data-act="addfolder"]')
            page.fill('#folderForm input[name="name"]', "Games")
            page.press('#folderForm input[name="name"]', "Enter")
            toasted("Folder Games created")
            assert page.evaluate("window.stayed") is True
            games = repo.list_folders(db.conn)[-1].id
            assert "Empty" in page.inner_text(f'section[data-folder="{games}"]')
            assert [h.lower() for h in heads(page)][-1] == "games" and "Games" in page.text_content("#side")  # listed, though hidden on this page
            follows("document.querySelectorAll('#view section[data-folder]').length === 3")

            # a taken name is refused and the dialog stays
            page.click('[data-act="addfolder"]')
            page.fill('#folderForm input[name="name"]', "news")
            page.click('[data-act="savefolder"]')
            toasted("already a folder with that name")
            assert page.locator("#folderForm").count() == 1
            page.click('.modal [data-act="close"] >> nth=0')

            # an empty folder gets no section in the story views
            open_view(page, "digest")
            assert "games" not in page.inner_text("#view").lower()
            open_view(page, "sources")

            tool("Games", "editfolder").click()
            assert page.input_value('#folderForm input[name="name"]') == "Games"
            page.fill('#folderForm input[name="name"]', "Play & Rest")
            page.click('[data-act="savefolder"]')
            toasted("Folder renamed to Play & Rest")
            assert [h.lower() for h in heads(page)][-1] == "play & rest" and page.evaluate("window.stayed") is True
            follows("document.querySelector('#view').textContent.includes('Play')")

            # move the only Tech source into it: its story goes too, and Tech can then be deleted
            page.click('#view [data-act="feedcfg"][data-f="c"]')
            page.select_option('select[data-fmeta="c:folder"]', games)
            page.click('.modal [data-act="close"] >> nth=0')
            page.wait_for_function("document.querySelector('#view section[data-folder=\"tech\"] .empty') !== null")
            open_view(page, "digest")
            page.wait_for_function("document.querySelector('#view').textContent.toLowerCase().includes('play')")
            sections = [h.lower() for h in page.locator("#view .sec-name").all_inner_texts()]
            assert sections and "tech" not in sections
            open_view(page, "sources")
            tool("Tech", "askremovefolder").click()
            page.click('[data-act="removefolder"]')
            toasted("Folder Tech deleted")
            assert [h.lower() for h in heads(page)] == ["news", "play & rest"]
            follows("document.querySelectorAll('#view section[data-folder]').length === 2")
            for view in ("overview", "digest", "blind", "coverage", "headlines", "saved", "pipeline", "settings"):
                open_view(page, view)
            browser.close()
    finally:
        next(server, None)
    assert not errors, errors
    assert names(db) == ["News", "Play & Rest"] and story_folders(db)["s-tech"] == games


@pytest.mark.ui
def test_folders_are_managed_from_settings(world):
    sync_api = pytest.importorskip("playwright.sync_api")
    from shots import new_page

    app, db = world
    now = utc_now()
    with db.tx() as c:
        for f in ("a", "b"):
            put(c, f, f"shared-{f}", 1, now, "s-shared")
        put(c, "c", "tech-1", 1, now, "s-tech")
    server = serve_app(app)
    url = next(server)
    where = lambda: {f.id: f.folder for f in repo.list_feeds(db.conn)}  # noqa: E731
    try:
        with sync_api.sync_playwright() as p:
            browser = p.chromium.launch()
            _, page = new_page(browser, (url,))
            errors: list[str] = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(url)
            open_view(page, "settings")
            settings_at(page, "folders")
            listed = lambda: page.locator(".fm-list li .nm").all_inner_texts()  # noqa: E731
            toasted = lambda text: page.wait_for_function(  # noqa: E731
                "t => document.querySelector('#toast').textContent.includes(t)", arg=text)
            rows = lambda: page.locator(".src-list li b").all_inner_texts()  # noqa: E731
            assert listed() == ["News", "Tech"] and rows() == ["A", "B"]

            # a new folder is picked at once, and starts empty
            page.click('.fm-list [data-act="addfolder"]')
            page.fill('#folderForm input[name="name"]', "Games")
            page.press('#folderForm input[name="name"]', "Enter")
            toasted("Folder Games created")
            games = repo.list_folders(db.conn)[-1].id
            assert listed() == ["Games", "News", "Tech"] and rows() == []  # A to Z
            assert page.locator('.fm-list [aria-current="true"] .nm').inner_text() == "Games"

            # renamed in place with Enter; a taken name is refused and put back
            name = page.locator(f'[data-fname="{games}"]')
            name.fill("Play")
            name.press("Enter")
            toasted("Folder renamed to Play")
            assert listed() == ["News", "Play", "Tech"] and names(db) == ["News", "Tech", "Play"]
            name.fill("tech")
            name.press("Enter")
            toasted("already a folder with that name")
            assert name.input_value() == "Play"

            # tick sources and move them together; Move waits for both a tick and a destination
            page.click('[data-act="fsel"][data-f="news"]')
            go = page.locator('[data-act="srcmove"]')
            assert go.is_disabled()
            page.check('[data-srcpick="a"]')
            assert go.is_disabled() and page.inner_text("#srcCount") == "1 selected"
            assert page.eval_on_selector("#srcAll", "e => e.indeterminate")
            page.check("#srcAll")
            assert page.inner_text("#srcCount") == "2 selected"
            page.select_option("#srcTo", games)
            go.click()
            toasted("Moved 2 feeds to Play")
            assert where() == {"a": games, "b": games, "c": "tech"} and rows() == []
            assert story_folders(db)["s-shared"] == games

            # a folder with sources asks where they go, then deletes; the page comes back on this tab
            page.click(f'[data-act="fsel"][data-f="{games}"]')
            assert rows() == ["A", "B"]
            page.click('.fm-detail [data-act="askremovefolder"]')
            page.select_option("#rfTo", "tech")
            page.click('[data-act="removefolder"]')
            toasted("Folder Play deleted")
            page.wait_for_selector(".fm-list")
            assert listed() == ["News", "Tech"] and where() == {"a": "tech", "b": "tech", "c": "tech"}
            assert story_folders(db)["s-shared"] == "tech"

            # an empty one just goes; the last folder with sources can't
            page.click('[data-act="fsel"][data-f="news"]')
            page.click('.fm-detail [data-act="askremovefolder"]')
            assert page.locator("#rfTo").count() == 0
            page.click('[data-act="removefolder"]')
            toasted("Folder News deleted")
            page.wait_for_function("document.querySelectorAll('.fm-list li').length === 1")
            assert page.locator('.fm-detail [data-act="askremovefolder"]').is_disabled()
            assert page.locator("#srcTo").count() == 0
            browser.close()
    finally:
        next(server, None)
    assert not errors, errors
    assert names(db) == ["Tech"]
