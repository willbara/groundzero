"""Opening the app contacts no font or icon host: the fonts are files the app serves. The only requests that leave
are the article images, from the publishers."""
from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from gz import repo
from gz.models import Feed

WEB = Path(__file__).resolve().parents[2] / "web"
FAMILIES = ("Inter", "JetBrains Mono", "Source Serif 4")


def test_every_font_rule_has_its_file_and_a_licence(client):
    css = (WEB / "fonts" / "fonts.css").read_text()
    named = set(re.findall(r"url\(([^)]+)\)", css))
    assert named == {p.name for p in (WEB / "fonts").glob("*.woff2")}
    assert set(re.findall(r"font-family: '([^']+)'", css)) == set(FAMILIES)
    for family in FAMILIES:  # the Open Font License travels with the files
        licence = WEB / "fonts" / f"{family.lower().replace(' ', '-')}-OFL.txt"
        assert "SIL Open Font License" in licence.read_text(), licence.name
    r = client.get(f"/fonts/{sorted(named)[0]}")
    assert r.status_code == 200 and r.content[:4] == b"wOF2" and r.headers["content-type"] == "font/woff2"
    for name in ("index.html", "styles.css", "fonts/fonts.css"):
        assert not re.search(r"""(href=|src=|url\()\s*["']?(https?:)?//""", (WEB / name).read_text()), name


@pytest.mark.ui
def test_only_article_images_are_asked_of_other_hosts(live_server, seeded_db):
    sync_api = pytest.importorskip("playwright.sync_api")
    with seeded_db.tx() as c:  # a source with no bundled icon shows its initials; nobody is asked for one
        repo.upsert_feed(c, Feed(id="plain", folder="news", name="Plain Source", domain="no-icon.example",
                                 url="https://no-icon.example/rss"))
    outside, fonts = [], []
    with sync_api.sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()

        def handler(route):
            if route.request.url.startswith(live_server):
                return route.continue_()
            outside.append((route.request.resource_type, route.request.url))
            return route.abort()

        page.route("**/*", handler)
        page.on("response", lambda r: "/fonts/" in r.url and r.url.endswith(".woff2") and fonts.append(r.status))
        page.goto(live_server)
        page.wait_for_selector(".ov-sec")
        for view in ("digest", "blind", "coverage", "headlines", "saved", "pipeline", "settings", "sources"):
            page.click(f'[data-act="view"][data-v="{view}"]')
        page.wait_for_function("document.querySelector('[data-act=\"askremove\"][data-f=\"plain\"]')")
        loaded = page.evaluate("""async () => { await document.fonts.ready;
            return [...new Set([...document.fonts].filter(f => f.status === 'loaded').map(f => f.family.replace(/"/g, '')))]; }""")
        page.wait_for_function("[...document.querySelectorAll('.fav[data-mono=\"PS\"]')].some(e => e.textContent === 'PS')")
        browser.close()
    assert set(loaded) == set(FAMILIES) and fonts and set(fonts) == {200}, (loaded, fonts)
    assert {kind for kind, _ in outside} <= {"image"}, sorted({u for kind, u in outside if kind != "image"})
    # the hosts the page used to name for fonts and icons (a publisher's own image host may be Google's)
    hosts = {urlsplit(u).hostname for _, u in outside}
    assert not hosts & {"fonts.googleapis.com", "fonts.gstatic.com", "www.google.com"}, hosts
