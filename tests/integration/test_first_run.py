"""A new install has no sources and no folders. Adding the first source by hand has to work."""
from __future__ import annotations

import pytest
from conftest import serve_app
from feedfix import fake_resolver

from gz import repo
from gz.server import create_app


@pytest.fixture
def new_install(cfg, empty_db):
    return create_app(cfg, empty_db, resolver=fake_resolver), empty_db


def test_the_first_source_makes_the_first_folder(new_install):
    from fastapi.testclient import TestClient

    app, db = new_install
    with TestClient(app) as client:
        add = lambda n, **more: client.post("/api/feeds", json={"url": f"https://feeds.example.test/{n}.xml", **more})  # noqa: E731
        r = add("one", folder_name="  World <b>news</b> ")
        assert r.status_code == 200, r.text
        (folder,) = repo.list_folders(db.conn)
        assert folder.id == r.json()["folder"] and folder.name.startswith("World") and folder.tone
        # once there is a folder, a source must name one, and no second folder appears this way
        assert add("two").status_code == 422
        assert add("two", folder_name="Another").status_code == 422
        assert add("two", folder=folder.id).status_code == 200
        assert [f.name for f in repo.list_folders(db.conn)] == [folder.name]


def test_a_folder_name_is_optional_and_a_refused_source_makes_no_folder(new_install):
    from fastapi.testclient import TestClient

    app, db = new_install
    with TestClient(app) as client:
        assert client.post("/api/feeds", json={"url": "file:///etc/passwd"}).status_code == 422
        r = client.post("/api/feeds", json={"url": "https://feeds.example.test/x.xml", "folder": "gone"})
        assert r.status_code == 422 and repo.list_folders(db.conn) == []
        assert client.post("/api/feeds", json={"url": "https://feeds.example.test/x.xml"}).status_code == 200
        assert [f.name for f in repo.list_folders(db.conn)] == ["News"]


@pytest.mark.ui
def test_adding_the_first_source_on_the_page(new_install):
    sync_api = pytest.importorskip("playwright.sync_api")
    from shots import new_page

    app, db = new_install
    server = serve_app(app)
    url = next(server)
    try:
        with sync_api.sync_playwright() as p:
            browser = p.chromium.launch()
            _, page = new_page(browser, (url,))
            errors: list[str] = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(url)
            page.click('[data-act="view"][data-v="sources"]')

            def add(name: str):
                page.locator('[data-act="addfeed"]:visible').first.click()
                page.fill('#feedForm input[name="url"]', f"https://feeds.example.test/{name}.xml")
                page.fill('#feedForm input[name="name"]', name)

            add("First")
            assert page.input_value('#feedForm input[name="folder_name"]') == "News"
            page.fill('#feedForm input[name="folder_name"]', "World")
            page.click('[data-act="savefeed"]')
            page.wait_for_function("document.querySelector('#toast').textContent.includes('First added to World')")
            add("Second")  # now the folder is there to choose
            assert page.locator('#feedForm input[name="folder_name"]').count() == 0
            assert page.locator('#feedForm select[name="folder"] option').all_inner_texts() == ["World"]
            page.click('[data-act="savefeed"]')
            page.wait_for_function("document.querySelector('#toast').textContent.includes('Second added to World')")
            for view in ("overview", "digest", "blind", "coverage", "headlines", "saved", "pipeline", "settings", "sources"):
                page.click(f'[data-act="view"][data-v="{view}"]')
            assert page.locator('#view [data-act="askremove"]').count() == 2
            browser.close()
    finally:
        next(server, None)
    assert not errors, errors
    assert len(repo.list_feeds(db.conn)) == 2
