"""Page layout asked for in review: Blindspots shows one category at a time and folds individual voices by
story; a story's headlines come right after its summary tiles, before any analysis."""
from __future__ import annotations

import pytest

sync_api = pytest.importorskip("playwright.sync_api")
from shots import new_page  # noqa: E402

TABS = {"singles": "Single-source", "voices": "Individual voices", "types": "One source type", "unknown": "Unknown feeds"}


def open_page(p, url, size=None):
    browser = p.chromium.launch()
    ctx, page = new_page(browser, (url,))
    if size:
        page.set_viewport_size(size)
    errors: list[str] = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(url)
    page.wait_for_selector(".ov-sec")
    return browser, page, errors


def tile(page, tab) -> int:
    return int(page.locator(f'.bl-tabs [data-val="{tab}"] b').text_content())


@pytest.mark.ui
def test_blindspots_shows_one_category_at_a_time_and_loses_nothing(live_server):
    with sync_api.sync_playwright() as p:
        browser, page, errors = open_page(p, live_server)
        page.click('[data-act="view"][data-v="blind"]')
        assert [t.strip() for t in page.locator(".bl-tabs button > span").all_text_contents()] == list(TABS.values())
        for tab in TABS:
            page.click(f'.bl-tabs [data-val="{tab}"]')
            assert page.locator(f'.bl-tabs [data-val="{tab}"]').get_attribute("aria-selected") == "true"
            assert page.locator('.bl-tabs [aria-selected="true"]').count() == 1
            # the category starts straight under the tiles: nothing else has to be scrolled past
            gap = page.evaluate("() => document.querySelector('.bl-sec, .view .empty').getBoundingClientRect().top"
                                " - document.querySelector('.bl-tabs').getBoundingClientRect().bottom")
            assert 0 <= gap < 40, (tab, gap)
        page.click('.bl-tabs [data-val="singles"]')
        shown = page.locator(".card .desc").all_text_contents()
        assert sum(int(x.split()[0]) for x in shown) == tile(page, "singles") > 0
        page.click('.bl-tabs [data-val="types"]')
        assert page.locator(".list-panel .lrow").count() == tile(page, "types") > 0
        page.click('.bl-tabs [data-val="voices"]')
        total = tile(page, "voices")
        heads = page.locator(".bv-head")
        assert total > heads.count() > 0 and page.locator(".bv-body").count() == 0  # closed until clicked
        assert sum(int(x.split()[0]) for x in page.locator(".bv-head .count").all_text_contents()) == total
        for i in range(heads.count()):
            heads.nth(i).click()
        assert page.locator(".bv-body .lrow").count() == total
        heads.first.click()
        assert page.locator(".bv-body").count() == heads.count() - 1
        page.locator(".bv-body button.h").first.click()  # a line still leads to its story
        page.wait_for_selector(".reader")
        page.click('.more-card[data-act="goblind"]')  # "N single-source stories" opens that category
        assert page.locator('.bl-tabs [aria-selected="true"]').get_attribute("data-val") == "singles"
        browser.close()
    assert not errors, errors


@pytest.mark.ui
def test_headlines_come_right_after_the_summary_tiles(live_server):
    with sync_api.sync_playwright() as p:
        browser, page, errors = open_page(p, live_server)
        page.click('[data-act="view"][data-v="digest"]')
        seen = set()
        for card in page.locator('.s-card[data-act="story"]').all()[:6]:
            card.click()
            order = page.evaluate("""() => [...document.querySelector('.reader').children]
                .map(e => e.classList.contains('glance') ? 'tiles' : e.matches('section, .callout') ? (e.querySelector('h3, h4')?.textContent.trim() || '') : '')
                .filter(Boolean)""")
            assert order[0] == "tiles" and order[1] == "Headlines" and order[-1] == "Coverage", order
            seen |= set(order)
        assert "Facts" in seen
        browser.close()
    assert not errors, errors


@pytest.mark.ui
def test_blindspots_fits_a_phone(live_server):
    with sync_api.sync_playwright() as p:
        browser, page, errors = open_page(p, live_server, {"width": 390, "height": 844})
        page.locator('[data-act="view"][data-v="blind"]').first.click()
        for tab in TABS:
            page.click(f'.bl-tabs [data-val="{tab}"]')
            if tab == "voices":
                page.locator(".bv-head").first.click()
            assert page.evaluate("document.documentElement.scrollWidth") <= 390, tab
        browser.close()
    assert not errors, errors
