"""Persistence and link safety in a real browser."""
from __future__ import annotations

from contextlib import contextmanager

import pytest
from conftest import offline_resolver, serve_app
from feedfix import feed_ids

from gz.server import create_app

pytest.importorskip("playwright")
from playwright.sync_api import expect, sync_playwright  # noqa: E402
from shots import new_page  # noqa: E402
from ui_nav import open_view  # noqa: E402


@pytest.mark.ui
def test_settings_survive_immediate_reload_and_server_restart(cfg):
    with sync_playwright() as p:
        browser = p.chromium.launch()
        with contextmanager(serve_app)(create_app(cfg, resolver=offline_resolver)) as base:
            ctx, page = new_page(browser, (base,))
            page.goto(base + "#settings/appearance")
            page.click('[data-k="theme"][data-val="light"]')
            page.reload()  # the debounce timer has yet to run
            expect(page.locator('[data-k="theme"][data-val="light"]')).to_have_attribute("aria-pressed", "true")
            expect(page.locator("html")).to_have_attribute("data-theme", "light")
            assert page.request.get(base + "api/settings").json()["theme"] == "light"
            ctx.close()

        with contextmanager(serve_app)(create_app(cfg, resolver=offline_resolver)) as base:
            ctx, page = new_page(browser, (base,))
            page.goto(base + "#settings/appearance")
            expect(page.locator('[data-k="theme"][data-val="light"]')).to_have_attribute("aria-pressed", "true")
            ctx.close()
        browser.close()


@pytest.mark.ui
def test_stale_tab_saves_only_its_own_changes(any_server):
    url = any_server + "api/settings"
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx_old, old = new_page(browser, (any_server,))
        ctx_new, new = new_page(browser, (any_server,))
        old.goto(any_server + "#settings/fetcher")
        new.goto(any_server + "#settings/appearance")
        old.click("#setAdv")  # the timeout is an advanced setting
        old.wait_for_selector('[data-set="fetchTimeout"]')
        with new.expect_response(lambda r: r.url == url and r.request.method == "PUT"):
            new.click('[data-k="theme"][data-val="light"]')
            new.clock.run_for(500)
        with old.expect_response(lambda r: r.url == url and r.request.method == "PUT"):
            old.select_option('[data-set="fetchTimeout"]', "60")
            old.clock.run_for(500)
        saved = old.request.get(url).json()
        assert (saved["theme"], saved["fetchTimeout"]) == ("light", 60)
        ctx_old.close()
        ctx_new.close()
        browser.close()


@pytest.mark.ui
def test_settings_retry_after_a_failed_save(any_server):
    url = any_server + "api/settings"
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx, page = new_page(browser, (any_server,))
        page.route(url, lambda route: route.fulfill(status=503, json={"detail": "Temporarily unavailable"}))
        page.goto(any_server + "#settings/appearance")
        light = page.locator('[data-k="theme"][data-val="light"]')
        light.click()
        page.clock.run_for(500)
        expect(page.locator("#toast")).to_contain_text("Could not save settings")
        assert page.request.get(url).json()["theme"] == "dark"

        page.unroute(url)
        page.reload()
        expect(light).to_have_attribute("aria-pressed", "true")
        assert page.request.get(url).json()["theme"] == "light"
        ctx.close()
        browser.close()


@pytest.mark.ui
def test_bookmark_survives_new_browser_profile(pipeline_server):
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx, page = new_page(browser, (pipeline_server,))
        page.goto(pipeline_server)
        open_view(page, "headlines")
        btn = page.locator('[data-act="bookmark"]').first
        aid = btn.get_attribute("data-a")
        with page.expect_response(lambda r: f"/api/bookmarks/{aid}" in r.url):
            btn.click()
        ctx.close()
        # a brand-new profile: empty localStorage, no cookies
        ctx2, page2 = new_page(browser, (pipeline_server,))
        page2.goto(pipeline_server)
        open_view(page2, "saved")
        assert page2.locator(".sv-bm").count() == 1
        ctx2.close()
        browser.close()


@pytest.mark.ui
def test_unsafe_links_are_not_anchors(pipeline_server, pipeline_db):
    with pipeline_db.tx() as c:
        c.execute("UPDATE articles SET url='javascript:alert(1)' WHERE id=1")
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx, page = new_page(browser, (pipeline_server,))
        page.goto(pipeline_server)
        open_view(page, "headlines")
        hrefs = page.eval_on_selector_all("a[href]", "els => els.map(e => e.getAttribute('href'))")
        ctx.close()
        browser.close()
    assert hrefs and not any(h.lower().startswith("javascript:") for h in hrefs)


@pytest.mark.ui
def test_feed_changes_persist_and_unsafe_feed_refused(pipeline_server, pipeline_db):
    feed = feed_ids()[0]
    feed_path = f"/api/feeds/{feed}"
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx, page = new_page(browser, (pipeline_server,))
        page.goto(pipeline_server)
        open_view(page, "sources")
        with page.expect_response(lambda r: r.url.endswith(feed_path) and r.request.method == "PATCH"):
            page.click(f'[data-act="pause"][data-o="{feed}"]')
        page.click(f'[data-act="feedcfg"][data-f="{feed}"]')
        with page.expect_response(lambda r: r.url.endswith(feed_path) and r.request.method == "PATCH"):
            page.click('#modal [data-act="fcfg"][data-k="ft"][data-val="selector"]')
        page.click('#modal [data-act="close"]')
        page.wait_for_selector("#modal:not([open])", state="attached")
        page.click('.btn.primary[data-act="addfeed"]')
        page.fill('#feedForm input[name="url"]', "http://169.254.169.254/latest/meta-data/")
        page.fill('#feedForm input[name="name"]', "Metadata")
        with page.expect_response(lambda r: r.url.endswith("/api/feeds") and r.request.method == "POST"):
            page.click('[data-act="savefeed"]')
        page.wait_for_function("document.querySelector('#toast').innerText.includes('efused')")
        toast = page.inner_text("#toast")
        ctx.close()
        browser.close()
    assert "refused" in toast.lower()
    row = pipeline_db.conn.execute("SELECT paused, json_extract(cfg, '$.ft') ft FROM feeds WHERE id=?", (feed,)).fetchone()
    assert (row["paused"], row["ft"]) == (1, "selector")
    assert pipeline_db.conn.execute("SELECT COUNT(*) FROM feeds WHERE url LIKE '%169.254%'").fetchone()[0] == 0
