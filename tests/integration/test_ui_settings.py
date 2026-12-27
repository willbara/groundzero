"""Settings: what asks first, the tiles, the pages of their own, and finding a setting wherever it is."""
from __future__ import annotations

import pytest

sync_api = pytest.importorskip("playwright.sync_api")
from shots import new_page  # noqa: E402
from ui_nav import open_view, settings_at  # noqa: E402

expect = sync_api.expect


@pytest.fixture
def page(pipeline_server):
    """Settings on the made-up stand-in, its servers answered (it draws itself again when they do)."""
    with sync_api.sync_playwright() as p:
        browser = p.chromium.launch()
        _, page = new_page(browser, (pipeline_server,))
        page.set_viewport_size({"width": 1440, "height": 900})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.base = pipeline_server
        page.goto(pipeline_server)
        page.wait_for_selector(".ov-sec")
        yield page
        browser.close()
    assert not errors, errors


def change(page, **settings) -> None:
    assert page.request.put(page.base + "api/settings", data=settings).ok
    page.reload()
    page.wait_for_selector(".ov-sec, .sp, .sp-subpage")


def saved(page) -> dict:
    return page.request.get(page.base + "api/settings").json()


def ready(page) -> None:
    open_view(page, "settings")
    expect(page.locator("#mdTiles")).not_to_contain_text("…")


@pytest.mark.ui
def test_reset_asks_first_and_keeps_what_the_reader_made(page):
    change(page, theme="light", cap=4, provider="off", mute=["GTA"], alerts=["Fed"], folderTones={"news": "rose"})
    ready(page)
    page.click('[data-act="reset"]')
    modal = page.locator("#modal")
    expect(modal).to_contain_text("Stories per run")
    expect(modal).to_contain_text("The model stays off")
    assert "Model to use" not in modal.inner_text() and "Muted words" not in modal.inner_text()
    modal.get_by_text("Cancel").click()
    assert saved(page)["cap"] == 4
    page.click('[data-act="reset"]')
    with page.expect_response("**/api/settings/reset"):
        page.click('[data-act="resetgo"]')
    now = saved(page)
    assert now["theme"] == "dark" and now["cap"] == 10
    assert now["provider"] == "off" and now["mute"] == ["GTA"] and now["alerts"] == ["Fed"] and now["folderTones"] == {"news": "rose"}


@pytest.mark.ui
def test_reset_only_changes_the_settings_listed_in_the_dialog(page):
    change(page, theme="light", provider="local", backupKeep=7)
    ready(page)
    page.click('[data-act="reset"]')
    assert page.request.put(page.base + "api/settings", data={"provider": "off", "backupKeep": 10}).ok
    with page.expect_response("**/api/settings/reset") as response:
        page.click('[data-act="resetgo"]')
    assert response.value.ok
    now = saved(page)
    assert now["theme"] == "dark" and now["provider"] == "off" and now["backupKeep"] == 10


def test_stale_reset_changes_nothing(pipeline_client):
    assert pipeline_client.put("/api/settings", json={"theme": "light", "backupKeep": 12}).is_success
    result = pipeline_client.post("/api/settings/reset", json={"theme": "light", "backupKeep": 10})
    assert result.status_code == 409
    now = pipeline_client.get("/api/settings").json()
    assert now["theme"] == "light" and now["backupKeep"] == 12


@pytest.mark.ui
def test_deleting_old_articles_says_how_many_go_and_waits_for_a_yes(page, pipeline_db):
    ready(page)
    n = page.request.get(page.base + "api/storage/old?days=14").json()["articles"]
    page.click('[data-k="deleteAfter"][data-val="14"]')
    expect(page.locator("#delCount")).to_contain_text(f"{n} article" if n else "Nothing is that old yet")
    page.locator("#modal").get_by_text("Cancel").click()
    assert saved(page)["deleteAfter"] == 0
    page.click('[data-k="deleteAfter"][data-val="14"]')
    with page.expect_response(lambda r: r.url.endswith("/api/settings") and r.request.method == "PUT"):
        page.click("#delGo")
        page.clock.run_for(500)
    assert saved(page)["deleteAfter"] == 14
    page.click('[data-k="deleteAfter"][data-val="90"]')  # keeps more than before: nothing to ask
    assert not page.locator("#modal").is_visible()
    expect(page.locator('[data-k="deleteAfter"][data-val="90"]')).to_have_attribute("aria-pressed", "true")


@pytest.mark.ui
def test_a_canceled_deletion_preview_cannot_change_the_next_count(page):
    ready(page)
    page.evaluate("""() => {
        const original = window.fetch;
        window.fetch = (url, ...args) => {
            if (url === "/api/storage/old?days=90") return new Promise(resolve => {
                window.finishOld = () => resolve(Response.json({ days: 90, articles: 2 }));
            });
            if (url === "/api/storage/old?days=14") return Promise.resolve(Response.json({ days: 14, articles: 100 }));
            if (url === "/api/storage/old?days=30") return Promise.reject(new Error("offline"));
            return original(url, ...args);
        };
    }""")
    page.click('[data-k="deleteAfter"][data-val="90"]')
    expect(page.locator("#delGo")).to_be_disabled()
    page.locator("#modal").get_by_text("Cancel").click()
    page.click('[data-k="deleteAfter"][data-val="14"]')
    expect(page.locator("#delGo")).to_have_text("Delete 100 articles")
    page.evaluate("window.finishOld()")
    expect(page.locator("#delCount")).to_contain_text("100 articles")
    expect(page.locator("#delGo")).to_have_text("Delete 100 articles")
    page.locator("#modal").get_by_text("Cancel").click()
    page.click('[data-k="deleteAfter"][data-val="30"]')
    expect(page.locator("#delCount")).to_contain_text("Could not count")
    expect(page.locator("#delGo")).to_be_disabled()
    assert saved(page)["deleteAfter"] == 0


def test_the_count_for_an_age_is_checked_and_answered(pipeline_client):
    assert pipeline_client.get("/api/storage/old?days=3650").json() == {"days": 3650, "articles": 0}
    assert pipeline_client.get("/api/storage/old?days=0").status_code == 422


@pytest.mark.ui
def test_three_sections_open_with_four_tiles_that_follow_the_settings(page):
    ready(page)
    assert page.locator(".sp-sec:has(.sp-tiles)").evaluate_all("s => s.map(x => [x.dataset.sec, x.querySelectorAll('.kpi').length])") == [
        ["sources", 4], ["model", 4], ["data", 4]]
    reads = page.locator("#mdTiles .kpi", has_text="Next run reads").locator("b")
    before = reads.inner_text()
    page.locator('input[data-set="cap"]').press("Home")  # one story a run
    expect(reads).to_have_text("1 story")
    assert before != "1 story"


@pytest.mark.ui
def test_with_the_model_off_its_settings_fold_and_a_search_still_finds_them(page):
    change(page, provider="off")
    ready(page)
    cap = page.locator('input[data-set="cap"]')
    expect(cap).to_be_hidden()
    expect(page.locator("#mdTiles .kpi").first).to_contain_text("Off")
    page.fill("#setSearch", "stories per run")
    expect(cap).to_be_visible()
    page.fill("#setSearch", "")
    page.click('[data-act="setoff"]')
    expect(cap).to_be_visible()


@pytest.mark.ui
@pytest.mark.parametrize(("words", "row", "place"), [("checksum", "Copies and their checksums", "Backups"), ("gguf", "Chat model files", "Manage models"),
                                                    ("llama", "llama.cpp build", "Manage models"), ("backup folder", "Backup folder", "Backups")])
def test_a_search_finds_what_is_on_another_page_and_opens_it(page, words, row, place):
    ready(page)
    page.fill("#setSearch", words)
    page.locator("#setFound").get_by_text(row, exact=True).click()
    expect(page.locator(".sp-title")).to_have_text(place)
    page.click(".sp-crumb button")  # back to the search as it was
    expect(page.locator("#setSearch")).to_have_value(words)


@pytest.mark.ui
def test_a_search_for_reasoning_leads_to_developer_tools_until_they_are_on(page):
    ready(page)
    page.fill("#setSearch", "reasoning")
    expect(page.get_by_role("switch", name="Developer tools")).to_be_visible()
    expect(page.locator("#setFound")).to_be_hidden()
    page.get_by_role("switch", name="Developer tools").click()
    expect(page.locator("#setFound")).to_contain_text("Reasoning")
    page.fill("#setSearch", "zzz")
    expect(page.locator(".sp-none")).to_be_visible()


@pytest.mark.ui
@pytest.mark.parametrize(("address", "title", "at"), [("servers", "Manage models", None), ("diagnostics", "Manage models", None),
                                                     ("llama", "Manage models", "#set-engine"), ("backups", "Backups", None)])
def test_earlier_addresses_still_land(page, address, title, at):
    page.goto(page.base + f"#settings/{address}")
    expect(page.locator(".sp-title")).to_have_text(title)
    if at:
        expect(page.locator(at)).to_be_in_viewport()


@pytest.mark.ui
def test_a_picker_stands_in_for_the_section_list_on_smaller_screens(page):
    page.set_viewport_size({"width": 390, "height": 844})
    ready(page)
    assert page.locator(".sp-toc").is_hidden()
    page.select_option("#setJump", "data")
    expect(page.locator("#set-data h2")).to_be_in_viewport()
    expect(page.locator("#setSearch")).to_be_in_viewport()  # the search stays in view
    settings_at(page, "stories")
    expect(page.locator("#setJump")).to_have_value("stories")


@pytest.mark.ui
def test_a_file_chosen_while_the_page_redraws_is_kept(page, tmp_path):
    page.on("filechooser", lambda _: None)  # listening takes a moment to start, so well before the press
    ready(page)
    file = tmp_path / "export.json"
    file.write_text("{}")
    page.get_by_role("button", name="Choose file").last.focus()
    with page.expect_file_chooser() as chooser:
        page.keyboard.press("Enter")
    page.click("#setAdv")
    page.evaluate("import('/js/render/chrome.js').then(m => m.renderAll(true))")
    chooser.value.set_files(str(file))
    expect(page.locator("#toast")).to_contain_text("a Groundzero export")


@pytest.mark.ui
def test_the_keyboard_keeps_its_place_when_the_servers_answer(page):
    held = []
    page.route("**/api/servers", lambda r: held.append(r))
    open_view(page, "settings")
    font = page.locator('[data-act="set"][data-k="readFont"][data-val="mono"]')
    font.evaluate("b => { b.old = true; b.focus({ preventScroll: true }); }")
    expect(page.locator("#mdTiles")).to_contain_text("…")
    held.pop(0).continue_()
    expect(page.locator("#mdTiles")).not_to_contain_text("…")
    assert not font.evaluate("b => !!b.old")  # drawn again
    expect(font).to_be_focused()
