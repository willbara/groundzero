"""Phase 3 acceptance in a real browser: bookmarks live in the DB, the API key never reaches the browser,
and non-http(s) links are never rendered as anchors."""
from __future__ import annotations

import pytest

from gz import settings as user_settings

pytest.importorskip("playwright")
from playwright.sync_api import sync_playwright  # noqa: E402
from shots import new_page  # noqa: E402

KEY = "sk-ui-DO-NOT-LEAK-0987654321"


@pytest.mark.ui
def test_bookmark_survives_new_browser_profile(live_server):
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx, page = new_page(browser, (live_server,))
        page.goto(live_server)
        page.click('[data-act="view"][data-v="headlines"]')
        btn = page.locator('[data-act="bookmark"]').first
        aid = btn.get_attribute("data-a")
        with page.expect_response(lambda r: f"/api/bookmarks/{aid}" in r.url):
            btn.click()
        ctx.close()
        # a brand-new profile: empty localStorage, no cookies
        ctx2, page2 = new_page(browser, (live_server,))
        page2.goto(live_server)
        page2.click('[data-act="view"][data-v="saved"]')
        assert page2.locator(".fcard").count() == 1
        ctx2.close()
        browser.close()


@pytest.mark.ui
def test_api_key_not_in_browser(live_server, tmp_path, monkeypatch):
    monkeypatch.setattr(user_settings, "secrets_path", lambda: tmp_path / "secrets.toml")
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx, page = new_page(browser, (live_server,))
        bodies: list[str] = []
        page.on("response", lambda r: "/api/" in r.url and r.request.method == "GET" and bodies.append(r.text()))
        page.goto(live_server)
        page.click('[data-act="view"][data-v="settings"]')
        page.click('[data-act="set"][data-k="provider"][data-val="api"]')
        inp = page.locator('[data-secret="apiKey"]')
        inp.fill(KEY)
        with page.expect_response(lambda r: r.url.endswith("/api/settings") and r.request.method == "PUT"):
            inp.dispatch_event("change")
        page.wait_for_selector('[data-act="clearkey"]')
        assert page.locator('[data-secret="apiKey"]').input_value() == ""
        page.reload()
        page.wait_for_selector(".ov-sec")
        storage = page.evaluate("JSON.stringify(Object.assign({}, localStorage))")
        html = page.content()
        ctx.close()
        browser.close()
    assert (tmp_path / "secrets.toml").read_text().count(KEY) == 1
    assert KEY not in storage and KEY not in html
    assert bodies and all(KEY not in b for b in bodies)


@pytest.mark.ui
def test_unsafe_links_are_not_anchors(live_server, seeded_db):
    with seeded_db.tx() as c:
        c.execute("UPDATE articles SET url='javascript:alert(1)' WHERE id=1")
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx, page = new_page(browser, (live_server,))
        page.goto(live_server)
        page.click('[data-act="view"][data-v="headlines"]')
        hrefs = page.eval_on_selector_all("a[href]", "els => els.map(e => e.getAttribute('href'))")
        ctx.close()
        browser.close()
    assert hrefs and not any(h.lower().startswith("javascript:") for h in hrefs)
