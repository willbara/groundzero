"""A group of articles is listed as a story only once enough independent sources report it (a setting; 5 unless
changed). The demo fixture sets 2, which its stories were built around."""
from __future__ import annotations

import pytest
from conftest import offline_resolver, serve_app
from fastapi.testclient import TestClient

from gz import repo, settings
from gz.api.state import snapshot
from gz.db import Database
from gz.export import digest_html
from gz.server import create_app


def listed(db, minimum: int) -> set[str]:
    return {s.id for s in snapshot(db.conn).result.stories.values() if s.indep >= minimum}


def test_five_unless_changed(cfg, empty_db: Database):
    new = settings.load(empty_db.conn)
    assert new["minSources"] == 5 and new["cutoff"] == 5  # facts too are extracted from five sources up
    with TestClient(create_app(cfg, empty_db, resolver=offline_resolver)) as client:
        assert client.get("/api/state").json()["settings"]["minSources"] == 5
        for bad in (1, 11, "5", True):
            assert client.put("/api/settings", json={"minSources": bad}).status_code == 422, bad
        assert client.put("/api/settings", json={"minSources": 3}).json()["minSources"] == 3


def test_ranking_and_export_follow_it(cfg, seeded_db):
    two, five = listed(seeded_db, 2), listed(seeded_db, 5)
    assert len(two) > len(five) > 0
    for minimum, want in ((2, two), (5, five)):
        with seeded_db.tx() as c:
            settings.save(c, {"minSources": minimum})
        result = snapshot(seeded_db.conn).result
        assert {s.id for s in result.ranked()} == want and result.min_sources == minimum
        html = digest_html(seeded_db.conn, cfg)
        assert html.count("<h2>") == len(want) and f"reported by {minimum} or more independent outlets" in html


@pytest.mark.ui
def test_every_list_of_stories_follows_it(cfg, seeded_db):
    sync_api = pytest.importorskip("playwright.sync_api")
    from shots import new_page

    with seeded_db.tx() as c:
        settings.save(c, {"minSources": 5})
    five, three = listed(seeded_db, 5), listed(seeded_db, 3)
    result = snapshot(seeded_db.conn).result
    smaller = next(s for s in result.stories.values() if 2 <= s.indep < 5)  # more than one source, not enough
    server = serve_app(create_app(cfg, seeded_db, resolver=offline_resolver))
    url = next(server)
    try:
        with sync_api.sync_playwright() as p:
            browser = p.chromium.launch()
            _, page = new_page(browser, (url,))
            errors: list[str] = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(url)
            page.wait_for_selector(".ov-sec")
            ids = lambda sel: set(page.eval_on_selector_all(sel, "els => els.map(e => e.dataset.id)"))  # noqa: E731
            view = lambda v: page.click(f'[data-act="view"][data-v="{v}"]')  # noqa: E731

            assert ids(".ov-lead, .ov-open") == five
            view("digest")
            assert ids(".s-card") == five
            view("coverage")
            shown = ids(".cv-story")  # one folder at a time: every folder's tab together
            for tab in page.locator('[data-act="cgfolder"]').all():
                tab.click()
                shown |= ids(".cv-story")
            assert shown == five
            assert page.locator('[data-coverage="coverageMinSources"] option:checked').inner_text() == "App default (5)"

            # search lists only those as stories; a smaller group's headlines are still found, and open
            page.keyboard.press("Control+k")
            page.fill("#palIn", smaller.title)
            kinds = page.locator("#palList .pal-item .k").all_inner_texts()
            assert "headline" in [k.lower() for k in kinds] and "story" not in [k.lower() for k in kinds]
            page.locator("#palList .pal-item").first.click()
            top = page.inner_text(".r-eyebrow").lower()
            assert "under 5 sources" in top and "#" not in top and page.inner_text(".r-title") == smaller.title

            # the setting applies without reloading, and is kept
            page.click('[data-act="view"][data-v="settings"]')
            page.click('[data-act="settab"][data-val="clustering"]')
            with page.expect_response(lambda r: r.url.endswith("/api/settings") and r.request.method == "PUT"):
                page.locator('input[data-set="minSources"]').fill("3")
                page.clock.run_for(1000)
            assert page.inner_text('[data-out="minSources"]') == "3+"
            view("digest")
            assert ids(".s-card") == three
            view("overview")
            assert ids(".ov-lead, .ov-open") == three
            for other in ("blind", "headlines", "saved", "sources", "pipeline"):
                view(other)
            browser.close()
    finally:
        next(server, None)
    assert not errors, errors
    assert settings.load(seeded_db.conn)["minSources"] == 3 and repo.settings_get(seeded_db.conn)["minSources"] == 3
