"""Page layout asked for in review: a story's headlines come right after its summary tiles, before any
analysis; digest folders collapse; a story's coverage box leads to the Coverage page."""
from __future__ import annotations

import pytest

sync_api = pytest.importorskip("playwright.sync_api")
from shots import new_page  # noqa: E402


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


@pytest.mark.ui
def test_headlines_follow_the_tiles_and_summary_area(pipeline_server):
    with sync_api.sync_playwright() as p:
        browser, page, errors = open_page(p, pipeline_server)
        page.click('[data-act="view"][data-v="digest"]')
        seen = set()
        for card in page.locator('.s-card[data-act="story"]').all()[:6]:
            card.click()
            order = page.evaluate("""() => [...document.querySelector('.reader').children]
                .map(e => e.classList.contains('glance') ? 'tiles' : e.matches('section, .callout') ? (e.querySelector('h3, h4')?.textContent.trim() || '') : '')
                .filter(Boolean)""")
            before_headlines = order[:order.index("Headlines")]
            assert before_headlines in (["tiles"], ["tiles", "Summary"], ["tiles", "Tally only"]), order
            assert order[-1] == "Coverage", order
            seen |= set(order)
        assert "Facts" in seen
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
def test_digest_folders_collapse_apart_from_the_feeds_column_and_stay_so(pipeline_server):
    with sync_api.sync_playwright() as p:
        browser, page, errors = open_page(p, pipeline_server)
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

        # kept across a reload, with the story that was open for reading still open
        reading = page.locator("#dRead .r-title").inner_text()
        page.reload()
        page.wait_for_selector("#top h1")  # the address bar brings back the view it was on
        assert page.locator("#dRead .r-title").inner_text() == reading
        go_digest()
        assert digest_folders(page) == start | {first: (False, 0)} and side_folders(page) == column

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
def test_a_damaged_list_of_collapsed_folders_does_no_harm(pipeline_server, saved):
    with sync_api.sync_playwright() as p:
        browser, page, errors = open_page(p, pipeline_server, size={"width": 390, "height": 844})
        page.evaluate("v => localStorage.setItem('gz-digest-shut', v)", saved)
        page.reload()
        page.wait_for_selector("#top h1")  # the address bar brings back the view it was on
        page.click('[data-act="view"][data-v="digest"]')
        assert all(open_ for open_, _ in digest_folders(page).values())
        page.locator(".sec-fold").first.click()
        assert not next(iter(digest_folders(page).values()))[0]
        assert page.evaluate("() => document.documentElement.scrollWidth <= innerWidth")
        assert not errors, errors
        browser.close()


@pytest.mark.ui
def test_j_and_k_step_through_the_cards_as_they_are_listed(pipeline_server):
    """They used to follow the overall rank, jumping between folders, and could land on a muted story not on show."""
    with sync_api.sync_playwright() as p:
        browser, page, errors = open_page(p, pipeline_server)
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
        assert page.request.put(pipeline_server.rstrip("/") + "/api/settings", data={"mute": [title]}).ok
        page.reload()
        page.wait_for_selector("#top h1")  # the address bar brings back the view it was on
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


@pytest.mark.ui
@pytest.mark.parametrize("size", [{"width": 1440, "height": 900}, {"width": 390, "height": 844}])
def test_settings_tabs_show_one_group_at_a_time_in_aligned_rows(pipeline_server, size):
    with sync_api.sync_playwright() as p:
        browser, page, errors = open_page(p, pipeline_server, size)
        page.click('[data-act="view"][data-v="settings"]')
        tabs = page.locator('.set-tabs [role="tab"]')
        assert tabs.all_inner_texts() == ["Appearance", "Folders", "Extraction", "Fetcher", "Clustering",
                                          "Filters & alerts", "Model", "Data"]
        assert all(t.locator("svg").count() == 1 for t in tabs.all())
        wide = "document.querySelector('#view').scrollWidth - document.querySelector('#view').clientWidth"
        for i in range(tabs.count()):
            tabs.nth(i).click()
            assert page.locator('.set-tabs [aria-selected="true"]').inner_text() == tabs.nth(i).inner_text()
            assert page.evaluate(wide) <= 0, tabs.nth(i).inner_text()
            for card in page.locator(".set-card:not(.fm-list)").all():  # controls share both edges of one column
                edges = card.locator(":scope > .field > .ctl").evaluate_all(
                    "els => els.map(e => { const r = e.getBoundingClientRect(); return Math.round(r.left) + ':' + Math.round(r.right) })")
                assert len(set(edges)) <= 1, (tabs.nth(i).inner_text(), edges)
            # narrow: the tabs sit above the cards, as wide as them; wide: a column beside them. Either way the
            # page ends where the status bar above does
            sides = "s => s.map(q => { const r = document.querySelector(q).getBoundingClientRect(); return [Math.round(r.left), Math.round(r.right)] })"
            strip, bar, panel = page.evaluate(sides, ["#strip", ".set-tabs", "#setpanel"])
            if size["width"] > 1060:
                assert bar[0] == strip[0] and panel[1] == strip[1] and bar[1] < panel[0], (tabs.nth(i).inner_text(), strip, bar, panel)
            else:
                assert bar == panel, (tabs.nth(i).inner_text(), strip, bar, panel)
        for i in range(tabs.count()):
            tabs.nth(i).click()
            tops = page.eval_on_selector_all(".set-card .seg", "segs => segs.map(s => new Set([...s.children].map(b => b.offsetTop)).size)")
            assert all(t == 1 for t in tops), (tabs.nth(i).inner_text(), tops)
        widths = tabs.evaluate_all("els => els.map(e => Math.round(e.getBoundingClientRect().width))")
        assert max(widths) - min(widths) <= 1, widths
        # arrow keys move between tabs and keep the keyboard there
        tabs.nth(0).click()
        page.keyboard.press("ArrowRight")
        assert page.evaluate("document.activeElement.id") == "settab-folders"
        page.keyboard.press("ArrowLeft")
        page.keyboard.press("ArrowLeft")
        assert page.evaluate("document.activeElement.id") == "settab-data"
        browser.close()
    assert not errors, errors


@pytest.mark.ui
def test_digest_preview_uses_the_story_cards_headline_style(pipeline_server):
    with sync_api.sync_playwright() as p:
        browser, page, errors = open_page(p, pipeline_server)
        page.click('[data-act="view"][data-v="settings"]')
        page.locator('.ap-tabs [data-val="digest"]').click()
        title = page.locator('#ap-stage .s-card h3')
        assert title.inner_text()
        assert title.evaluate("el => getComputedStyle(el).textTransform") == "none"
        assert title.evaluate("el => getComputedStyle(el).letterSpacing") == "normal"
        assert page.locator('#ap-stage aside').count() == 0
        browser.close()
    assert not errors, errors


@pytest.mark.ui
def test_appearance_settings_can_be_reverted_individually(pipeline_server):
    with sync_api.sync_playwright() as p:
        browser, page, errors = open_page(p, pipeline_server, {"width": 390, "height": 844})
        page.click('[data-act="view"][data-v="settings"]')
        assert page.locator('.ap-revert:visible').count() == 0

        scale = page.get_by_role("slider", name="Interface scale")
        scale.press("End")
        page.click('.ap-controls [data-k="readFont"][data-val="sans"]')
        page.get_by_role("button", name="Ice", exact=True).click()
        page.click('.ap-controls [data-k="readLeading"][data-val="airy"]')
        assert page.locator('.ap-revert:visible').count() == 4

        def revert(label):
            button = page.get_by_role("button", name=f"Revert {label} to default")
            button.click()
            assert button.is_hidden()

        revert("Interface scale")
        assert scale.input_value() == "100"
        assert page.locator('[data-out="uiScale"]').inner_text() == "100%"
        assert scale.evaluate("el => document.activeElement === el")
        assert page.locator('html').evaluate("el => getComputedStyle(el).zoom") == "1"
        revert("Brand accent")
        assert page.locator('[data-ap-value="accent"]').inner_text() == "Amber"
        revert("Reading font")
        assert page.locator('html').get_attribute('data-read-font') == "serif"
        assert page.locator('html').get_attribute('data-read-leading') == "airy"
        assert page.locator('.ap-revert:visible').count() == 1
        with page.expect_response(lambda r: r.url.endswith("/api/settings") and r.request.method == "PUT") as saved:
            page.clock.run_for(500)
        prefs = saved.value.json()
        assert (prefs['uiScale'], prefs['hue'], prefs['sat'], prefs['readFont'], prefs['readLeading']) == (100, 32, 92, "serif", "airy")
        page.reload()
        page.wait_for_selector('.ap-revert:visible')
        assert page.locator('.ap-revert:visible').get_attribute('data-k') == "readLeading"
        browser.close()
    assert not errors, errors


@pytest.mark.ui
def test_fetch_limits_layout_choices_and_storage_work_on_the_page(pipeline_server):
    with sync_api.sync_playwright() as p:
        browser, page, errors = open_page(p, pipeline_server)
        saved = lambda: page.request.get(pipeline_server + "api/settings").json()  # noqa: E731

        def let_save():
            with page.expect_response(lambda r: r.url.endswith("/api/settings") and r.request.method == "PUT"):
                page.clock.run_for(500)  # the page saves settings shortly after a change

        page.click('[data-act="view"][data-v="settings"]')
        page.click('[data-act="settab"][data-val="fetcher"]')
        timeout = page.locator('select[data-set="fetchTimeout"]')
        assert timeout.locator("option").first.inner_text() == "Default · 20 s" and timeout.input_value() == "0"
        timeout.select_option("60")
        page.click('[data-act="toggle"][data-k="headlineImages"]')
        let_save()
        assert saved()["fetchTimeout"] == 60 and saved()["headlineImages"] is False

        page.click('[data-act="settab"][data-val="appearance"]')
        page.click('[data-act="set"][data-k="sideCollapsed"][data-val="true"]')
        page.click('[data-act="settab"][data-val="clustering"]')
        page.click('[data-act="set"][data-k="ovTop"][data-val="5"]')
        let_save()
        assert saved()["sideCollapsed"] is True and saved()["ovTop"] == 5
        page.click('[data-act="view"][data-v="overview"]')
        assert page.locator("#side").is_hidden()
        page.click('[data-act="view"][data-v="settings"]')
        page.click('[data-act="settab"][data-val="appearance"]')
        page.click('[data-act="set"][data-k="sideCollapsed"][data-val="false"]')
        page.click('[data-act="view"][data-v="overview"]')
        assert page.locator("#side").is_visible()

        page.click('[data-act="view"][data-v="settings"]')
        page.click('[data-act="settab"][data-val="data"]')
        page.wait_for_function("document.querySelector('[data-store=articles]').textContent.includes('saved')")
        assert page.inner_text('[data-store="db"]').split()[1] in ("kB", "MB")
        assert "headline picture" in page.inner_text('[data-store="pictures"]')
        assert "2026" in page.inner_text('[data-store="oldest"]')
        browser.close()
    assert not errors, errors


@pytest.mark.ui
def test_each_folder_sorts_its_own_sources_in_the_feeds_sidebar(pipeline_server):
    with sync_api.sync_playwright() as p:
        browser, page, errors = open_page(p, pipeline_server)
        # each folder as [its name, its count], then the same for the sources under it
        tree = lambda: page.eval_on_selector_all("#side .tree > div", """gs => gs.map(g => [...g.querySelectorAll('.row')]
            .map(r => [r.querySelector('.nm').textContent, +r.querySelector('.ct')?.textContent]))""")  # noqa: E731
        names = lambda rows: [n for n, _ in rows]  # noqa: E731
        in_order = lambda rows, reverse=False: names(rows) == sorted(names(rows), key=str.casefold, reverse=reverse)  # noqa: E731
        start = tree()
        assert in_order([g[0] for g in start]) and all(in_order(g[1:]) for g in start)  # until a folder is told otherwise

        def choose(value):  # for the first folder only
            page.click('[data-act="view"][data-v="settings"]')
            page.click('[data-act="settab"][data-val="folders"]')
            with page.expect_response(lambda r: r.url.endswith("/api/settings") and r.request.method == "PUT") as put:
                page.select_option('[data-frule$=":sort"]', value)
                page.clock.run_for(500)
            assert put.value.ok
            page.click('[data-act="view"][data-v="overview"]')
            got = tree()
            assert in_order([g[0] for g in got]) and got[1:] == start[1:]  # folders and the others stay put
            return got[0][1:]

        assert in_order(choose("za"), reverse=True)
        for value, reverse in (("most", True), ("least", False)):
            counts = [c for _, c in choose(value) if c == c]  # a failing source shows a dot, not its count
            assert counts == sorted(counts, reverse=reverse) and len(set(counts)) > 1
        assert in_order(choose(""))
        browser.close()
    assert not errors, errors


@pytest.mark.ui
def test_folders_are_dragged_into_a_new_order_which_is_kept(pipeline_server):
    with sync_api.sync_playwright() as p:
        browser, page, errors = open_page(p, pipeline_server)
        listed = lambda: page.locator(".fm-list li .nm").all_inner_texts()  # noqa: E731
        beside = lambda: page.locator("#side .row.folder .nm").all_inner_texts()  # noqa: E731

        def saving(act):
            with page.expect_response(lambda r: r.url.endswith("/api/settings") and r.request.method == "PUT") as put:
                act()
                page.clock.run_for(500)
            assert put.value.ok

        page.click('[data-act="view"][data-v="settings"]')
        page.click('[data-act="settab"][data-val="folders"]')
        start = listed()
        shown = page.inner_text('.fm-list [aria-current="true"] .nm')

        def drag_first_to_the_end():
            a, z = page.locator(".fm-list .grip").first.bounding_box(), page.locator(".fm-list li").last.bounding_box()
            page.mouse.move(a["x"] + a["width"] / 2, a["y"] + a["height"] / 2)
            page.mouse.down()
            page.mouse.move(a["x"] + a["width"] / 2, z["y"] + z["height"] - 2, steps=8)
            page.mouse.up()

        saving(drag_first_to_the_end)
        moved = start[1:] + start[:1]
        assert listed() == moved and page.inner_text('.fm-list [aria-current="true"] .nm') == shown
        page.click('[data-act="view"][data-v="overview"]')
        assert beside() == moved
        page.reload()
        page.wait_for_selector("#top h1")  # the address bar brings back the view it was on
        assert beside() == moved

        # the keyboard does the same, and the handle keeps the focus
        page.click('[data-act="view"][data-v="settings"]')
        page.click('[data-act="settab"][data-val="folders"]')
        grip = page.locator(".fm-list .grip").last
        grip.focus()

        def up_twice():
            page.keyboard.press("ArrowUp")
            page.keyboard.press("ArrowUp")

        saving(up_twice)
        assert listed() == [moved[-1], *moved[:-1]]
        browser.close()
    assert not errors, errors


@pytest.mark.ui
def test_sources_folders_collapse_and_stay_so(pipeline_server):
    with sync_api.sync_playwright() as p:
        browser, page, errors = open_page(p, pipeline_server)
        go = lambda: page.click('[data-act="view"][data-v="sources"]')  # noqa: E731
        folds = lambda: {f: (open_ == "true", rows) for f, open_, rows in page.eval_on_selector_all(  # noqa: E731
            "#view .sf", "all => all.map(s => [s.dataset.folder,"
            " s.querySelector('.sf-fold').getAttribute('aria-expanded'), s.querySelectorAll('.src-row').length])")}
        go()
        start, column = folds(), side_folders(page)
        first = list(start)[0]
        assert len(start) > 1 and all(open_ and rows for open_, rows in start.values())
        head = f'.sf[data-folder="{first}"] .sf-head'

        # anywhere on the heading folds that folder only, and the keyboard stays on it
        page.click(f"{head} .sf-meta")
        assert folds() == start | {first: (False, 0)} and side_folders(page) == column
        page.keyboard.press("Enter")
        assert folds() == start
        page.keyboard.press("Space")
        page.reload()
        page.wait_for_selector("#top h1")  # the address bar brings back the view it was on
        go()
        assert folds() == start | {first: (False, 0)}

        # a heading's own buttons don't fold it
        page.click(f'{head} [data-act="editfolder"]')
        page.click('.modal [data-act="close"] >> nth=0')
        assert folds()[first] == (False, 0)

        every = page.locator('[data-act="srcfoldall"]')
        every.click()
        assert set(folds().values()) == {(False, 0)} and every.inner_text() == "Expand all"
        every.click()
        assert folds() == start and every.inner_text() == "Collapse all"
        browser.close()
    assert not errors, errors


# What was squeezed or cut off with room to spare, by page. Each is short enough to be read whole.
SQUEEZE = {
    "digest": ".s-foot > span, .s-foot .ind",
    "headlines": ".hl-row .t, .hl-row .h small .at",
    "sources": ".sf-name, .kpi em, .src-row .sr-num, .src-row .sr-pct",
    "pipeline": ".stage .st-v, .stage .st-s",
}


@pytest.mark.ui
@pytest.mark.parametrize("width", [1440, 1100, 760, 390, 320])
def test_short_text_is_not_cut_off_and_source_rows_fit(pipeline_server, width):
    cut = """sel => [...document.querySelectorAll(sel)].filter(e => e.getClientRects().length
        && !e.matches('.u:not(.src-row *)') && getComputedStyle(e).position !== 'absolute'
        && getComputedStyle(e).display !== 'inline' && e.scrollWidth > e.clientWidth + 1).map(e => e.textContent)"""
    # nothing in a source's row sticks out of it or lies on top of something else in it
    rows = """() => [...document.querySelectorAll('.src-row')].filter(r => r.offsetParent).flatMap(r => {
        const box = r.getBoundingClientRect();
        const kids = [...r.children].map(c => [c.className, c.getBoundingClientRect()]).filter(k => k[1].width);
        return kids.flatMap(([name, a], i) => (a.right > box.right + 1 ? ['out ' + name] : []).concat(kids.slice(i + 1)
            .filter(([, b]) => Math.min(a.right, b.right) - Math.max(a.left, b.left) > 1
                && Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 1).map(([other]) => name + ' on ' + other)));
    })"""
    with sync_api.sync_playwright() as p:
        browser, page, errors = open_page(p, pipeline_server, {"width": width, "height": 844})
        for view, sel in SQUEEZE.items():
            page.locator(f'[data-act="view"][data-v="{view}"]').locator("visible=true").first.click()
            assert page.locator(sel).count(), view
            assert page.evaluate(cut, sel) == [], view
            if view == "headlines":  # a time stays on one line
                assert page.evaluate("""() => [...document.querySelectorAll('.hl-row .t')]
                    .filter(e => e.getClientRects().length && e.getBoundingClientRect().height > 20).length""") == 0
            if view == "sources":
                assert page.evaluate(rows) == []
                # the full-text share is on the bar's hover; without the bar, it is written out
                share = page.locator(".sr-pct").first
                if page.locator(".sr-text .qbar").first.is_visible():
                    assert share.bounding_box()["width"] <= 1
                    assert "% full text" in page.locator(".sr-text").first.get_attribute("data-tip")
                else:
                    assert share.bounding_box()["width"] > 20
        assert not errors, errors
        browser.close()


@pytest.mark.ui
@pytest.mark.parametrize("width", [1440, 760, 390, 320])
def test_blindspots_lines_all_start_the_same_distance_in(live_server, width):
    """Headings and notes started at the page's edge, while text in the boxes under them was indented, and not
    by the same amount from one box to the next."""
    # how far in each kind of line starts: its first text, or for chips, pictures and icons, the thing itself
    starts = """() => {
        const edge = document.querySelector('.bs').getBoundingClientRect().left;
        const text = e => { const r = document.createRange(); r.selectNodeContents(e); return [...r.getClientRects()].find(q => q.width); };
        const lines = { '.bs-what p': text, '.bs-what-btn': text, '.bs > .toolbar .seg button': text, '.bs-head h2': text,
            '.bs-head .chips .chip': 0, '.bs > .bs-count': text, '.bs-side .tag': text, '.bs-side h3': text,
            '.bs-buckets .kpi span': text, '.bs-row .thumb': 0, '.bs-table h3': text, '.bs-table > .note': text,
            '.bs-th span': text, '.bs-tr .fav': 0 };
        return Object.entries(lines).flatMap(([sel, how]) => {
            const e = [...document.querySelectorAll(sel)].find(x => x.getClientRects().length);
            return e ? [[sel, Math.round((how ? how(e) : e.getBoundingClientRect()).left - edge)]] : [];
        });
    }"""
    want = 15 if width <= 700 else 19
    seen = set()
    with sync_api.sync_playwright() as p:
        browser, page, errors = open_page(p, live_server, {"width": width, "height": 844})
        page.locator('[data-act="view"][data-v="blind"]').locator("visible=true").first.click()
        for tab in ("mine", "compare", "table"):
            page.click(f'[data-act="bltab"][data-val="{tab}"]')
            if tab == "mine" and page.locator('.bs-head .chips .chip').count() == 0:
                page.click('[data-act="blpick"]')
                page.locator(".pick-grid input").first.check()
                page.click('[data-act="picksave"]')
            found = page.evaluate(starts)
            seen.update(sel for sel, _ in found)
            assert [(s, x) for s, x in found if abs(x - want) > 1] == [], (tab, found)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert {".bs-head h2", ".bs-head .chips .chip", ".bs > .bs-count", ".bs-side h3", ".bs-table > .note"} <= seen, seen
        assert not errors, errors
        browser.close()


@pytest.mark.ui
def test_the_top_panel_stays_on_one_line_at_any_desktop_width(live_server):
    """A long state dropped to a second line of its own, leaving the panel tall and disjointed."""
    panel = """() => { const s = document.querySelector('#strip'), mid = e => { const r = e.getBoundingClientRect(); return r.top + r.height / 2; },
        state = s.querySelector('.state'), first = s.querySelector('.stats > span'), box = s.getBoundingClientRect();
        return { oneLine: box.height < 45 && Math.abs(mid(state) - mid(first)) < 4,
                 inside: state.getBoundingClientRect().right <= box.right }; }"""
    with sync_api.sync_playwright() as p:
        browser = p.chromium.launch()
        ctx, page = new_page(browser, (live_server,))
        page.goto(live_server)
        page.wait_for_selector("#strip .stats")
        for width in (1920, 1300, 1100, 950):
            page.set_viewport_size({"width": width, "height": 800})
            page.evaluate("document.querySelector('#strip .state').lastChild.textContent = 'Updating the digest · extracting facts'")
            assert page.evaluate(panel) == {"oneLine": True, "inside": True}, width
        browser.close()
