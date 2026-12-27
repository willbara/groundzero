"""The Pipeline, Model and Filters & alerts pages of the 2026-12-02 UI refresh, on the pipeline stand-in."""
from __future__ import annotations

import re

import pytest

sync_api = pytest.importorskip("playwright.sync_api")
from shots import new_page  # noqa: E402
from ui_nav import open_view, settings_at  # noqa: E402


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
def test_live_refresh_moves_an_already_loaded_article_into_its_story(pipeline_server, pipeline_db):
    with pipeline_db.tx() as c:
        row = dict(c.execute("SELECT * FROM story_articles ORDER BY article_id LIMIT 1").fetchone())
        c.execute("DELETE FROM story_articles WHERE article_id = :article_id", row)
    aid = row["article_id"]
    lookup = "(id) => window.__GZ?.stories.find(s => s.arts.some(a => a.id === id))?.id"
    with sync_api.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            _, page = new_page(browser, (pipeline_server,))
            page.add_init_script("window.__probe = true")
            page.goto(pipeline_server)
            assert page.wait_for_function(lookup, arg=aid).json_value() == f"x{aid}"
            with pipeline_db.tx() as c:
                c.execute("INSERT INTO story_articles(story_id, article_id, joined_at, sim) "
                          "VALUES(:story_id, :article_id, :joined_at, :sim)", row)
            page.evaluate("async () => { await (await import('/js/live.js')).refresh(); }")
            assert page.evaluate(lookup, aid) == row["story_id"]
            assert page.evaluate("(aid) => window.__GZ.SM['x' + aid].arts.length", aid) == 0
        finally:
            browser.close()


@pytest.mark.ui
def test_group_inspector_distinguishes_pair_similarity_and_older_joins(pipeline_server):
    with sync_api.sync_playwright() as p:
        browser, page, errors = open_page(p, pipeline_server)
        rows = page.evaluate("""async () => {
          const { FD, S, st } = await import("/js/state.js");
          const { factsPanel } = await import("/js/render/digest.js");
          S.developerTools = true;
          st.grpWhy = "mixeds0";
          st.grouping.set("mixed", { folder: "news", refused: [], articles: [
            { article_id: 1, sim: 0.65, rule: { method: "pairs", join_score: 0.5, window_h: 72 } },
            { article_id: 2, sim: 0.95, rule: { method: "similarity", join_score: 0.91, window_h: 48, sanity: false } },
            { article_id: 3, sim: 0.83, rule: null },
            { article_id: 4, sim: null, rule: { method: "merge", score: 0.97 } },
            { article_id: 5, sim: null, rule: { method: "split" } },
          ] });
          const outlets = Object.keys(FD).slice(0, 5);
          const lines = outlets.map((o, i) => ({ o, a: i + 1, t: "The fair opened." }));
          const facts = { sourced: true, shared: [{ o: outlets, lines }], unique: [], claims: [], dropped: [] };
          const el = document.createElement("div");
          el.innerHTML = factsPanel({ id: "mixed", facts });
          return [...el.querySelectorAll(".gw-line")].map(row => row.textContent);
        }""")
        assert len(rows) == 5
        assert "Story merge · 0.970" in rows[3] and "minimum" not in rows[3]
        assert "Moved with its feed" in rows[4] and "window" not in rows[4]
        assert "Grouping model · minimum 0.500" in rows[0] and "72 h window" in rows[0]
        assert "Similarity · minimum 0.910" in rows[1] and "48 h window" in rows[1]
        assert "Rule not recorded" in rows[2] and "minimum" not in rows[2]
        assert not errors, errors
        browser.close()


@pytest.mark.ui
def test_each_stage_tile_says_where_its_number_is_from_and_lists_what_it_counts(pipeline_server):
    with sync_api.sync_playwright() as p:
        browser, page, errors = open_page(p, pipeline_server)
        open_view(page, "pipeline")
        tiles = page.locator("#stages .stage")
        assert tiles.count() == 8 and all(t.locator(".st-src").count() == 1 for t in tiles.all())
        for k in ("tally", "extract", "verify", "diff"):
            page.click(f'[data-act="pstage"][data-val="{k}"]')
            value = page.locator(f'[data-val="{k}"] .st-v').inner_text().replace(",", "")
            rows = page.locator("#pDetail .p-row")
            counted = rows.count() if k in ("tally", "extract") else sum(
                int(x.replace(",", "")) for x in page.locator("#pDetail .pr-n").all_inner_texts())
            assert value == str(counted), (k, value, counted)
        browser.close()
    assert not errors, errors


@pytest.mark.ui
def test_developer_tools_hide_diagnostics_and_leave_pipeline_accessible(pipeline_server):
    with sync_api.sync_playwright() as p:
        browser, page, errors = open_page(p, pipeline_server)
        page.goto(pipeline_server + "#settings/servers")
        page.wait_for_selector("#mdPage .srv")
        assert page.locator("#mdPage .srv").count() == 3
        assert "outside Groundzero" in page.locator(".srv-meta").inner_text()  # tests run no systemd units
        assert page.locator('#mdPage [data-act="srv"]').count() == 0
        assert page.locator(".frz").count() == 0
        assert page.locator(".srv-facts").count() == 0
        open_view(page, "pipeline")
        assert page.locator("#stages .stage").count() == 8
        page.goto(pipeline_server + "#settings/model")
        toggle = page.get_by_role("switch", name="Developer tools")
        sync_api.expect(toggle).to_have_attribute("aria-checked", "false")
        with page.expect_response(lambda r: r.url.endswith("/api/settings") and r.request.method == "PUT"):
            toggle.click()
            page.clock.run_for(500)
        page.reload()
        sync_api.expect(toggle).to_have_attribute("aria-checked", "true")
        settings_at(page, "servers")
        sync_api.expect(page.locator(".srv-facts")).to_have_count(3)
        settings_at(page, "diagnostics")
        assert page.locator(".frz dl div").count() >= 8  # the frozen settings, read from the server
        settings_at(page, "model")
        toggle.click()
        settings_at(page, "servers")
        assert page.locator(".frz").count() == 0 and page.locator(".srv-facts").count() == 0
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
        page.goto(pipeline_server + "#settings/servers")
        pill = page.locator("#srv-chat .srv-state")
        sync_api.expect(pill).to_have_text("Running")
        page.click('#mdPage [data-act="srv"][data-s="chat"][data-a="restart"]')
        n = chat["polls"]
        for _ in range(3):  # down for three checks, 1.5 s apart
            page.clock.run_for(1600)
            page.wait_for_timeout(100)
        sync_api.expect(pill).to_have_text("Restarting…")
        assert chat["polls"] > n
        assert page.locator('#mdPage [data-act="srv"][data-s="chat"]').first.is_disabled()
        chat["state"] = "ok"
        page.clock.run_for(1600)
        sync_api.expect(pill).to_have_text("Running")
        sync_api.expect(page.locator(".toast", has_text="running again")).to_have_count(1)
        browser.close()
    assert not errors, errors


@pytest.mark.ui
def test_stopping_the_app_asks_first_then_says_how_to_start_it(pipeline_server):
    import copy

    app = {"up": True, "posts": 0}

    def board(route):
        if not app["up"]:
            return route.abort()
        d = copy.deepcopy(app["real"])
        d["managed"] = True
        d["services"][0].update(actions=["restart", "stop"], start="scripts/serve.sh")
        route.fulfill(json=d)

    def stop(route):
        app["posts"] += 1
        app["up"] = False
        route.fulfill(json={"service": "app", "action": "stop", "result": "stopped"})

    with sync_api.sync_playwright() as p:
        browser, page, errors = open_page(p, pipeline_server)
        app["real"] = page.request.get(pipeline_server + "api/servers").json()
        page.route("**/api/servers", board)
        page.route("**/api/servers/app/stop", stop)
        page.goto(pipeline_server + "#settings/servers")
        tile, modal = page.locator("#srv-app"), page.locator("#modal")
        button = '#mdPage [data-act="srv"][data-s="app"][data-a="stop"]'
        page.click(button)
        sync_api.expect(modal).to_contain_text("scripts/serve.sh")
        modal.get_by_text("Cancel").click()
        assert app["posts"] == 0
        page.click(button)
        page.click('#modal [data-act="srvgo"]')
        sync_api.expect(tile.locator(".srv-state")).to_have_text("Stopped")
        sync_api.expect(tile).to_contain_text("scripts/serve.sh")
        sync_api.expect(page.locator('#mdPage [data-act="srv"]')).to_have_count(0)  # nothing here can answer a click
        app["up"] = True  # started again from the terminal
        page.clock.run_for(6500)
        sync_api.expect(tile.locator(".srv-state")).to_have_text("Running")
        sync_api.expect(page.locator(button)).to_have_count(1)
        browser.close()
    assert app["posts"] == 1
    assert not [e for e in errors if "ERR_FAILED" not in e], errors


@pytest.mark.ui
@pytest.mark.parametrize(("provider", "said"), [("local", "Chat model needs attention"), ("off", "Everything needed is running"),
                                                ("api_server", "Everything needed is running")])
def test_a_stopped_chat_model_needs_attention_only_when_runs_use_it(pipeline_server, provider, said):
    import copy

    with sync_api.sync_playwright() as p:
        browser, page, errors = open_page(p, pipeline_server)
        real = page.request.get(pipeline_server + "api/servers").json()

        def board(route):
            d = copy.deepcopy(real)
            for s in d["services"]:
                up = s["id"] != "chat"
                s["health"] = {"ok": up, "state": "ok" if up else "down"}
            route.fulfill(json=d)
        page.route("**/api/servers", board)
        page.request.put(pipeline_server + "api/settings", data={"provider": provider})
        page.reload()
        page.wait_for_selector(".ov-sec")
        open_view(page, "settings")
        settings_at(page, "servers")
        sync_api.expect(page.locator("#srvTop .srv-sum")).to_have_text(said)
        browser.close()
    assert not errors, errors


@pytest.mark.ui
def test_a_watch_word_tags_its_stories_and_a_muted_story_folds_away(pipeline_server):
    with sync_api.sync_playwright() as p:
        browser, page, errors = open_page(p, pipeline_server)
        page.goto(pipeline_server + "#settings/mute")  # the old name still finds the section
        page.wait_for_selector("#alertIn")
        page.click('[data-act="set"][data-k="alertMin"][data-val="2"]')
        word = page.evaluate("""async () => { const m = await import('/js/state.js');
            return m.multi()[0].title.split(/\\W+/).find(w => w.length > 5); }""")
        page.fill("#alertIn", word)
        page.press("#alertIn", "Enter")
        # every match is listed on a page of its own, each with its picture, and a click opens it
        n = page.evaluate("async () => (await import('/js/alerts.js')).alerting().length")
        assert page.locator('[data-act="setsub"][data-val="matches"]').inner_text().endswith(f"{n} stor{'y' if n == 1 else 'ies'}")
        settings_at(page, "matches")
        rows = page.locator(".sp-subpage .fl-story")
        assert n >= 1 and rows.count() == n and rows.locator(".thumb").count() == n
        title = rows.first.locator("b").inner_text()
        rows.first.click()
        sync_api.expect(page.locator("#dRead")).to_contain_text(title)
        page.goto(pipeline_server + "#settings/filters")
        page.wait_for_selector("#alertIn")
        open_view(page, "digest")
        first = page.locator('.s-card[data-act="story"]').first
        assert word.lower() in first.locator(".al-tag").inner_text().lower()
        sid = first.get_attribute("data-id")
        first.click()
        page.click("#dRead .r-more > summary")  # Mute is under the story's other actions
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


def gguf(arch: str) -> bytes:
    import struct
    key, val = b"general.architecture", arch.encode()
    return b"GGUF" + struct.pack("<IQQ", 3, 0, 1) + struct.pack("<Q", len(key)) + key + struct.pack("<IQ", 8, len(val)) + val


@pytest.mark.ui
def test_the_file_list_from_hugging_face_can_be_closed(pipeline_server):
    listing = '{"files": [{"name": "Tiny-Q4.gguf", "path": "Tiny-Q4.gguf", "size": 1000, "have": false}]}'
    with sync_api.sync_playwright() as p:
        browser, page, errors = open_page(p, pipeline_server)
        page.route("**/api/models/hf?*", lambda route: route.fulfill(content_type="application/json", body=listing))
        page.goto(pipeline_server + "#settings/models")
        # Settings draws itself again once the servers have answered; a click that lands in that moment (mouse down on
        # the old button, up on the new one) is lost, so wait for the answer first
        sync_api.expect(page.locator("#mdPage")).to_contain_text("Running")
        page.fill("#hfRepo-chat", "someone/Tiny-GGUF")
        page.click("#hfForm-chat [type=submit]")
        sync_api.expect(page.locator("#mdlGet-chat .mf-hf-list")).to_contain_text("Tiny-Q4.gguf")
        page.get_by_role("button", name="Close the file list").click()
        sync_api.expect(page.locator("#mdlGet-chat .mf-hf-list")).to_have_count(0)
        sync_api.expect(page.locator("#mdlGet-chat .mf-hf-head")).to_have_count(0)
        assert page.input_value("#hfRepo-chat") == "someone/Tiny-GGUF"   # the address stays, to list again
        assert not errors
        browser.close()


@pytest.mark.ui
def test_model_files_switch_each_model_and_back(pipeline_server, cfg):
    """Settings → Model → Model files, on the test's own models/ folder: two panels, one per kind of model. Another
    chat file is used and the tested one's row uses it again; an embedding file is switched the same way, and a file
    nothing uses is deleted."""
    from pathlib import Path

    from gz.modelfiles import TESTED
    link = Path(cfg.chat.model)
    models = link.parent
    for folder, name, arch in (("chat", TESTED["chat"], "qwen35"), ("chat", "Other-3B-Q8_0.gguf", "llama"),
                               ("embedding", TESTED["embed"], "bert"), ("embedding", "bge-small-Q8_0.gguf", "bert")):
        (models / folder).mkdir(parents=True, exist_ok=True)
        (models / folder / name).write_bytes(gguf(arch))
    link.symlink_to(f"chat/{TESTED['chat']}")
    Path(cfg.embed.model).symlink_to(f"embedding/{TESTED['embed']}")
    with sync_api.sync_playwright() as p:
        browser, page, errors = open_page(p, pipeline_server)
        page.goto(pipeline_server + "#settings/models")
        chat_rows, embed_rows = page.locator("#mdlFiles-chat .mf-file"), page.locator("#mdlFiles-embed .mf-file")
        sync_api.expect(chat_rows).to_have_count(2)
        sync_api.expect(embed_rows).to_have_count(2)
        # the two kinds are separate panels, each in its own colour
        assert page.locator("#set-chat .t-orange #mdlFiles-chat").count() == 1
        assert page.locator("#set-embed .t-indigo #mdlFiles-embed").count() == 1
        row = lambda n: page.locator("#mdlFiles-chat .mf-file", has_text=n)  # noqa: E731
        erow = lambda n: page.locator("#mdlFiles-embed .mf-file", has_text=n)  # noqa: E731
        assert row(TESTED["chat"]).locator('[aria-label="In use for chat"]').count() == 1
        assert erow(TESTED["embed"]).locator('[aria-label="In use for grouping"]').count() == 1
        row("Other-3B").locator('[data-act="mfuse"]').click()
        sync_api.expect(page.locator("#modal")).to_contain_text("Use for chat with Other-3B-Q8_0.gguf?")
        assert "Untested" not in page.locator("#modal").inner_text()  # no warning is shown any more
        with page.expect_response("**/api/models/activate"):
            page.click('[data-act="mfusego"]')
        assert link.resolve().name == "Other-3B-Q8_0.gguf"
        sync_api.expect(row("Other-3B").locator('[aria-label="In use for chat"]')).to_have_count(1)
        # the tested file's row offers its use button again
        row(TESTED["chat"]).locator('[data-act="mfuse"]').click()
        sync_api.expect(page.locator("#modal")).to_contain_text(f"Use for chat with {TESTED['chat']}?")
        with page.expect_response("**/api/models/activate"):
            page.click('[data-act="mfusego"]')
        assert link.resolve().name == TESTED["chat"]
        sync_api.expect(row(TESTED["chat"]).locator('[aria-label="In use for chat"]')).to_have_count(1)
        # an embedding file: the confirmation says its articles are embedded again
        erow("bge-small").locator('[data-act="mfuse"]').click()
        sync_api.expect(page.locator("#modal")).to_contain_text("embedded again")
        with page.expect_response("**/api/models/activate"):
            page.click('[data-act="mfusego"]')
        assert Path(cfg.embed.model).resolve().name == "bge-small-Q8_0.gguf"
        sync_api.expect(erow("bge-small").locator('[aria-label="In use for grouping"]')).to_have_count(1)
        # deleting leaves the other folder alone
        row("Other-3B").locator('[data-act="mfdel"]').click()
        with page.expect_response(lambda r: r.request.method == "DELETE"):
            page.click('[data-act="mfdelgo"]')
        sync_api.expect(chat_rows).to_have_count(1)
        sync_api.expect(embed_rows).to_have_count(2)
        assert not (models / "chat" / "Other-3B-Q8_0.gguf").exists()
        browser.close()
    assert not errors, errors


@pytest.mark.ui
def test_extract_from_sets_and_removes_the_trial_limit(pipeline_server):
    with sync_api.sync_playwright() as p:
        browser, page, errors = open_page(p, pipeline_server)
        page.goto(pipeline_server + "#settings/model")
        page.wait_for_selector('[data-act="trial"]')
        with page.expect_response("**/api/trial"):
            page.click('[data-act="trial"][data-val="now"]')
        sync_api.expect(page.locator('[data-act="trial"][data-val="now"]')).to_have_attribute("aria-pressed", "true")
        with page.expect_response("**/api/trial") as r:
            page.fill("#trialSince", "2026-11-30T06:30")
            page.locator("#trialSince").dispatch_event("change")
        since = r.value.json()["extractSince"]
        assert page.request.get(pipeline_server + "api/servers").json()["extractSince"] == since
        sync_api.expect(page.locator("#trialSince")).to_have_value("2026-11-30T06:30")   # the same wall time back
        with page.expect_response("**/api/trial"):
            page.click('[data-act="trial"][data-val="off"]')
        assert page.request.get(pipeline_server + "api/servers").json()["extractSince"] is None
        assert page.locator("#trialSince").count() == 0
        browser.close()
    assert not errors, errors


@pytest.mark.ui
def test_starting_the_chat_model_asks_which_articles_runs_read(pipeline_server):
    """With systemd (stood in for here): the start dialog's "New articles only" sets the limit before the server
    starts; the tile chooses CPU or GPU and shows its log; "Chat server" is offered."""
    import copy

    seen: list[str] = []
    real = {}

    def board(route):
        d = copy.deepcopy(real["d"])
        d.update(managed=True, gpu=True)
        for s in d["services"]:
            s["unit"] = {"name": f"gz-{s['id']}", "loaded": True, "active": "active", "pid": 1, "memory": None, "restarts": None, "since_s": 1}
            s["actions"] = ["restart"] if s["id"] == "app" else ["restart", "stop"]
            if s["id"] == "chat":
                s["health"] = {"ok": False, "state": "down", "error": None}
                s["unit"]["active"] = "inactive"
                s["actions"], s["profile"] = ["start"], "cpu"
        route.fulfill(json=d)

    def record(route):
        seen.append(f"{route.request.method} {route.request.url.split('/api/')[1]}")
        if "/log" in route.request.url:
            route.fulfill(json={"service": "chat", "lines": ["main: model loaded", "srv  update_slots: all slots are idle"]})
        elif "/profile" in route.request.url:
            route.fulfill(json={"service": "chat", "profile": "gpu", "result": "saved"})
        else:
            route.fulfill(json={"service": "chat", "action": "start", "result": "started"})

    def trial(route):
        seen.append("PUT trial")
        route.continue_()

    with sync_api.sync_playwright() as p:
        browser, page, errors = open_page(p, pipeline_server)
        page.request.put(pipeline_server + "api/settings", data={"developerTools": True})
        page.request.put(pipeline_server + "api/trial", data={"since": None})
        real["d"] = page.request.get(pipeline_server + "api/servers").json()
        page.route("**/api/servers", board)
        page.route("**/api/servers/chat/*", record)
        page.route("**/api/trial", trial)
        page.goto(pipeline_server + "#settings/model")
        page.reload()
        page.wait_for_selector('[data-act="set"][data-k="provider"]')
        if page.locator('[data-act="set"][data-k="provider"][data-val="local"][aria-pressed="false"]').count():
            page.click('[data-act="set"][data-k="provider"][data-val="local"]')
        settings_at(page, "servers")
        sync_api.expect(page.locator('[data-act="set"][data-k="chatServer"]')).to_have_count(2)
        page.click('#mdPage [data-act="srvprof"][data-s="chat"][data-p="gpu"]')    # stopped: saved for next time
        sync_api.expect(page.locator(".toast", has_text="on the GPU next time")).to_have_count(1)
        page.click('#mdPage [data-act="srvlog"][data-s="chat"]')
        sync_api.expect(page.locator("#srvLog-chat")).to_contain_text("all slots are idle")
        page.click('#mdPage [data-act="srv"][data-s="chat"][data-a="start"]')
        sync_api.expect(page.locator("#modal")).to_contain_text("Catch up on the inbox")
        page.click('[data-act="srvnew"]')
        page.wait_for_timeout(300)
        assert [s for s in seen if "log" not in s] == ["PUT servers/chat/profile", "PUT trial", "POST servers/chat/start"], seen
        browser.close()
    assert not errors, errors


@pytest.mark.ui
def test_model_files_show_what_each_file_measured_on_this_machine(pipeline_server, pipeline_db, cfg):
    """One row per file, a column per measure with the best marked, taken from the runs' own calls (no benchmark file);
    a file that has not run yet has dashes. The numbers are for developer tools."""
    from pathlib import Path

    from gz import repo
    from gz.modelfiles import TESTED
    link = Path(cfg.chat.model)
    for name, arch in ((TESTED["chat"], "qwen35"), ("Other-3B-Q8_0.gguf", "llama"), ("Unused-1B-Q8_0.gguf", "llama")):
        (link.parent / "chat").mkdir(parents=True, exist_ok=True)
        (link.parent / "chat" / name).write_bytes(gguf(arch))
    link.symlink_to(f"chat/{TESTED['chat']}")
    with pipeline_db.tx() as c:
        for file, prompt_ms, gen_ms, tokens, proposed, verified in ((TESTED["chat"], 20000, 3700, 150, 5, 4),
                                                                   ("Other-3B-Q8_0.gguf", 12000, 7700, 400, 5, 4)):
            for _ in range(2):
                repo.llm_call(c, run_id=None, kind="extract", model="m", file=file, profile="cpu", reasoning=0, items=1,
                              prompt_ms=prompt_ms, gen_ms=gen_ms, completion_tokens=tokens, ok=1, proposed=proposed,
                              verified=verified, peak_mb=4200 if file == TESTED["chat"] else 2250, anon_mb=900)
    with sync_api.sync_playwright() as p:
        browser, page, errors = open_page(p, pipeline_server)
        page.goto(pipeline_server + "#settings/models")
        sync_api.expect(page.locator("#mdlFiles-chat .mf-table thead th")).to_have_text(["Model", "Actions"])
        assert page.locator(".mf-line, .mf-bench-note").count() == 0
        page.request.put(pipeline_server + "api/settings", data={"developerTools": True})
        page.reload()
        sync_api.expect(page.locator("#mdlFiles-chat .mf-table thead th")).to_have_text(["Model", "Verified", "Time", "Facts", "Speed", "Memory", "Actions"])
        row = lambda n: page.locator("#mdlFiles-chat .mf-file", has_text=n).locator(".mf-num")  # noqa: E731
        assert row("Qwen").all_inner_texts() == ["80%", "23.7 s", "4.0", "41 /s", "4.1 GB"]
        assert row("Other-3B").all_inner_texts() == ["80%", "19.7 s", "4.0", "52 /s", "2.2 GB"]
        assert row("Unused").all_inner_texts() == ["–", "–", "–", "–", "–"]
        best = lambda n: [c.get_attribute("class").endswith("best") for c in row(n).all()]  # noqa: E731
        assert best("Qwen") == [True, False, True, False, False] and best("Other-3B") == [True, True, True, True, True]
        assert "not the model file" in row("Other-3B").last.get_attribute("title")
        assert "CPU" in page.locator("#mdlFiles-chat .mf-file", has_text="Other-3B").inner_text()
        assert page.locator(".mf-bench-note").count() == 0
        assert "No grouping model files yet" in page.locator("#mdlFiles-embed").inner_text()
        open_view(page, "pipeline")
        assert page.locator("#view").inner_text().count("Model benchmark") == 0
        browser.close()
    assert not errors, errors


@pytest.mark.ui
def test_refresh_all_shows_the_count_before_posting(pipeline_server):
    from urllib.parse import parse_qs, urlsplit

    with sync_api.sync_playwright() as p:
        browser, page, errors = open_page(p, pipeline_server)
        open_view(page, "digest")
        page.evaluate("""async () => {
            const { st } = await import('/js/state.js');
            const { renderView } = await import('/js/render/chrome.js');
            const { shownStories } = await import('/js/render/digest.js');
            const s = shownStories().find(s => s.facts);
            st.sel = s.id;
            s.facts.checked = true;
            s.arts = [...s.arts, ...Array(31).fill(s.arts[0])];
            renderView();
        }""")
        derived = page.request.get(pipeline_server + "api/derived").json()
        requests = []

        def refresh(route):
            method = route.request.method
            requests.append((method, parse_qs(urlsplit(route.request.url).query)))
            route.fulfill(json={"pages": 32} if method == "GET" else {
                **derived, "refresh": {"tried": 32, "changed": 0, "failed": 0, "read": False},
            })

        page.route("**/api/stories/*/refresh?**", refresh)
        action = page.get_by_role("button", name="Refresh all articles")
        action.click()
        sync_api.expect(page.locator("#refresh-all-count")).to_contain_text("32 article pages")
        assert [method for method, _ in requests] == ["GET"]
        page.get_by_role("button", name="Cancel").click()
        action.click()
        page.locator('[data-act="refresh-all-go"]').click()
        sync_api.expect(page.locator("#toast")).to_contain_text("32 articles downloaded again")
        assert [method for method, _ in requests] == ["GET", "GET", "POST"]
        assert requests[-1][1] == {**requests[-2][1], "all_articles": ["true"], "expected_pages": ["32"]}
        browser.close()
    assert not errors, errors


@pytest.mark.ui
def test_copies_kept_takes_any_whole_number_from_1_to_365(pipeline_server, tmp_path):
    """Settings → Data → Backups: the presets, and a box of the user's own for any other count."""
    with sync_api.sync_playwright() as p:
        browser, page, errors = open_page(p, pipeline_server)
        page.request.put(pipeline_server + "api/settings", data={"backupDir": str(tmp_path / "copies")})   # not the real data/backups
        page.goto(pipeline_server + "#settings/backups")
        box = page.locator(".bk-keep")
        sync_api.expect(box).to_be_visible()
        sync_api.expect(page.locator('[data-k="backupKeep"][aria-pressed="true"]')).to_have_text("7")
        assert box.input_value() == ""                                    # a preset is in use: the box is empty
        with page.expect_response(lambda r: r.request.method == "PUT" and "api/settings" in r.url):
            box.fill("21")
            box.press("Enter")
        assert page.request.get(pipeline_server + "api/settings").json()["backupKeep"] == 21
        page.reload()
        sync_api.expect(page.locator(".bk-keep")).to_have_value("21")
        sync_api.expect(page.locator('[data-k="backupKeep"][aria-pressed="true"]')).to_have_count(0)
        page.locator(".bk-keep").fill("0")                                # out of range: put back, not sent
        page.locator(".bk-keep").press("Enter")
        sync_api.expect(page.locator(".bk-keep")).to_have_value("21")
        page.locator('[data-k="backupKeep"][data-val="30"]').click()      # a preset again
        sync_api.expect(page.locator(".bk-keep")).to_have_value("")
        assert page.locator(".bk-prune").count() == 0                     # no copies yet: nothing to delete
        for _ in range(3):
            page.request.post(pipeline_server + "api/backups")
        page.locator(".bk-keep").fill("1")                                # fewer than are in the folder
        page.locator(".bk-keep").press("Enter")
        sync_api.expect(page.locator(".bk-prune")).to_contain_text("The next backup deletes the 3 oldest checked copies")
        page.locator(".bk-keep").fill("3")                                # as many as there are: nothing to delete
        page.locator(".bk-keep").press("Enter")
        sync_api.expect(page.locator(".bk-prune")).to_have_count(0)
        browser.close()
    assert not errors, errors


@pytest.fixture
def fake_github(tmp_path, monkeypatch):
    """A made-up GitHub and a folder of the test's own for the llama.cpp builds. It must be in place before the server
    starts (the app makes its LlamaBuilds then), so a test lists it before its server."""
    import httpx
    from llamafix import archive, github

    from gz import llamabuilds
    monkeypatch.setattr(llamabuilds, "ROOT", tmp_path)
    transport = github({13559: archive(13559)})
    monkeypatch.setattr(llamabuilds.LlamaBuilds, "_client", lambda self: httpx.AsyncClient(transport=transport, follow_redirects=True))
    return tmp_path


@pytest.mark.ui
def test_llama_build_card_finds_installs_switches_and_removes_a_build(fake_github, pipeline_server):
    """Settings → Model → llama.cpp build, against a made-up GitHub and a folder of the test's own: look for newer
    builds, install one (progress, checksum), and use it (confirmation)."""
    tmp_path = fake_github
    with sync_api.sync_playwright() as p:
        browser, page, errors = open_page(p, pipeline_server)
        page.goto(pipeline_server + "#settings/models")
        sync_api.expect(page.locator("#mdPage")).to_contain_text("Running")   # Settings draws itself again once the servers answer
        card = page.locator("#llamaCard")
        sync_api.expect(card).to_contain_text("No CPU build here yet")
        sync_api.expect(card).to_contain_text("Newer builds haven't been tested with your models")
        card.locator('[data-act="llalook"]').click()
        sync_api.expect(card.locator(".mf-row", has_text="b13559")).to_contain_text(re.compile(r"Newest.*\d:\d\d.*MB", re.S))
        card.locator('[data-act="llaget"][data-b="b13559"]').click()
        row = card.locator("ul.mf-list").first.locator(".mf-row", has_text="b13559")
        sync_api.expect(row).to_contain_text("Installed from GitHub", timeout=10000)
        row.locator('[data-act="llause"]').click()
        sync_api.expect(page.locator("#modal")).to_contain_text("Use b13559 on the CPU?")
        with page.expect_response("**/api/llama/cpu"):
            page.click('[data-act="llausego"]')
        sync_api.expect(row).to_have_class("mf-row is-active")
        sync_api.expect(card).to_contain_text("CPU uses b13559")
        assert (tmp_path / "data" / "run" / "llama.cpu").read_text().strip() == "b13559-cpu"
        # which model is running on this side is said while its server answers, and not after
        said = page.evaluate("""async () => {
          const { st } = await import("/js/state.js"), { paintRunning } = await import("/js/render/builds.js");
          return [true, false].map(ok => {
            st.servers = { ...st.servers, services: [{ id: "embed", profile: "cpu", health: { ok } }] };
            paintRunning();
            return document.querySelector("#llamaRun").textContent;
          });
        }""")
        assert said == ["Running now: grouping model", ""]
        page.screenshot(path=str(tmp_path / "llama-card.png"))
        # a build in use can't be removed from the page: there is no remove button on its row
        assert row.locator('[data-act="lladel"]').count() == 0
        card.locator('[data-act="llaside"][data-p="gpu"]').click()
        card.get_by_role("button", name="Vulkan").click()
        card.locator('[data-act="llaget"][data-b="b13559"]').click()
        gpu = card.locator(".mf-row", has_text="Vulkan")
        sync_api.expect(gpu).to_contain_text("Installed from GitHub", timeout=10000)
        assert (tmp_path / ".local/llama-builds/b13559-gpu-vulkan/llama-server").is_file()
        card.get_by_role("button", name="CUDA").click()
        sync_api.expect(card.locator('[data-act="llaget"][data-b="b13559"]')).to_be_visible()
        assert not errors, errors
        browser.close()
