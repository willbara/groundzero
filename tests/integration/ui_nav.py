"""Getting around the page the way a reader does, at any width: the sidebar on a desktop, the bar along the
bottom on a phone (Compare, then its switch, for Coverage and Blindspots; More for the rest), and Settings,
one page of sections with sub-pages under some of them."""
from __future__ import annotations

# old names for places in Settings, as earlier addresses and tests had them
SECTION = {"extraction": "model", "fetcher": "sources", "clustering": "stories", "filters": "alerts", "mute": "alerts"}
SUBPAGE = {"folders", "muted", "matches", "grouping"}
PANEL = {"servers", "models", "backups", "diagnostics"}  # shown in full on the page, each under its section


def open_view(page, view: str) -> None:
    """Open a page by its button."""
    page.locator('[data-act="view"]:visible, #mbar .mbar-btn:visible').first.wait_for()  # drawn: the sidebar, or the bar on a phone
    btn = page.locator(f'[data-act="view"][data-v="{view}"]:visible')
    if not btn.count() and view in ("coverage", "blind"):
        page.locator("#mbar .mbar-btn").nth(2).click()
        btn = page.locator(f'[data-act="view"][data-v="{view}"]:visible')
    if not btn.count():
        page.click("#mbar .mbar-more summary")
        btn = page.locator(f'#mbar [data-act="view"][data-v="{view}"]:visible')
    btn.first.click()


def settings_at(page, place: str = "appearance", advanced: bool = False) -> None:
    """Open Settings at a section, scrolled to it, or at a sub-page; advanced also shows the advanced settings."""
    place = SECTION.get(place, place)
    if not page.locator(".sp, .sp-subpage").count():
        open_view(page, "settings")
    if page.locator(".sp-subpage").count():
        page.click(".sp-crumb [data-act=setsub]")
    if advanced and page.get_attribute("#setAdv", "aria-checked") != "true":
        page.click("#setAdv")
    if place in PANEL:
        page.wait_for_selector(f"#set-{place}")
        page.eval_on_selector(f"#set-{place}", "e => e.scrollIntoView()")  # one step: the page is drawn again as its data arrives
    elif place in SUBPAGE:
        page.click(f'[data-act="setsub"][data-val="{place}"]')
        page.wait_for_selector(".sp-subpage")
    elif page.locator(f'.sp-toc [data-val="{place}"]:visible').count():
        page.click(f'.sp-toc [data-val="{place}"]')
    else:
        page.wait_for_selector(f"#set-{place}")
        page.eval_on_selector(f"#set-{place}", "e => e.scrollIntoView()")  # one step: the page is drawn again as its data arrives


def choose(page, act: str, val: str) -> None:
    """Pick a choice, opening the menu that holds it first unless it is on show already."""
    item = f'[data-act="{act}"][data-val="{val}"]'
    if not page.locator(f"{item}:visible").count():
        page.locator(f"details.menu:has({item}) > summary:visible").first.click()
    page.locator(f"{item}:visible").first.click()
