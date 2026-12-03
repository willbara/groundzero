"""Phase 3 acceptance in a real browser: bookmarks live in the DB,
and non-http(s) links are never rendered as anchors."""
from __future__ import annotations

import pytest
from feedfix import feed_ids

pytest.importorskip("playwright")
from playwright.sync_api import sync_playwright  # noqa: E402
from shots import new_page  # noqa: E402


@pytest.mark.ui
def test_bookmark_survives_new_browser_profile(pipeline_server):
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx, page = new_page(browser, (pipeline_server,))
        page.goto(pipeline_server)
        page.click('[data-act="view"][data-v="headlines"]')
        btn = page.locator('[data-act="bookmark"]').first
        aid = btn.get_attribute("data-a")
        with page.expect_response(lambda r: f"/api/bookmarks/{aid}" in r.url):
            btn.click()
        ctx.close()
        # a brand-new profile: empty localStorage, no cookies
        ctx2, page2 = new_page(browser, (pipeline_server,))
        page2.goto(pipeline_server)
        page2.click('[data-act="view"][data-v="saved"]')
        assert page2.locator(".fcard").count() == 1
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
        page.click('[data-act="view"][data-v="headlines"]')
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
        page.click('[data-act="view"][data-v="sources"]')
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
