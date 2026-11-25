"""Removing a source removes what came from it: its articles, stories left empty, and saved facts that quote it.
An open page drops them too."""
from __future__ import annotations

import json

import pytest

from gz import repo
from gz.api.state import full_state
from gz.ingest import fetch as ingest_fetch
from gz.time import utc_now
from test_pipeline_cluster import STAGES, pipe, run  # noqa: F401 - pipe is a fixture


def counts(c, sql, *args) -> int:
    return c.execute(sql, args).fetchone()[0]


def pick_feed(c) -> str:
    """A fixture feed that has saved facts, shares stories with others, and has stories all to itself."""
    for (fid,) in c.execute("SELECT feed_id FROM facts GROUP BY feed_id ORDER BY COUNT(*) DESC"):
        alone = c.execute(
            "SELECT COUNT(*) FROM stories s WHERE NOT EXISTS (SELECT 1 FROM story_articles sa JOIN articles a "
            "ON a.id=sa.article_id WHERE sa.story_id=s.id AND a.feed_id != ?) AND EXISTS (SELECT 1 FROM story_articles sa "
            "JOIN articles a ON a.id=sa.article_id WHERE sa.story_id=s.id AND a.feed_id=?)", (fid, fid)).fetchone()[0]
        if alone:
            return fid
    raise AssertionError("fixture has no such feed")


def test_removing_a_feed_removes_what_came_from_it(client, seeded_db, cfg):
    c = seeded_db.conn
    fid = pick_feed(c)
    arts = [r[0] for r in c.execute("SELECT id FROM articles WHERE feed_id=?", (fid,))]
    marks = ",".join("?" * len(arts))
    touched = {r[0] for r in c.execute(f"SELECT story_id FROM story_articles WHERE article_id IN ({marks})", arts)}
    quoted = {r[0] for r in c.execute("SELECT story_id FROM facts WHERE feed_id=? OR instr(outlets, ?)",
                                      (fid, json.dumps(fid)))}
    untouched_facts = counts(c, f"SELECT COUNT(*) FROM facts WHERE story_id NOT IN ({','.join('?' * len(quoted))})", *quoted)
    with seeded_db.tx() as t:
        repo.bookmark_set(t, arts[0], True)
        t.execute("INSERT OR IGNORE INTO read_state(story_id, read_at) SELECT id, '2026-11-23T00:00:00Z' FROM stories")
        repo.meta_set(t, "paywall_hint", json.dumps([fid, "other"]))
    others = counts(c, "SELECT COUNT(*) FROM articles WHERE feed_id != ?", fid)

    r = client.delete(f"/api/feeds/{fid}")
    assert r.status_code == 200 and r.json()["articles"] == len(arts) > 0, r.text

    assert counts(c, "SELECT COUNT(*) FROM articles WHERE feed_id=?", fid) == 0
    assert counts(c, "SELECT COUNT(*) FROM articles") == others  # nobody else's articles
    for table in ("story_articles", "embeddings", "article_revisions", "bookmarks"):
        assert counts(c, f"SELECT COUNT(*) FROM {table} WHERE article_id IN ({marks})", *arts) == 0, table
    assert counts(c, "SELECT COUNT(*) FROM stories s WHERE NOT EXISTS (SELECT 1 FROM story_articles WHERE story_id=s.id)") == 0
    assert counts(c, "SELECT COUNT(*) FROM read_state WHERE story_id NOT IN (SELECT id FROM stories)") == 0
    assert counts(c, "SELECT COUNT(*) FROM facts WHERE feed_id=? OR instr(outlets, ?)", fid, json.dumps(fid)) == 0
    assert counts(c, "SELECT COUNT(*) FROM facts") == untouched_facts  # facts that never mention it stay
    assert json.loads(repo.meta_get(c, "paywall_hint")) == ["other"]
    for sid in touched:  # stories that go on: their time and folder come from what is left
        row = c.execute("SELECT last_at, folder_id FROM stories WHERE id=?", (sid,)).fetchone()
        if row is None:
            continue
        left = c.execute("SELECT a.published_at, f.folder_id FROM story_articles sa JOIN articles a ON a.id=sa.article_id "
                         "JOIN feeds f ON f.id=a.feed_id WHERE sa.story_id=?", (sid,)).fetchall()
        assert row["last_at"] == max(x[0] for x in left), sid
        assert row["folder_id"] in {x[1] for x in left}, sid

    with seeded_db.tx() as t:
        state = full_state(t, cfg)
    assert json.dumps(fid) not in json.dumps({k: state[k] for k in ("feeds", "articles", "derived", "stories", "bookmarks")})
    assert client.delete(f"/api/feeds/{fid}").status_code == 404


@pytest.mark.parametrize("error", ["", "HTTP 500"])
def test_a_fetch_that_finishes_after_its_feed_was_removed_is_dropped(seeded_db, error):
    """Otherwise the write fails and takes every other feed's new articles with it (one transaction)."""
    feed = repo.list_feeds(seeded_db.conn)[0]
    with seeded_db.tx() as t:
        repo.delete_feed(t, feed.id)
    res = ingest_fetch.FetchResult(feed_id=feed.id, status=500 if error else 200, error=error)
    with seeded_db.tx() as t:
        assert ingest_fetch.store_result(t, feed, res, utc_now()).new == []
    assert counts(seeded_db.conn, "SELECT COUNT(*) FROM feed_fetch_log WHERE feed_id=?", feed.id) == 0


def test_removing_a_feed_while_it_is_being_embedded_does_not_stop_the_run(pipe):
    client, emb, db = pipe
    run(client, ["ingest"])
    fid = db.conn.execute("SELECT feed_id FROM articles LIMIT 1").fetchone()[0]

    from gz.llm import client as llm_client
    original = llm_client.LlamaClient.embed

    async def remove_then_embed(self, *a, **kw):
        vecs = await original(self, *a, **kw)
        with db.tx() as t:
            if repo.get_feed(t, fid):
                repo.delete_feed(t, fid)
        return vecs

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(llm_client.LlamaClient, "embed", remove_then_embed)
        r = run(client, STAGES[1:])
    assert r["status"] == "ok", [ln["html"] for ln in r["log"]]
    left = counts(db.conn, "SELECT COUNT(*) FROM articles")
    assert left > 0 and counts(db.conn, "SELECT COUNT(*) FROM embeddings") == left
    assert counts(db.conn, "SELECT COUNT(*) FROM story_articles") == left


@pytest.mark.ui
def test_remove_button_asks_first_then_removes(live_server, seeded_db):
    sync_api = pytest.importorskip("playwright.sync_api")
    from shots import new_page

    fid = pick_feed(seeded_db.conn)
    name = repo.get_feed(seeded_db.conn, fid).name
    with sync_api.sync_playwright() as p:
        browser = p.chromium.launch()
        ctx, page = new_page(browser, (live_server,))
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.add_init_script("try { localStorage.clear(); } catch {}")
        page.goto(live_server)
        page.wait_for_selector(".ov-sec")
        page.click('[data-act="view"][data-v="sources"]')
        button = page.locator(f'[data-act="askremove"][data-f="{fid}"]')
        button.scroll_into_view_if_needed()
        scrolled = page.eval_on_selector("#view", "v => v.scrollTop")

        button.click()
        assert name in page.inner_text("#modal") and "saved" in page.inner_text("#modal")
        page.click('#modal .m-foot [data-act="close"]')  # cancel removes nothing
        assert repo.get_feed(seeded_db.conn, fid) is not None and button.count() == 1

        button.click()
        page.clock.resume()
        with page.expect_navigation(timeout=15000):
            page.click('#modal [data-act="removefeed"]')
        page.wait_for_selector("#toast:not([hidden])")
        assert name in page.inner_text("#toast") and "removed" in page.inner_text("#toast")
        assert page.locator('#view [data-act="askremove"]').count() > 0  # still on Sources
        assert page.locator(f'[data-act="askremove"][data-f="{fid}"]').count() == 0
        assert abs(page.eval_on_selector("#view", "v => v.scrollTop") - scrolled) < 200
        browser.close()
    assert repo.get_feed(seeded_db.conn, fid) is None
    assert not errors, errors


@pytest.mark.ui
def test_open_page_drops_a_removed_feed(live_server, seeded_db):
    sync_api = pytest.importorskip("playwright.sync_api")
    import httpx
    from shots import new_page

    fid = pick_feed(seeded_db.conn)
    with sync_api.sync_playwright() as p:
        browser = p.chromium.launch()
        ctx, page = new_page(browser, (live_server,))
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.add_init_script("try { localStorage.clear(); } catch {}")
        page.goto(live_server)
        page.wait_for_selector(".ov-sec")
        row = page.locator(f'[data-act="scope"][data-scope="feed:{fid}"]')
        page.click('[data-act="view"][data-v="digest"]')
        assert row.count() == 1
        page.clock.resume()
        page.wait_for_timeout(500)  # the live-updates connection
        with page.expect_navigation(timeout=15000):
            httpx.delete(f"{live_server}api/feeds/{fid}").raise_for_status()
        page.wait_for_selector("#dList")  # reloaded, on the view it was on
        for view in ("digest", "blind", "coverage", "headlines", "saved", "sources", "pipeline", "overview"):
            page.click(f'[data-act="view"][data-v="{view}"]')
        page.click('[data-act="view"][data-v="digest"]')
        assert row.count() == 0
        for card in page.locator('.s-card[data-act="story"]').all():
            card.click()
        browser.close()
    assert not errors, errors
