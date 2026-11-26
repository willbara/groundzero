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


def digest_folders(page) -> dict:
    """The digest list's sections: folder id -> (is it open, story cards shown)."""
    return {f: (open_, cards) for f, open_, cards in page.eval_on_selector_all(
        "#dList .list-sec", "secs => secs.map(s => { const h = s.querySelector('.sec-fold');"
        " return [h.dataset.f, h.getAttribute('aria-expanded') === 'true', s.querySelectorAll('.s-card').length]; })")}


def side_folders(page) -> list:
    return page.eval_on_selector_all("#side .row.folder", "rows => rows.map(r => r.getAttribute('aria-expanded'))")


@pytest.mark.ui
def test_digest_folders_collapse_apart_from_the_feeds_column_and_stay_so(live_server):
    with sync_api.sync_playwright() as p:
        browser, page, errors = open_page(p, live_server)
        go_digest = lambda: page.click('[data-act="view"][data-v="digest"]')  # noqa: E731
        go_digest()
        start = digest_folders(page)
        first, second = list(start)[:2]
        theirs = page.locator(f'#dList .list-sec:has(.sec-fold[data-f="{first}"]) .s-card')
        theirs = theirs.evaluate_all("cards => cards.map(c => c.dataset.sid)")
        assert all(open_ and cards for open_, cards in start.values())
        count = lambda f: page.locator(f'.sec-fold[data-f="{f}"] .sec-meta').inner_text()  # noqa: E731
        stories, column = count(first), side_folders(page)

        # one click on the heading: that folder only, its count still shown, the column untouched
        page.click(f'.sec-fold[data-f="{first}"] .sec-name')
        assert digest_folders(page) == start | {first: (False, 0)}
        assert count(first) == stories and side_folders(page) == column
        assert page.locator("#dList .list-sec.shut > :not(.fold-h)").count() == 0
        assert page.evaluate("() => document.activeElement.dataset.f") == first  # keyboard users keep their place
        page.keyboard.press("Enter")
        assert digest_folders(page) == start
        page.keyboard.press("Enter")

        # and the other way round
        page.click(f'#side [data-act="fold"][data-f="{second}"]')
        assert digest_folders(page) == start | {first: (False, 0)}
        page.click(f'#side [data-act="fold"][data-f="{second}"]')

        # kept across a reload, where the story opened for reading is one on show
        page.reload()
        page.wait_for_selector(".ov-sec")
        go_digest()
        assert digest_folders(page) == start | {first: (False, 0)} and side_folders(page) == column
        assert page.locator("#dList .s-card.active").count() == 1

        # j and k stay among the cards on show, from one end to the other
        shown = set(page.eval_on_selector_all("#dList .s-card", "c => c.map(e => e.dataset.sid)"))
        seen = set()
        for key in ["j"] * (len(shown) + 2) + ["k"] * (len(shown) + 2):
            page.keyboard.press(key)
            seen.add(page.locator("#dList .s-card.active").get_attribute("data-sid"))
        assert seen == shown
        assert digest_folders(page)[first] == (False, 0)

        # a listed story opened from somewhere else opens its folder, and stays open next time
        page.click('[data-act="view"][data-v="overview"]')
        on_overview = page.locator('#view [data-act="story"]').evaluate_all("els => els.map(e => e.dataset.id)")
        hidden = next(i for i in on_overview if i in theirs)
        # near its corner: the middle of the top story's card can be its "Who's reporting" button
        page.click(f'#view [data-act="story"][data-id="{hidden}"] >> nth=0', position={"x": 24, "y": 24})
        page.wait_for_selector(f'#dList .s-card.active[data-sid="{hidden}"]')
        assert digest_folders(page) == start
        assert page.evaluate("() => localStorage.getItem('gz-digest-shut')") == "[]"
        assert not errors, errors
        browser.close()


@pytest.mark.ui
@pytest.mark.parametrize("saved", ["not json", '{"a":1}', "null", '["gone"]'])
def test_a_damaged_list_of_collapsed_folders_does_no_harm(live_server, saved):
    with sync_api.sync_playwright() as p:
        browser, page, errors = open_page(p, live_server, size={"width": 390, "height": 844})
        page.evaluate("v => localStorage.setItem('gz-digest-shut', v)", saved)
        page.reload()
        page.wait_for_selector(".ov-sec")
        page.click('[data-act="view"][data-v="digest"]')
        assert all(open_ for open_, _ in digest_folders(page).values())
        page.locator(".sec-fold").first.click()
        assert not next(iter(digest_folders(page).values()))[0]
        assert page.evaluate("() => document.documentElement.scrollWidth <= innerWidth")
        assert not errors, errors
        browser.close()


@pytest.mark.ui
def test_j_and_k_step_through_the_cards_as_they_are_listed(live_server):
    """They used to follow the overall rank, jumping between folders, and could land on a muted story not on show."""
    with sync_api.sync_playwright() as p:
        browser, page, errors = open_page(p, live_server)
        go_digest = lambda: page.click('[data-act="view"][data-v="digest"]')  # noqa: E731
        listed = lambda: page.eval_on_selector_all("#dList .s-card", "c => c.map(e => e.dataset.sid)")  # noqa: E731
        selected = lambda: page.locator("#dList .s-card.active").get_attribute("data-sid")  # noqa: E731

        def walk(key, steps):
            seen = []
            for _ in range(steps):
                page.keyboard.press(key)
                seen.append(selected())
            return seen

        def check():
            cards = listed()
            page.click(f'#dList .s-card[data-sid="{cards[0]}"]')
            assert walk("j", len(cards)) == cards[1:] + cards[-1:]          # one card at a time, stopping at the end
            assert walk("k", len(cards)) == cards[-2::-1] + cards[:1]
            return cards

        go_digest()
        every = check()
        title = page.locator(f'#dList .s-card[data-sid="{every[1]}"] h3').inner_text()
        assert page.request.put(live_server.rstrip("/") + "/api/settings", data={"mute": [title]}).ok
        page.reload()
        page.wait_for_selector(".ov-sec")
        go_digest()
        assert check() == [c for c in every if c != every[1]]
        page.click('#dList [data-act="showmuted"]')
        assert check() == every
        assert not errors, errors
        browser.close()


@pytest.mark.ui
@pytest.mark.parametrize("size", [{"width": 1440, "height": 900}, {"width": 390, "height": 844}], ids=["wide", "phone"])
def test_a_storys_coverage_box_opens_its_spot_on_the_coverage_page(live_server, size):
    with sync_api.sync_playwright() as p:
        browser, page, errors = open_page(p, live_server, size=size)
        page.click('[data-act="view"][data-v="digest"]')
        # the last card of the folder listing the most: past the Coverage page's first eight, in the demo's Tech
        folder = page.eval_on_selector_all("#dList .list-sec", "secs => secs.sort((a, b) => b.querySelectorAll('.s-card')"
                                           ".length - a.querySelectorAll('.s-card').length)[0].querySelector('.sec-fold').dataset.f")
        cards = page.locator(f'#dList .list-sec:has(.sec-fold[data-f="{folder}"]) .s-card')
        assert cards.count() > 8
        last = cards.last.get_attribute("data-sid")
        cards.last.click()
        page.click('#dRead [data-act="gocoverage"]')
        row = page.locator(f'.cv-story[data-id="{last}"]')
        assert row.get_attribute("aria-pressed") == "true"
        assert page.get_attribute(f'[data-act="cgfolder"][data-val="{folder}"]', "aria-pressed") == "true"
        assert page.get_attribute('[data-act="cgn"][data-val="8"]', "aria-pressed") == "false"  # the list grew to hold it
        box, view = row.bounding_box(), page.locator("#view").bounding_box()
        assert box["y"] >= view["y"] - 1 and box["y"] + box["height"] <= view["y"] + view["height"] + 1, (box, view)
        assert page.evaluate("() => [scrollY, document.querySelector('.app').scrollTop]") == [0, 0]
        page.locator(".cv-title:visible").click()  # and back to the story
        page.wait_for_selector(f'#dList .s-card.active[data-sid="{last}"]', state="attached")
        assert not errors, errors
        browser.close()
