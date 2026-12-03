"""The address bar holds where the reader is: a refresh comes back to the same view, scope and Settings tab, and
Back and Forward step through the views visited in the app rather than leaving it."""
from __future__ import annotations

from urllib.parse import urlparse

import pytest


@pytest.mark.ui
def test_refresh_and_back_keep_the_view_scope_and_settings_tab(pipeline_server):
    sync_api = pytest.importorskip("playwright.sync_api")
    from shots import new_page

    with sync_api.sync_playwright() as p:
        browser = p.chromium.launch()
        _, page = new_page(browser, (pipeline_server,))
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.add_init_script("try { localStorage.clear(); } catch {}")
        page.goto(pipeline_server)
        page.wait_for_selector(".ov-sec")

        def fragment() -> str:
            return urlparse(page.url).fragment

        def view_part() -> str:  # the view and any Settings tab, without the query
            return fragment().split("?")[0]

        def heading(text: str):
            page.wait_for_function("(t) => document.querySelector('#top h1')?.textContent === t", arg=text)

        def scoped_to_a_folder() -> bool:
            return page.locator(".tree .row.folder.active").count() == 1

        assert view_part() == "overview"

        page.click('[data-act="view"][data-v="digest"]')
        heading("Daily digest")
        assert view_part() == "digest"

        page.locator('.tree [data-act="scope"][data-scope^="folder:"]').first.click()
        assert "scope=folder" in fragment()
        before = fragment()

        page.reload()
        page.wait_for_selector("#dList")
        heading("Daily digest")
        assert fragment() == before and scoped_to_a_folder()

        page.click('[data-act="view"][data-v="settings"]')
        heading("Settings")
        page.click('[data-act="settab"][data-val="folders"]')
        assert view_part() == "settings/folders"

        page.go_back()
        heading("Settings")
        assert view_part() == "settings/appearance"  # Settings opens on its first tab

        page.go_back()
        heading("Daily digest")
        assert scoped_to_a_folder()

        page.go_back()
        heading("Overview")

        page.go_forward()
        heading("Daily digest")

        page.click('[data-act="view"][data-v="settings"]')
        page.click('[data-act="settab"][data-val="folders"]')
        page.reload()
        heading("Settings")
        assert page.get_attribute("#settab-folders", "aria-selected") == "true"

        # an address naming things that no longer exist opens the view it names, without the scope
        page.evaluate("history.replaceState(null, '', '#digest?scope=folder:nope&story=nope')")
        page.reload()
        page.wait_for_selector("#dList")
        heading("Daily digest")
        assert not scoped_to_a_folder()

        browser.close()
    assert errors == []
