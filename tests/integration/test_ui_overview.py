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
def test_surging_stories_rank_higher(live_server):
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
        "copied": {"joins": [300, 20, 10], "copies": {"o1": "o0", "o2": "o0"}},
    }
    with sync_api.sync_playwright() as p:
        browser = p.chromium.launch()
        ctx, page = new_page(browser, (live_server,))
        page.goto(live_server)
        page.wait_for_selector(".ov-sec")
        score = page.evaluate(SCORE, cases)
        browser.close()
    assert score["surging"] > score["steady"], score   # a smaller story breaking fast passes a bigger, steady one
    assert score["revived"] > score["even"], score     # as does one that comes back
    assert score["chatty"] == pytest.approx(score["steady"]), score
    assert score["later"] < score["surging"] / 2, score  # and it fades once it goes quiet
    assert score["copied"] is None, score              # copies don't make a story


@pytest.mark.ui
def test_each_category_lists_its_top_stories_and_the_number_can_be_changed(live_server):
    shown = "() => [...document.querySelectorAll('.ov-sec')].map(s => s.querySelectorAll('.ov-lead, .ov-row').length)"
    metas = "() => [...document.querySelectorAll('.ov-sec .sec-meta')].map(e => e.textContent)"
    with sync_api.sync_playwright() as p:
        browser = p.chromium.launch()
        ctx, page = new_page(browser, (live_server,))
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(live_server)
        page.wait_for_selector(".ov-sec")
        assert max(page.evaluate(shown)) <= 10
        assert not page.locator(".ov-pop").is_visible()
        page.click(".ov-cfg summary")
        assert page.locator('.ov-pop [aria-pressed="true"]').text_content() == "10"
        with page.expect_response(lambda r: r.url.endswith("/api/settings") and r.request.method == "PUT"):
            page.click('.ov-pop [data-val="5"]')
            page.clock.run_for(500)  # the page saves settings shortly after a change
        counts = page.evaluate(shown)
        assert max(counts) == 5, counts
        assert any(m.startswith("top 5 of ") for m in page.evaluate(metas))
        assert page.request.get(f"{live_server}api/settings").json()["ovTop"] == 5
        # clicking elsewhere, or Escape, closes it
        for close in (lambda: page.click("#top h1"), lambda: page.keyboard.press("Escape")):
            page.click(".ov-cfg summary")
            assert page.locator(".ov-pop").is_visible()
            close()
            assert not page.locator(".ov-pop").is_visible()
        assert not errors, errors
        browser.close()
