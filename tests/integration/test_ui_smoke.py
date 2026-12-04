"""UI smoke test: click through the interactive parts of the app and fail on any JS error."""
from __future__ import annotations

import pytest
from feedfix import FX

pytest.importorskip("playwright")
from playwright.sync_api import sync_playwright  # noqa: E402
from shots import new_page  # noqa: E402


def _close(page):
    page.click('#modal [data-act="close"]')
    page.wait_for_selector("#modal:not([open])", state="attached")


def _clickall(page, sel, limit=3):
    for el in page.locator(sel).all()[:limit]:
        if el.is_visible():
            el.click()


@pytest.mark.ui
def test_click_through_without_errors(pipeline_server):
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx, page = new_page(browser, (pipeline_server,))
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
        page.on("console", lambda m: m.type == "error" and "Failed to load resource" not in m.text
                and errors.append(f"console: {m.text}"))
        page.goto(pipeline_server)
        page.wait_for_selector(".ov-sec")
        try:
            _click_through(page)
        except Exception as e:
            raise AssertionError(f"{e}\nJS errors so far: {errors}") from e
        ctx.close()
        browser.close()
    assert not errors, errors


def _click_through(page):
    if True:

        # overview: expand a story, mark seen
        _clickall(page, '[data-act="ovexp"]', 2)
        _clickall(page, '[data-act="markseen"]', 1)
        # digest: open stories, toggle panels, open the article modal and compare
        page.click('[data-act="view"][data-v="digest"]')
        _clickall(page, '.s-card[data-act="story"]', 3)
        page.click('.s-card[data-act="story"]')
        _clickall(page, '[data-act="gate"]', 1)
        _clickall(page, '[data-act="fact"]', 2)
        for tab in ("timeline", "missing", "sources"):
            page.click(f'[data-act="covtab"][data-val="{tab}"]')
        _clickall(page, '[data-act="distinct"]', 1)
        page.locator('[data-act="article"]').first.click()
        _close(page)
        _clickall(page, '[data-act="compare"]', 1)
        if page.locator("#modal[open]").count():
            _close(page)
        _clickall(page, '[data-act="tab"][data-val="wire"]', 1)
        _clickall(page, '[data-act="tab"][data-val="stories"]', 1)
        _clickall(page, '[data-act="filter"][data-val="unread"]', 1)
        # an on-demand extraction (tally-only story)
        page.click('[data-act="filter"][data-val="all"]')
        cards = page.locator('.s-card[data-act="story"]').all()
        for c in cards[::-1]:
            c.click()
            if page.locator('[data-act="extract"]').count():
                page.click('[data-act="extract"]')
                page.clock.run_for(4000)
                break
        # bookmarks
        page.click('[data-act="view"][data-v="headlines"]')
        page.locator('[data-act="bookmark"]').first.click()
        for g in ("feed", "hour", "story"):
            page.click(f'[data-act="hlgroup"][data-val="{g}"]')
        page.fill("#hlSearch", FX.articles[0].title)
        page.click('[data-act="view"][data-v="saved"]')
        assert page.locator(".fcard").count() >= 1
        # blindspots, coverage, sources (+ feed settings modal)
        page.click('[data-act="view"][data-v="blind"]')
        page.click('[data-act="view"][data-v="coverage"]')
        page.click('[data-act="cgn"][data-val="all"]')
        page.click('[data-act="view"][data-v="sources"]')
        page.locator('[data-act="feedcfg"]').first.click()
        page.click('#modal [data-act="fttest"]')
        _close(page)
        # palette
        page.keyboard.press("Control+k")
        page.fill("#palIn", FX.articles[0].title)
        page.keyboard.press("ArrowDown")
        page.keyboard.press("Enter")
        # pipeline: run now, let the demo-speed run finish
        page.click('[data-act="view"][data-v="pipeline"]')
        page.click('[data-act="run"]')
        page.clock.run_for(15000)
        # settings: a few controls
        page.click('[data-act="view"][data-v="settings"]')
        page.click('[data-act="settab"][data-val="model"]')
        choices = page.locator('[data-act="set"][data-k="provider"]')
        assert choices.evaluate_all("els => els.map(e => e.dataset.val)") == ["local", "off"]
        assert "API" not in page.inner_text("#view")
        page.click('[data-act="set"][data-k="provider"][data-val="off"]')
        page.click('[data-act="set"][data-k="provider"][data-val="local"]')
        page.click('[data-act="settab"][data-val="data"]')
        page.get_by_role("switch", name="Developer tools").click()
        page.click('[data-act="settab"][data-val="extraction"]')
        page.click('[data-act="toggle"][data-k="showDropped"]')
        page.click('[data-act="theme"]')
        # let the wire deliver held articles and edits
        page.click('[data-act="view"][data-v="overview"]')
        page.clock.run_for(120_000)
