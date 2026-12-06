"""Saved articles outlive the rolling window. The setting "Keep saved articles" (on by default) says whether
the Saved view still shows them; either way they stay in the database and the export."""
from __future__ import annotations

from datetime import timedelta

import pytest

from gz import repo
from gz.api.state import full_state
from gz.time import parse_iso, to_iso, utc_now

OLD, RECENT = 1, 2


def go_live(db) -> None:
    """Turn the fixture into a live database (real clock, rolling window), save two articles, age one past it."""
    with db.tx() as c:
        shift = utc_now() - parse_iso(repo.meta_get(c, "frozen_now"))
        for aid, at in c.execute("SELECT id, published_at FROM articles").fetchall():
            c.execute("UPDATE articles SET published_at=? WHERE id=?", (to_iso(parse_iso(at) + shift), aid))
        repo.meta_set(c, "frozen_now", None)
        c.execute("UPDATE articles SET published_at=? WHERE id=?", (to_iso(utc_now() - timedelta(days=10)), OLD))
        c.execute("UPDATE articles SET published_at=? WHERE id=?", (to_iso(utc_now() - timedelta(hours=1)), RECENT))
        for aid in (OLD, RECENT):
            repo.bookmark_set(c, aid, True)


def test_state_sends_saved_articles_older_than_the_window(pipeline_db, cfg):
    go_live(pipeline_db)
    with pipeline_db.tx() as c:
        state = full_state(c, cfg)
        title = repo.get_article(c, OLD).title
    sent = {a["id"] for a in state["articles"]}
    assert RECENT in sent and OLD not in sent  # the window itself is unchanged: no old article rejoins the digest
    marks = {b["id"]: b for b in state["bookmarks"]}
    assert marks[OLD]["article"]["h"] == title and marks[OLD]["article"]["id"] == OLD
    assert "article" not in marks[RECENT]  # already sent once
    assert state["settings"]["keepSaved"] is True


@pytest.mark.ui
def test_saved_view_and_the_keep_setting(pipeline_server, pipeline_db):
    sync_api = pytest.importorskip("playwright.sync_api")
    from shots import new_page

    go_live(pipeline_db)
    titles = {a: repo.get_article(pipeline_db.conn, a).title for a in (OLD, RECENT)}
    with sync_api.sync_playwright() as p:
        browser = p.chromium.launch()
        ctx, page = new_page(browser, (pipeline_server,))
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.add_init_script("try { localStorage.clear(); } catch {}")
        page.goto(pipeline_server)
        page.wait_for_selector(".ov-sec")
        badge = page.locator('[data-act="view"][data-v="saved"] .badge')

        def saved_titles():
            page.click('[data-act="view"][data-v="saved"]')
            return page.locator(".fcard .h").all_inner_texts()

        def flip():
            page.click('[data-act="view"][data-v="settings"]')
            page.click('[data-act="settab"][data-val="data"]')
            page.click('[data-act="toggle"][data-k="keepSaved"]')

        assert sorted(saved_titles()) == sorted(titles.values()) and badge.inner_text() == "2"
        flip()
        assert badge.inner_text() == "1"
        assert saved_titles() == [titles[RECENT]]
        flip()
        assert badge.inner_text() == "2"
        assert sorted(saved_titles()) == sorted(titles.values())
        # an old saved article can still be removed
        page.locator(".fcard", has_text=titles[OLD]).locator('[data-act="unsave"]').click()
        assert saved_titles() == [titles[RECENT]]
        page.clock.run_for(1000)  # let the delete and the settings save go out
        page.wait_for_timeout(500)
        browser.close()
    assert [r["article_id"] for r in repo.bookmarks(pipeline_db.conn)] == [RECENT]
    assert not errors, errors
