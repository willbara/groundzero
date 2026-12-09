"""Overview: each category lists its top stories only, and a story suddenly picking up outlets ranks higher."""
from __future__ import annotations

import pytest

sync_api = pytest.importorskip("playwright.sync_api")
from shots import new_page  # noqa: E402
from ui_nav import open_view, settings_at  # noqa: E402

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
    assert score["stale"] == pytest.approx(10, rel=0.02), score  # 20 outlets, quiet past the stale limit: halves in a day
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
        # a young two-outlet burst lists under Trending and, with heat weighted 3, passes a settled nine-outlet story
        assert got["order"] == {"trending": ["fast", "fresh", "big"], "covered": ["big", "fast", "fresh"],
                                "rising": ["fast", "fresh", "big"], "newest": ["fresh", "fast", "big"]}, got
        # choosing one redraws Overview, is saved, and shows in Settings
        page.click('[data-menu="ov-rank"] > summary')
        with page.expect_response(lambda r: r.url.endswith("/api/settings") and r.request.method == "PUT"):
            page.click('[data-menu="ov-rank"] [data-val="covered"]')
            page.clock.run_for(500)
        assert page.request.get(f"{pipeline_server}api/settings").json()["ovRank"] == "covered"
        assert page.locator('[data-menu="ov-rank"] .menu-pop').is_visible()  # the menu stays open for another choice
        assert page.locator('[data-menu="ov-rank"] [data-val="covered"]').get_attribute("aria-pressed") == "true"
        assert "Most covered" in page.inner_text('[data-menu="ov-rank"] > summary')
        open_view(page, "settings")
        settings_at(page, "clustering")
        assert page.locator('[data-k="ovRank"][data-val="covered"]').get_attribute("aria-pressed") == "true"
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
