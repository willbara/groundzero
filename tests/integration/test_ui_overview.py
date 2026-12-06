"""Overview: each category lists its top stories only, and a story suddenly picking up outlets ranks higher."""
from __future__ import annotations

import pytest

sync_api = pytest.importorskip("playwright.sync_api")
from shots import new_page  # noqa: E402

# Scores made-up stories with the page's own ranking. `joins` are minutes before "now", one per outlet.
SCORE = """async cases => {
  const { hotAt } = await import('/js/render/overview.js'), { S } = await import('/js/state.js');
  S.minSources = 2;
  const now = 100000;
  return Object.fromEntries(Object.entries(cases).map(([name, c]) => {
    const arts = c.joins.map((ago, i) => ({ f: 'o' + i, time: now - ago }))
      .concat((c.followups || []).map(([i, ago]) => ({ f: 'o' + i, time: now - ago })));
    return [name, hotAt({ arts, copyOf: c.copies || {} }, now - (c.later ? -c.later : 0))];
  }));
}"""


@pytest.mark.ui
def test_surging_stories_rank_higher(pipeline_server):
    steady = [10 + 60 * i for i in range(20)]                       # 20 outlets, one an hour, still going
    surging = [600, 590, 580] + [100, 80, 70, 50, 40, 20, 10]       # 10 outlets, 7 of them just now
    even = [5 + 240 * i for i in range(8)]                          # 8 outlets, one every four hours
    revived = [1800, 1790, 1780, 1770, 1760, 30, 20, 5]             # 8 outlets, quiet for a day, then three more
    cases = {
        "steady": {"joins": steady}, "surging": {"joins": surging},
        "even": {"joins": even}, "revived": {"joins": revived},
        # outlets already on the story posting again is not a surge
        "chatty": {"joins": steady, "followups": [[i, 10] for i in range(2, 14)]},
        "later": {"joins": surging, "later": 360},
        "stale": {"joins": steady, "later": 5750},  # a day past the 72-hour stale limit, nothing new since
        "copied": {"joins": [300, 20, 10], "copies": {"o1": "o0", "o2": "o0"}},
    }
    with sync_api.sync_playwright() as p:
        browser = p.chromium.launch()
        ctx, page = new_page(browser, (pipeline_server,))
        page.goto(pipeline_server)
        page.wait_for_selector(".ov-sec")
        score = page.evaluate(SCORE, cases)
        browser.close()
    assert score["surging"] > score["steady"], score   # a smaller story breaking fast passes a bigger, steady one
    assert score["revived"] > score["even"], score     # as does one that comes back
    assert score["chatty"] == pytest.approx(score["steady"]), score
    assert score["later"] < score["surging"] / 2, score  # and it loses its heat once it goes quiet
    assert score["stale"] == pytest.approx(score["steady"] / 2, rel=0.05), score  # quiet past the stale limit, it halves in a day
    assert score["copied"] is None, score              # copies don't make a story


# Orders three made-up stories under each "Rank by" choice, best first.
ORDER = """async () => {
  const { hotAt, OV_RANKS } = await import('/js/render/overview.js'), { S } = await import('/js/state.js');
  S.minSources = 2;
  const now = 100000, story = joins => ({ arts: joins.map((ago, i) => ({ f: 'o' + i, time: now - ago })), copyOf: {} });
  const all = {
    big: story([3000, 2990, 2980, 2970, 2960, 2950, 2940, 2930, 2920]),   // nine outlets, two days ago
    fast: story([600, 590, 580, 90, 60, 30, 10]),                         // four of seven in the last two hours
    fresh: story([50, 45]),                                              // started under an hour ago
  };
  const first = S.ovRank;
  const order = Object.fromEntries(OV_RANKS.map(([mode]) => {
    S.ovRank = mode;
    return [mode, Object.keys(all).sort((a, b) => hotAt(all[b], now) - hotAt(all[a], now))];
  }));
  return { first, order };
}"""


@pytest.mark.ui
def test_each_ranking_choice_orders_stories_its_own_way(pipeline_server):
    with sync_api.sync_playwright() as p:
        browser = p.chromium.launch()
        ctx, page = new_page(browser, (pipeline_server,))
        page.goto(pipeline_server)
        page.wait_for_selector(".ov-sec")
        got = page.evaluate(ORDER)
        assert got["first"] == "trending"
        # a young two-outlet burst lists under Trending, but a settled nine-outlet story still ranks above it
        assert got["order"] == {"trending": ["fast", "big", "fresh"], "covered": ["big", "fast", "fresh"],
                                "rising": ["fast", "fresh", "big"], "newest": ["fresh", "fast", "big"]}, got
        # choosing one redraws Overview, is saved, and shows in Settings
        page.click(".ov-cfg summary")
        with page.expect_response(lambda r: r.url.endswith("/api/settings") and r.request.method == "PUT"):
            page.click('.ov-pop [data-val="covered"]')
            page.clock.run_for(500)
        assert page.request.get(f"{pipeline_server}api/settings").json()["ovRank"] == "covered"
        assert page.locator(".ov-pop").is_visible()
        assert page.locator('.ov-pop [data-val="covered"]').get_attribute("aria-pressed") == "true"
        page.click('[data-act="view"][data-v="settings"]')
        page.click('[data-act="settab"][data-val="clustering"]')
        assert page.locator('[data-k="ovRank"][data-val="covered"]').get_attribute("aria-pressed") == "true"
        browser.close()


@pytest.mark.ui
def test_each_category_lists_its_top_stories_and_the_number_can_be_changed(live_server):
    shown = "() => [...document.querySelectorAll('.ov-sec')].map(s => s.querySelectorAll('.ov-lead, .ov-row').length)"
    with sync_api.sync_playwright() as p:
        browser = p.chromium.launch()
        ctx, page = new_page(browser, (live_server,))
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(live_server)
        page.wait_for_selector(".ov-sec")
        assert max(page.evaluate(shown)) <= 10
        assert not page.locator(".ov-pop").is_visible()
        assert page.locator("#top .title-row .ov-cfg").count() == 1 and page.locator("#view .ov-cfg").count() == 0
        page.click(".ov-cfg summary")
        page.clock.run_for(16_000)  # the header redraws for its clock: the menu stays open
        assert page.locator(".ov-pop").is_visible()
        assert page.locator('.ov-pop [data-act="ovtop"][aria-pressed="true"]').text_content() == "10"
        with page.expect_response(lambda r: r.url.endswith("/api/settings") and r.request.method == "PUT"):
            page.click('.ov-pop [data-val="5"]')
            page.clock.run_for(500)  # the page saves settings shortly after a change
        counts = page.evaluate(shown)
        assert max(counts) == 5, counts
        assert page.locator(".ov-sec .sec-meta").count() == 0  # the folder headings carry no count
        assert page.request.get(f"{live_server}api/settings").json()["ovTop"] == 5
        # picking leaves it open, with the keyboard still on the choice; clicking elsewhere, or Escape, closes it
        assert page.locator(".ov-pop").is_visible()
        assert page.evaluate("document.activeElement.dataset.val") == "5"
        for close in (lambda: page.click("#top h1"), lambda: page.keyboard.press("Escape")):
            if not page.locator(".ov-pop").is_visible():
                page.click(".ov-cfg summary")
            assert page.locator(".ov-pop").is_visible()
            close()
            assert not page.locator(".ov-pop").is_visible()
        assert not errors, errors
        browser.close()


@pytest.mark.ui
@pytest.mark.parametrize("size", [None, {"width": 390, "height": 800}], ids=["desktop", "phone"])
def test_a_title_opens_the_digest_and_the_right_side_lists_the_sources(live_server, size):
    opened = "() => [document.querySelector('.rail-btn[aria-current]').dataset.v, document.querySelector('.s-card.active')?.dataset.sid]"
    with sync_api.sync_playwright() as p:
        browser = p.chromium.launch()
        ctx, page = new_page(browser, (live_server,))
        if size:
            page.set_viewport_size(size)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(live_server)
        page.wait_for_selector(".ov-sec")
        row = page.locator(".ov-row").first
        row_id = row.locator('[data-act="ovexp"]').get_attribute("data-id")
        lead_id = page.locator(".ov-lead").first.get_attribute("data-id")

        # the top story's source icons and "Who's reporting" are one button, on one line inside the card, at any width
        for width in ([390, 320] if size else [1600, 1451, 1440, 1300, 1100, 760]):
            page.set_viewport_size({"width": width, "height": 800})
            fits = page.locator(".ov-lead .who").first.evaluate("""b => {
                b.querySelector('.favstack .more').textContent = '+99';  // a big story's count is the widest
                const box = e => e.getBoundingClientRect(), card = box(b.closest('.ov-lead')), me = box(b);
                const parts = [b.querySelector('.favstack'), b.querySelector('.lbl'), b.querySelector('.chev')];
                const mid = parts.map(e => box(e).top + box(e).height / 2);
                return { inside: me.left >= card.left && me.right <= card.right, oneLine: Math.max(...mid) - Math.min(...mid) < 4,
                         parts: parts.every(e => box(e).left >= me.left && box(e).right <= me.right) }; }""")
            assert fits == {"inside": True, "oneLine": True, "parts": True}, (width, fits)
        if size:
            page.set_viewport_size(size)

        # the right side lists the sources, in place, and closes them again
        for sel, wrap in ((f'.ov-row [data-act="ovexp"][data-id="{row_id}"]', ".ov-item"),
                          (f'.ov-lead [data-act="ovexp"][data-id="{lead_id}"]', ".ov-leadwrap")):
            toggle = page.locator(sel)
            assert toggle.get_attribute("aria-expanded") == "false"
            toggle.click()
            assert toggle.get_attribute("aria-expanded") == "true"
            assert page.locator(f"{wrap}.open .ov-entry").count() >= 2
            assert page.evaluate("() => document.querySelector('.rail-btn[aria-current]').dataset.v") == "overview"
            toggle.click()
            assert page.locator(".ov-exp").count() == 0
        assert page.get_by_text("Open in digest").count() == 0

        # the title side of a row, and the top story's headline or picture, open the story in the digest
        targets = ((f'.ov-open[data-id="{row_id}"] .h', row_id), (".ov-lead .h >> nth=0", lead_id),
                   (".ov-lead .thumb >> nth=0", lead_id))
        for sel, sid in targets:
            page.click(sel)
            page.wait_for_selector(".s-card.active", state="attached")
            assert page.evaluate(opened) == ["digest", sid], sel
            page.click('.rail-btn[data-v="overview"]')
        # and from the keyboard
        for sel, sid in ((".ov-lead button.h >> nth=0", lead_id), (f'.ov-open[data-id="{row_id}"]', row_id)):
            page.locator(sel).press("Enter")
            page.wait_for_selector(".s-card.active", state="attached")
            assert page.evaluate(opened) == ["digest", sid], sel
            page.click('.rail-btn[data-v="overview"]')
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert not errors, errors
        browser.close()


@pytest.mark.ui
def test_on_a_phone_every_rows_divider_lines_up_whatever_its_count(live_server):
    """The right side was as wide as its source count, so a two-digit one moved that row's divider."""
    lefts = "() => [...new Set([...document.querySelectorAll('.ov-more')].map(e => Math.round(e.getBoundingClientRect().left)))]"
    spill = ("() => [...document.querySelectorAll('.ov-more .count')].filter(c => c.getBoundingClientRect().left < "
             "c.closest('.ov-more').getBoundingClientRect().left || c.scrollWidth > c.clientWidth + 1).length")
    with sync_api.sync_playwright() as p:
        browser = p.chromium.launch()
        ctx, page = new_page(browser, (live_server,))
        page.set_viewport_size({"width": 390, "height": 844})
        page.goto(live_server)
        page.wait_for_selector(".ov-row")
        # one, two and three digits side by side
        page.evaluate("() => [...document.querySelectorAll('.ov-more .count')].slice(0, 3).forEach((c, i) => "
                      "{ c.lastChild.textContent = ['7', '15', '100'][i]; })")
        assert page.locator(".ov-more").count() >= 3
        assert len(page.evaluate(lefts)) == 1, page.evaluate(lefts)
        assert page.evaluate(spill) == 0
        browser.close()


@pytest.mark.ui
@pytest.mark.parametrize("width", [1440, 760, 390, 320])
def test_whos_reporting_times_stay_on_one_line(pipeline_server, width):
    """The time had a 40px column, so "Mon 8:18 AM" broke over three lines; on a phone it was left out."""
    check = """() => {
        const rows = [...document.querySelectorAll('.ov-exp .ov-entry')];
        const shown = rows.map(r => [...r.querySelectorAll('.t, .at')].filter(e => e.getClientRects().length));
        // the longest a time gets: a date and a two-digit hour
        shown.forEach(s => s.forEach(e => e.textContent = 'Nov 18 12:55 PM' + (e.className === 'at' ? ' · ' : '')));
        const lines = e => new Set([...e.getClientRects()].map(r => Math.round(r.top))).size;
        const fits = e => e.className === 'at' || e.scrollWidth <= e.clientWidth + 1;
        const lefts = sel => new Set(rows.map(r => Math.round(r.querySelector(sel).getBoundingClientRect().left))).size;
        return { once: shown.every(s => s.length === 1), oneLine: shown.flat().every(e => lines(e) === 1 && fits(e)),
                 aligned: lefts('.h') === 1 && lefts('.bm-btn') === 1,
                 noScroll: document.documentElement.scrollWidth <= innerWidth };
    }"""
    with sync_api.sync_playwright() as p:
        browser = p.chromium.launch()
        ctx, page = new_page(browser, (pipeline_server,))
        page.set_viewport_size({"width": width, "height": 844})
        page.goto(pipeline_server)
        page.wait_for_selector(".ov-sec")
        page.locator(".ov-lead .who").first.click()
        assert page.evaluate(check) == {"once": True, "oneLine": True, "aligned": True, "noScroll": True}
        browser.close()
