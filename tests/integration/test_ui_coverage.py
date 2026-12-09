"""Coverage sorts and compares sources independently of the other story views."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import timedelta

import pytest
from conftest import offline_resolver, serve_app
from ui_nav import choose, open_view

from gz import repo, settings
from gz.models import Article, Feed, Folder
from gz.server import create_app
from gz.time import utc_now


@pytest.mark.ui
def test_coverage_preferences_sort_filter_and_survive_reload(cfg, empty_db):
    sync_api = pytest.importorskip("playwright.sync_api")
    now = utc_now()
    source_ids = "abcdept"
    with empty_db.tx() as c:
        repo.upsert_folder(c, Folder(id="test", name="Test News"))
        repo.upsert_folder(c, Folder(id="other", name="Test Other"))
        for fid in source_ids:
            repo.upsert_feed(c, Feed(id=fid, folder="test", name=f"Test {fid.upper()}", paused=fid == "p",
                                     health="warn" if fid == "t" else "ok"))
        repo.upsert_feed(c, Feed(id="z", folder="other", name="Test Z"))
        for i, fids in enumerate(("acdep", "bdet", "abc"), start=1):
            sid = f"s{i}"
            at = now - timedelta(hours=4 - i)
            repo.create_story(c, sid, "test", at)
            for fid in fids:
                a = Article(id=0, feed=fid, title=f"Test story {i}", url=f"https://{fid}.test/{i}",
                            at=at, text=f"{fid} {i}")
                repo.add_to_story(c, sid, repo.insert_article(c, a), at)
        settings.save(c, {"provider": "off"})

    app = create_app(cfg, empty_db, resolver=offline_resolver)
    with contextmanager(serve_app)(app) as base, sync_api.sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1400, "height": 900})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(base + "#coverage?scope=folder:test")
        order = page.locator(".cv-story")
        sources = page.locator('[data-act="cgsources"]')
        ids = lambda: order.evaluate_all("rows => rows.map(r => r.dataset.id)")  # noqa: E731
        sync_api.expect(order).to_have_count(1)
        assert ids() == ["s1"]
        choose(page, "cvmin", "2")
        sync_api.expect(order).to_have_count(3)
        assert ids() == ["s1", "s2", "s3"]
        choose(page, "cvsort", "newest")
        assert ids() == ["s3", "s2", "s1"]
        order.first.click()

        sync_api.expect(sources).to_have_text("Sources: All 7")
        sources.click()
        dialog = page.locator("#modal")
        dialog.get_by_role("button", name="Clear").click()
        dialog.get_by_role("button", name="Save").click()
        sync_api.expect(dialog.get_by_role("status")).to_have_text("Select at least one source.")
        for fid in "abcpt":
            dialog.locator(f'[value="{fid}"]').check()
        dialog.get_by_role("button", name="Save").click()
        with page.expect_response(lambda r: r.url.endswith("/api/settings") and r.request.method == "PUT"):
            choose(page, "cvsort", "gaps")
        assert ids() == ["s2", "s1", "s3"]
        # the story picked stays open under its row: of the five, a paused and a stale source have no data
        sync_api.expect(order.last).to_have_attribute("aria-expanded", "true")
        missed = page.locator(".cv-spread h4", has_text="Didn't run it")
        sync_api.expect(missed).to_have_text("Didn't run it 0 2 no data")
        order.first.click()
        sync_api.expect(missed).to_have_text("Didn't run it 2 1 no data")

        page.reload()
        sync_api.expect(page.locator('[data-menu="cv-sort"] > summary')).to_contain_text("Sort: Biggest gaps")
        sync_api.expect(page.locator('[data-menu="cv-min"] > summary')).to_contain_text("At least 2 sources")
        sync_api.expect(sources).to_have_text("Sources: 5 of 7")
        assert ids() == ["s2", "s1", "s3"]
        # the feed view: the same stories as cards, each source an icon under its kind; kept across a reload
        page.click('[data-act="cvview"][data-val="feed"]')
        cards = page.locator(".cvf-card")
        sync_api.expect(cards).to_have_count(3)
        assert cards.first.locator(".cvf-src").count() == 5 and cards.first.locator(".cvf-src.nd").count() == 1
        page.reload()
        sync_api.expect(cards).to_have_count(3)
        page.click('[data-act="cvview"][data-val="grid"]')
        sync_api.expect(order).to_have_count(3)
        page.goto(base + "#coverage?scope=folder:other")
        sync_api.expect(sources).to_have_text("Sources: All 1")
        page.goto(base + "#coverage?scope=folder:test")
        with page.expect_response(lambda r: r.url.endswith("/api/settings") and r.request.method == "PUT"):
            choose(page, "cvmin", "10")
        sync_api.expect(page.get_by_text("No Test News story has 10 or more independent sources yet.")).to_be_visible()
        open_view(page, "digest")
        sync_api.expect(page.locator(".s-card")).to_have_count(1)  # app-wide threshold is still 5
        browser.close()
    assert not errors, errors
