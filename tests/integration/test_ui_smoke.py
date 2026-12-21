"""UI smoke test: click through the interactive parts of the app and fail on any JS error."""
from __future__ import annotations

import pytest
from feedfix import FX

pytest.importorskip("playwright")
from playwright.sync_api import sync_playwright  # noqa: E402
from shots import new_page  # noqa: E402
from ui_nav import choose, open_view, settings_at  # noqa: E402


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
        open_view(page, "digest")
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
        open_view(page, "headlines")
        page.locator('[data-act="bookmark"]').first.click()
        for g in ("feed", "hour", "story"):
            choose(page, "hlgroup", g)
        # the feed view: a row per article with its picture, the same articles as the compact list; kept across a reload
        rows = page.locator(".hl-row").count()
        page.click('[data-act="hllook"][data-val="feed"]')
        assert page.locator(".hlf-row").count() == rows and page.locator(".hl-row").count() == 0
        page.reload()
        assert page.locator(".hlf-row").count() == rows
        page.click('[data-act="hllook"][data-val="list"]')
        assert page.locator(".hl-row").count() == rows
        page.fill("#hlSearch", FX.articles[0].title)
        open_view(page, "saved")
        assert page.locator(".sv-bm").count() >= 1
        # blindspots, coverage, sources (+ feed settings modal)
        open_view(page, "blind")
        open_view(page, "coverage")
        if page.locator('[data-act="cgn"]').count():  # "Show more", when there are more
            page.locator('[data-act="cgn"]').first.click()
        open_view(page, "sources")
        page.locator('[data-act="feedcfg"]').first.click()
        page.click('#modal [data-act="fttest"]')
        _close(page)
        # palette
        page.keyboard.press("Control+k")
        page.fill("#palIn", FX.articles[0].title)
        page.keyboard.press("ArrowDown")
        page.keyboard.press("Enter")
        # pipeline: run now, let the fast run finish
        open_view(page, "pipeline")
        page.click('[data-act="run"]')
        page.clock.run_for(15000)
        # settings: a few controls
        open_view(page, "settings")
        settings_at(page, "model")
        choices = page.locator('[data-act="set"][data-k="provider"]')
        assert choices.evaluate_all("els => els.map(e => e.dataset.val)") == ["local", "api_server", "off"]
        page.click('[data-act="set"][data-k="provider"][data-val="api_server"]')  # none is set up here: it asks for one
        assert page.input_value('#apiForm [name="url"]') == ""
        page.click("dialog .m-foot [data-act='close']")
        assert page.get_attribute('[data-act="set"][data-k="provider"][data-val="local"]', "aria-pressed") == "true"
        page.click('[data-act="set"][data-k="provider"][data-val="off"]')
        page.click('[data-act="set"][data-k="provider"][data-val="local"]')
        settings_at(page, "data")
        page.get_by_role("switch", name="Developer tools").click()
        settings_at(page, "extraction", advanced=True)
        page.click('[data-act="toggle"][data-k="showDropped"]')
        settings_at(page, "appearance")
        page.click('[data-k="theme"][data-val="light"]')
        # let the wire deliver held articles and edits
        open_view(page, "overview")
        page.clock.run_for(120_000)
