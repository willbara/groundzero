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
def test_a_restarted_server_shows_restarting_until_it_answers(pipeline_server):
    """systemctl returns as soon as the unit restarts; the model answers only once it has loaded. The tile waits for
    that instead of showing "Not answering" (seen 2026-12-03: the page showed an error until it was refreshed)."""
    import copy

    chat = {"state": "ok", "polls": 0, "real": None}

    def board(route):
        d = copy.deepcopy(chat["real"])
        d["managed"] = True
        for s in d["services"]:
            s["actions"] = ["restart"] if s["id"] == "app" else ["restart", "stop"]
            if s["id"] == "chat":
                chat["polls"] += 1
                up = chat["state"] == "ok"
                s["health"] = {"ok": up, "state": chat["state"], "latency_ms": 5 if up else None,
                               "error": None if up else "ConnectError"}
                s["unit"] = {"name": "gz-chat", "loaded": True, "active": "active", "pid": 1, "memory": None,
                             "restarts": None, "since_s": 1}
        route.fulfill(json=d)

    def control(route):
        chat["state"] = "down"
        route.fulfill(json={"service": "chat", "action": "restart", "result": "restarting"})

    with sync_api.sync_playwright() as p:
        browser, page, errors = open_page(p, pipeline_server)
        chat["real"] = page.request.get(pipeline_server.rstrip("/") + "/api/servers").json()
        page.route("**/api/servers", board)
        page.route("**/api/servers/chat/restart", control)
        page.goto(pipeline_server + "#settings/model")
        pill = page.locator("#srvBoard .srv-chat .srv-state")
        sync_api.expect(pill).to_have_text("Running")
        page.click('#srvBoard [data-act="srv"][data-s="chat"][data-a="restart"]')
        n = chat["polls"]
        for _ in range(3):  # down for three checks, 1.5 s apart
            page.clock.run_for(1600)
            page.wait_for_timeout(100)
        sync_api.expect(pill).to_have_text("Restarting…")
        assert chat["polls"] > n
        assert page.locator('#srvBoard [data-act="srv"][data-s="chat"]').first.is_disabled()
        chat["state"] = "ok"
        page.clock.run_for(1600)
        sync_api.expect(pill).to_have_text("Running")
        sync_api.expect(page.locator(".toast", has_text="running again")).to_have_count(1)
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
        # every match is listed (in a box that scrolls), each with its picture, and a click opens it
        n = page.evaluate("async () => (await import('/js/alerts.js')).alerting().length")
        rows = page.locator(".fl-right .fl-box").first.locator(".fl-story")
        assert n >= 1 and rows.count() == n and rows.locator(".thumb").count() == n
        assert page.locator(".fl-right .fl-box").first.locator(".fl-list").evaluate("e => getComputedStyle(e).overflowY") == "auto"
        title = rows.first.locator("b").inner_text()
        rows.first.click()
        sync_api.expect(page.locator("#dRead")).to_contain_text(title)
        page.goto(pipeline_server + "#settings/filters")
        page.wait_for_selector("#alertIn")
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


@pytest.mark.ui
def test_the_bell_keeps_what_happened_not_what_you_just_did(pipeline_server):
    """A toast for an action ("Saved for later", "No longer following") isn't kept; alerts, runs, outlets joining a
    story and errors are, merged per story, kept across a reload, and a note about a story opens it."""
    with sync_api.sync_playwright() as p:
        browser, page, errors = open_page(p, pipeline_server)
        page.evaluate("""async () => {
            const u = await import('/js/ui.js'), m = await import('/js/state.js'), s = m.multi()[0];
            u.toast('slate', 'bookmark', 'Saved for later');
            u.toast('rose', 'alert', 'Something went wrong');
            for (const o of ['A', 'B']) u.notify({ kind: 'story', tone: 'sky', icon: 'radio', body: s.title, story: s.id,
                group: 'join:' + s.id, parts: [o], title: n => `${n.length} joined: ${n.join(', ')}` });
        }""")
        assert page.locator(".bell-n").inner_text() == "2"
        page.reload()
        page.wait_for_selector(".ov-sec")
        page.click(".bell-pill")
        items = page.locator("#notes .ntf-item")
        assert items.count() == 2 and items.first.locator("b").inner_text() == "2 joined: A, B"
        assert "Saved for later" not in page.locator("#notes").inner_text()
        assert page.locator("#notes .ntf-item.unread").count() == 2
        title = items.first.locator(".ntf-body").inner_text()
        items.first.click()
        assert page.locator("#notes").count() == 0 and page.locator(".bell-n").count() == 0  # closing marks them read
        sync_api.expect(page.locator("#dRead")).to_contain_text(title)
        page.click(".bell-pill")
        page.click('#notes [data-act="notesclear"]')
        assert "all caught up" in page.locator("#notes").inner_text()
        page.keyboard.press("Escape")
        assert page.locator("#notes").count() == 0
        browser.close()
    assert not errors, errors
