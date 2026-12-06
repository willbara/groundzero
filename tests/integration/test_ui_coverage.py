"""Coverage sorts and compares sources independently of the other story views."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import timedelta

import pytest
from conftest import offline_resolver, serve_app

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
        minimum = page.get_by_label("Minimum independent sources")
        sort = page.get_by_label("Sort by")
        ids = lambda: order.evaluate_all("rows => rows.map(r => r.dataset.id)")  # noqa: E731
        sync_api.expect(order).to_have_count(1)
        assert ids() == ["s1"]
        assert page.locator(".cv-side").evaluate("panel => getComputedStyle(panel).position") == "relative"
        minimum.select_option("2")
        assert ids() == ["s1", "s2", "s3"]
        sort.select_option("newest")
        assert ids() == ["s3", "s2", "s1"]
        order.first.click()

        page.get_by_role("button", name="Compare sources · All").click()
        dialog = page.locator("#modal")
        dialog.get_by_role("button", name="Clear").click()
        dialog.get_by_role("button", name="Save").click()
        sync_api.expect(dialog.get_by_role("status")).to_have_text("Select at least one source.")
        for fid in "abcpt":
            dialog.locator(f'[value="{fid}"]').check()
        dialog.get_by_role("button", name="Save").click()
        with page.expect_response(lambda r: r.url.endswith("/api/settings") and r.request.method == "PUT"):
            sort.select_option("gaps")
        assert ids() == ["s2", "s1", "s3"]
        sync_api.expect(order.last).to_have_attribute("aria-pressed", "true")
        detail = page.locator(".cv-side")
        sync_api.expect(detail.get_by_role("heading", name="No data 2")).to_be_visible()
        assert detail.get_by_role("heading", name="No coverage in this window", exact=False).count() == 0
        order.first.click()
        sync_api.expect(detail.get_by_role("heading", name="No coverage in this window 2")).to_be_visible()
        sync_api.expect(detail.get_by_role("heading", name="No data 1")).to_be_visible()

        page.reload()
        sync_api.expect(sort).to_have_value("gaps")
        sync_api.expect(minimum).to_have_value("2")
        sync_api.expect(page.get_by_role("button", name="Compare sources · 5")).to_be_visible()
        assert ids() == ["s2", "s1", "s3"]
        page.goto(base + "#coverage?scope=folder:other")
        sync_api.expect(page.get_by_role("button", name="Compare sources · All")).to_be_visible()
        page.goto(base + "#coverage?scope=folder:test")
        with page.expect_response(lambda r: r.url.endswith("/api/settings") and r.request.method == "PUT"):
            minimum.select_option("10")
        sync_api.expect(page.get_by_text("No stories meet the minimum of 10 independent sources.")).to_be_visible()
        page.click('[data-act="view"][data-v="digest"]')
        sync_api.expect(page.locator(".s-card")).to_have_count(1)  # app-wide threshold is still 5
        browser.close()
    assert not errors, errors
