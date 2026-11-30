"""Headlines draws about 100 articles and adds the next 100 near the bottom. Search and filters cover them all."""
from __future__ import annotations

import pytest

sync_api = pytest.importorskip("playwright.sync_api")
from shots import new_page  # noqa: E402

IDS = "() => [...document.querySelectorAll('#hlResults [data-act=\"bookmark\"]')].map(b => b.dataset.a)"


def to_bottom(page) -> None:
    page.evaluate("() => { const v = document.querySelector('#view'); v.scrollTop = v.scrollHeight; }")


@pytest.mark.ui
@pytest.mark.parametrize("group", ["story", "feed", "hour"])
def test_headlines_load_as_you_scroll(live_server, seeded_db, group):
    with sync_api.sync_playwright() as p:
        browser = p.chromium.launch()
        ctx, page = new_page(browser, (live_server,))
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(live_server)
        page.click('[data-act="view"][data-v="headlines"]')
        page.click(f'[data-act="hlgroup"][data-val="{group}"]')
        first = page.evaluate(IDS)
        total = page.evaluate("async () => (await import('/js/state.js')).articles.length")  # up to the frozen clock
        assert len(first) == 100 < total
        to_bottom(page)
        page.wait_for_function(f"({IDS})().length > 100")
        every = page.evaluate(IDS)
        assert every[:100] == first  # added below, nothing redrawn out of order
        assert len(every) == len(set(every)) == total
        keys = page.locator(".hl-group").evaluate_all("els => els.map(e => e.dataset.g)")
        assert len(keys) == len(set(keys))  # a group cut by the 100th row is continued, not repeated
        # a group's header counts all its articles, loaded or not
        assert all(page.evaluate("""() => [...document.querySelectorAll('.hl-group')]
            .map(g => parseInt(g.querySelector('header .n').textContent) === g.querySelectorAll('.hl-row').length)"""))
        # a redraw (a bookmark elsewhere, a finished run) keeps what was loaded
        page.evaluate("async () => (await import('/js/render/chrome.js')).renderView(true)")
        assert len(page.evaluate(IDS)) == total
        # a different filter starts again at 100
        page.click('[data-act="hlqual"][data-val="all"]')
        page.click('[data-act="view"][data-v="saved"]')
        page.click('[data-act="view"][data-v="headlines"]')
        assert len(page.evaluate(IDS)) == 100
        # search reaches an article that isn't drawn yet
        missing = next(i for i in every if i not in set(page.evaluate(IDS)))
        title = seeded_db.conn.execute("SELECT title FROM articles WHERE id=?", (int(missing),)).fetchone()[0]
        page.fill("#hlSearch", title)
        assert missing in page.evaluate(IDS)
        assert page.evaluate("() => document.activeElement.id") == "hlSearch"
        assert not errors, errors
        browser.close()


@pytest.mark.ui
def test_one_feeds_cards_load_as_you_scroll(live_server, seeded_db):
    with seeded_db.tx() as c:  # 120 more npr articles, all before the frozen clock
        old = c.execute("SELECT * FROM articles WHERE feed_id='npr' ORDER BY published_at LIMIT 1").fetchone()
        for n in range(120):
            row = {**dict(old), "id": 5000 + n, "url": f"https://example.test/more/{n}", "title": f"More item {n}"}
            row.update({k: f"{row[k]}-{n}" for k in ("guid", "url_canon", "uid") if row.get(k)})
            c.execute(f"INSERT INTO articles ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", list(row.values()))
            c.execute("INSERT INTO story_articles (story_id, article_id, joined_at) SELECT story_id, ?, joined_at "
                      "FROM story_articles WHERE article_id=?", (row["id"], old["id"]))
    with sync_api.sync_playwright() as p:
        browser = p.chromium.launch()
        ctx, page = new_page(browser, (live_server,))
        page.goto(live_server)
        page.click('[data-act="view"][data-v="headlines"]')
        page.click('.tree [data-act="scope"][data-scope="feed:npr"]')
        assert page.locator(".fcard").count() == 100
        total = page.evaluate("async () => (await import('/js/state.js')).articles.filter(a => a.f === 'npr').length")
        to_bottom(page)
        page.wait_for_function("document.querySelectorAll('.fcard').length > 100")
        assert page.locator(".fcard").count() == total and page.locator(".feed-cards").count() == 1
        browser.close()


@pytest.mark.ui
def test_headlines_and_sidebar_update_after_snapshot_refresh(live_server, seeded_db):
    with sync_api.sync_playwright() as p:
        browser = p.chromium.launch()
        _, page = new_page(browser, (live_server,))
        page.goto(live_server + "#headlines?scope=feed:npr")
        search = page.locator("#hlSearch")
        search.fill("Live cache refresh test")
        sync_api.expect(page.locator("#hlResults")).to_have_text("No headlines match.")
        count = page.locator('.tree [data-scope="feed:npr"] .ct')
        before = int(count.text_content())
        with seeded_db.tx() as c:
            old = c.execute("SELECT * FROM articles WHERE feed_id='npr' ORDER BY published_at LIMIT 1").fetchone()
            row = {**dict(old), "url": "https://example.test/refresh", "title": "Live cache refresh test"}
            del row["id"]
            row.update({k: f"{row[k]}-refresh" for k in ("guid", "url_canon", "uid") if row.get(k)})
            c.execute(f"INSERT INTO articles ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", list(row.values()))
        page.evaluate("async () => (await import('/js/live.js')).refresh()")
        sync_api.expect(page.locator("#hlResults .fcard .h")).to_have_text("Live cache refresh test")
        sync_api.expect(count).to_have_text(str(before + 1))
        browser.close()
