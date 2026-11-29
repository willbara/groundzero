"""The page's snapshot carries only the start of each article. Where the whole text is read (a one-source story,
"Show in article", comparing two outlets, a quoted sentence in its paragraph) the page fetches it. API answers
are compressed; the live-updates stream is not."""
from __future__ import annotations

import pytest

from gz.api.state import PREVIEW_CHARS

FILLER = "Officials described the sequence of events at some length. " * 40  # well past any preview


def lengthen(db, article_ids) -> dict[int, str]:
    """Give each article a long text ending in a sentence found nowhere else; returns that sentence per id."""
    tails = {a: f"The final sentence of item {a} mentions a lighthouse keeper." for a in article_ids}
    with db.tx() as c:
        for a, tail in tails.items():
            c.execute("UPDATE articles SET text = text || ? WHERE id=?", (f"\n\n{FILLER}\n\n{tail}", a))
    return tails


def single_and_shared(db) -> tuple[tuple[str, int], tuple[str, list[int]]]:
    """(a one-article story, a story two feeds cover) as (story id, article id[s])."""
    c = db.conn
    sid, aid = c.execute("SELECT story_id, MIN(article_id) FROM story_articles GROUP BY story_id HAVING COUNT(*)=1 "
                         "ORDER BY story_id LIMIT 1").fetchone()
    multi = c.execute("SELECT sa.story_id FROM story_articles sa JOIN articles a ON a.id=sa.article_id GROUP BY sa.story_id "
                      "HAVING COUNT(DISTINCT a.feed_id)=2 AND COUNT(*)=2 ORDER BY sa.story_id LIMIT 1").fetchone()[0]
    return (sid, aid), (multi, [r[0] for r in c.execute("SELECT article_id FROM story_articles WHERE story_id=?", (multi,))])


def test_snapshot_sends_previews_and_the_rest_on_request(client, seeded_db):
    (_, aid), _ = single_and_shared(seeded_db)
    tail = lengthen(seeded_db, [aid])[aid]
    sent = {a["id"]: a for a in client.get("/api/state").json()["articles"]}
    assert sent[aid]["cut"] is True and len(sent[aid]["text"]) == PREVIEW_CHARS and tail not in sent[aid]["text"]
    short = next(a for a in sent.values() if a["id"] != aid)
    assert "cut" not in short and len(short["text"]) <= PREVIEW_CHARS
    full = client.get(f"/api/articles/text?ids={aid},{short['id']},999999").json()
    assert full[str(aid)].startswith(sent[aid]["text"]) and full[str(aid)].endswith(tail)
    assert full[str(short["id"])] == short["text"] and set(full) == {str(aid), str(short["id"])}
    assert client.get("/api/articles/text?ids=x").status_code == 422
    assert client.get("/api/articles/text?ids=" + ",".join(map(str, range(501)))).status_code == 422
    assert tail in client.get("/api/state?shape=demo").text  # the full export keeps everything


def test_answers_are_compressed_but_the_live_stream_is_not(any_server):
    import httpx

    r = httpx.get(any_server + "api/state", headers={"Accept-Encoding": "gzip"})
    assert r.headers.get("content-encoding") == "gzip"
    with httpx.stream("GET", any_server + "api/events", headers={"Accept-Encoding": "gzip"}, timeout=10) as s:
        assert "content-encoding" not in s.headers
        assert next(s.iter_lines()).startswith("retry:")  # arrives at once, not held back by a compressor


@pytest.mark.ui
def test_the_page_reads_whole_articles_where_they_are_read(live_server, seeded_db):
    sync_api = pytest.importorskip("playwright.sync_api")
    from shots import new_page

    (single, aid), (multi, pair) = single_and_shared(seeded_db)
    tails = lengthen(seeded_db, [aid, *pair])
    with sync_api.sync_playwright() as p:
        browser = p.chromium.launch()
        ctx, page = new_page(browser, (live_server,))
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.add_init_script("try { localStorage.clear(); } catch {} window.__probe = true;")
        page.goto(live_server)
        page.wait_for_selector(".ov-sec")
        page.clock.resume()

        def open_story(sid):
            page.evaluate("""sid => { const b = document.createElement('button'); b.dataset.act = 'story'; b.dataset.id = sid;
                             document.body.append(b); b.click(); b.remove(); }""", sid)

        def shows(selector, text):
            page.wait_for_function("([s, t]) => document.querySelector(s)?.textContent.includes(t)", arg=[selector, text],
                                   timeout=10000)

        open_story(single)  # a one-source story shows the article itself
        shows("#dRead", tails[aid])
        page.reload()  # nothing fetched yet: "Show in article" must fetch for itself
        page.wait_for_selector("#top h1")  # the address bar brings back the view it was on
        feed = seeded_db.conn.execute("SELECT feed_id FROM articles WHERE id=?", (pair[1],)).fetchone()[0]
        page.evaluate("""([s, f]) => { const b = document.createElement('button'); Object.assign(b.dataset, { act: 'article', s, o: f });
                         document.body.append(b); b.click(); b.remove(); }""", [multi, feed])
        shows("#modal", tails[pair[1]])
        page.click('#modal .m-foot [data-act="close"]')
        page.reload()  # nothing fetched yet: comparing must fetch both sides itself
        page.wait_for_selector("#top h1")  # the address bar brings back the view it was on
        page.evaluate("""s => { const b = document.createElement('button'); Object.assign(b.dataset, { act: 'compare', s });
                         document.body.append(b); b.click(); b.remove(); }""", multi)
        for a in pair:
            shows("#modal .cmp", tails[a])
        browser.close()
    assert not errors, errors


@pytest.mark.ui
@pytest.mark.parametrize("width", [1440, 390])
def test_headlines_skip_off_screen_groups_and_keep_your_place(live_server, width):
    """Off-screen groups aren't laid out, so their heights are estimates. A refresh must still leave the group
    you were reading where it was."""
    sync_api = pytest.importorskip("playwright.sync_api")
    from shots import new_page

    top_group = """() => { const v = document.querySelector('#view'), top = v.getBoundingClientRect().top;
        const g = [...v.querySelectorAll('.hl-group')].find(e => e.getBoundingClientRect().bottom > top + 1);
        return [g.dataset.g, Math.round(g.getBoundingClientRect().top - top)]; }"""
    with sync_api.sync_playwright() as p:
        browser = p.chromium.launch()
        ctx, page = new_page(browser, (live_server,))
        page.set_viewport_size({"width": width, "height": 800})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.add_init_script("try { localStorage.clear(); } catch {}")
        page.goto(live_server)
        page.wait_for_selector(".ov-sec")
        page.clock.resume()
        page.click('[data-act="view"][data-v="headlines"]')
        assert page.eval_on_selector(".hl-group", "e => getComputedStyle(e).contentVisibility") == "auto"
        page.wait_for_timeout(500)  # the view's fade-in moves it
        for _ in range(30):  # read down the list, so the groups passed have been laid out at their real heights
            page.eval_on_selector("#view", "v => v.scrollTop += 300")
            page.wait_for_timeout(30)
        page.wait_for_timeout(200)
        before = page.evaluate(top_group)
        # any action that redraws the view in place, as the refresh after a run does
        page.evaluate("""() => { const b = document.createElement('button'); b.dataset.act = 'ovexp'; b.dataset.id = 'none';
                         document.body.append(b); b.click(); b.remove(); }""")
        page.wait_for_timeout(300)
        after = page.evaluate(top_group)
        browser.close()
    assert after[0] == before[0] and abs(after[1] - before[1]) <= 4, (before, after)
    assert not errors, errors
