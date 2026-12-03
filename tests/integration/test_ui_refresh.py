"""The Pipeline, Model and Filters & alerts pages of the 2026-12-02 UI refresh, on the pipeline stand-in."""
from __future__ import annotations

import pytest

sync_api = pytest.importorskip("playwright.sync_api")
from shots import new_page  # noqa: E402


def open_page(p, url):
    browser = p.chromium.launch()
    ctx, page = new_page(browser, (url,))
    page.set_viewport_size({"width": 1440, "height": 900})
    errors: list[str] = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(url)
    page.wait_for_selector(".ov-sec")
    return browser, page, errors


@pytest.mark.ui
def test_each_stage_tile_says_where_its_number_is_from_and_lists_what_it_counts(pipeline_server):
    with sync_api.sync_playwright() as p:
        browser, page, errors = open_page(p, pipeline_server)
        page.click('[data-act="view"][data-v="pipeline"]')
        tiles = page.locator("#stages .stage")
        assert tiles.count() == 8 and all(t.locator(".st-src").count() == 1 for t in tiles.all())
        for k in ("tally", "extract", "verify", "diff"):
            page.click(f'[data-act="pstage"][data-val="{k}"]')
            value = page.locator(f'[data-val="{k}"] .st-v').inner_text().replace(",", "")
            rows = page.locator("#pDetail .p-row")
            counted = rows.count() if k in ("tally", "extract") else sum(
                int(x.replace(",", "")) for x in page.locator("#pDetail .pr-n").all_inner_texts())
            assert value == str(counted), (k, value, counted)
            assert page.locator("#pDetail .st-src").inner_text() == page.locator(f'[data-val="{k}"] .st-src').inner_text()
        browser.close()
    assert not errors, errors


@pytest.mark.ui
def test_model_tab_shows_the_three_servers(pipeline_server):
    with sync_api.sync_playwright() as p:
        browser, page, errors = open_page(p, pipeline_server)
        page.goto(pipeline_server + "#settings/model")
        page.wait_for_selector("#srvBoard .srv")
        assert page.locator("#srvBoard .srv").count() == 3 and page.locator("#srvBoard .srv-link").count() == 2
        assert "not controlled" in page.locator(".srv-meta").inner_text()  # tests run no systemd units
        assert page.locator('#srvBoard [data-act="srv"]').count() == 0
        assert page.locator(".frz dl div").count() >= 8  # the frozen settings, read from the server
        browser.close()
    assert not errors, errors


@pytest.mark.ui
def test_a_watch_word_tags_its_stories_and_a_muted_story_folds_away(pipeline_server):
    with sync_api.sync_playwright() as p:
        browser, page, errors = open_page(p, pipeline_server)
        page.goto(pipeline_server + "#settings/mute")  # the old name still finds the tab
        page.wait_for_selector("#alertIn")
        page.click('[data-act="set"][data-k="alertMin"][data-val="2"]')
        word = page.evaluate("""async () => { const m = await import('/js/state.js');
            return m.multi()[0].title.split(/\\W+/).find(w => w.length > 5); }""")
        page.fill("#alertIn", word)
        page.press("#alertIn", "Enter")
        assert page.locator(".fl-list li").count() >= 1
        page.click('[data-act="view"][data-v="digest"]')
        first = page.locator('.s-card[data-act="story"]').first
        assert word.lower() in first.locator(".al-tag").inner_text().lower()
        sid = first.get_attribute("data-id")
        first.click()
        page.click(f'#dRead [data-act="mutestory"][data-id="{sid}"]')
        assert page.locator(f'.s-card[data-id="{sid}"]').count() == 0 and page.locator(".muted-row").count() >= 1
        with page.expect_response(lambda r: r.url.endswith("/api/settings") and r.request.method == "PUT"):
            page.clock.run_for(500)  # the page saves settings shortly after a change
        saved = page.request.get(pipeline_server + "api/settings").json()
        saved = saved.get("settings", saved)
        assert sid in saved["muteStories"] and word in saved["alerts"] and saved["alertMin"] == 2
        browser.close()
    assert not errors, errors
