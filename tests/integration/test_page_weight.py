"""The page fetches article previews and full text on demand. API answers are compressed; the live stream is not."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import timedelta
from urllib.parse import parse_qs, urlparse

import pytest
from conftest import serve_app
from ui_nav import open_view

from gz import repo
from gz.api.state import PREVIEW_CHARS
from gz.models import Article, Feed, Folder
from gz.server import create_app
from gz.time import utc_now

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


def test_snapshot_sends_previews_and_the_rest_on_request(pipeline_client, pipeline_db):
    client = pipeline_client
    (_, aid), _ = single_and_shared(pipeline_db)
    tail = lengthen(pipeline_db, [aid])[aid]
    sent = {a["id"]: a for a in client.get("/api/state").json()["articles"]}
    assert sent[aid]["cut"] is True and len(sent[aid]["text"]) == PREVIEW_CHARS and tail not in sent[aid]["text"]
    short = next(a for a in sent.values() if a["id"] != aid and "cut" not in a)
    assert "cut" not in short and len(short["text"]) <= PREVIEW_CHARS
    full = client.get(f"/api/articles/text?ids={aid},{short['id']},999999").json()
    assert full[str(aid)].startswith(sent[aid]["text"]) and full[str(aid)].endswith(tail)
    assert full[str(short["id"])] == short["text"] and set(full) == {str(aid), str(short["id"])}
    normal = client.get("/api/state").json()
    deferred = client.get("/api/state?defer_previews=true").json()
    assert deferred["derived"] == normal["derived"]
    assert [a["h"] for a in deferred["articles"]] == [a["h"] for a in normal["articles"]]
    by_id = {a["id"]: a for a in deferred["articles"]}
    assert by_id[aid]["text"] is None and by_id[aid]["cut"]
    if short["text"]:
        assert by_id[short["id"]]["text"] is None and by_id[short["id"]]["cut"]
    previews = client.get(f"/api/articles/text?preview=true&ids={aid},{short['id']},999999").json()
    assert previews == {str(aid): sent[aid]["text"], str(short["id"]): short["text"]}
    assert client.get("/api/articles/text?ids=x").status_code == 422
    assert client.get("/api/articles/text?ids=" + ",".join(map(str, range(501)))).status_code == 422


def test_answers_are_compressed_but_the_live_stream_is_not(any_server):
    import httpx

    r = httpx.get(any_server + "api/state", headers={"Accept-Encoding": "gzip"})
    assert r.headers.get("content-encoding") == "gzip"
    with httpx.stream("GET", any_server + "api/events", headers={"Accept-Encoding": "gzip"}, timeout=10) as s:
        assert "content-encoding" not in s.headers
        assert next(s.iter_lines()).startswith("retry:")  # arrives at once, not held back by a compressor


@pytest.mark.ui
def test_feed_previews_follow_the_viewport_and_retry(empty_db, cfg):
    sync_api = pytest.importorskip("playwright.sync_api")
    now = utc_now()
    with empty_db.tx() as c:
        repo.upsert_folder(c, Folder(id="news", name="News"))
        repo.upsert_feed(c, Feed(id="f", folder="news", name="Feed"))
        ids = [
            str(repo.insert_article(c, Article(id=0, feed="f", title=f"Headline {i}", text=f"Preview {i}",
                                                quality="F", at=now - timedelta(minutes=i + 1),
                                                url=f"https://f.test/{i}")))
            for i in range(40)
        ]

    with contextmanager(serve_app)(create_app(cfg, empty_db)) as base, sync_api.sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 390, "height": 800})
        calls = []

        def previews(route):
            query = parse_qs(urlparse(route.request.url).query)
            if query.get("preview") != ["true"]:
                return route.continue_()
            calls.append((route, query["ids"][0].split(",")))
            if len(calls) > 1:
                route.continue_()

        page.route("**/api/articles/text?*", previews)
        page.route("**/api/llm/status", lambda route: route.fulfill(json={}))
        page.goto(base)
        page.locator(".ov-sec").first.wait_for()
        assert not calls
        with page.expect_request(lambda r: "preview=true" in r.url):
            page.goto(base + "?test=previews#headlines?scope=feed:f")
        first = page.locator(".fcard .sn").first
        sync_api.expect(first).to_have_attribute("aria-busy", "true")
        # Redraw while the controlled request is pending.
        search = page.locator("#hlSearch")
        search.fill("Headline 0")
        page.evaluate("() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
        assert len(calls) == 1 and ids[0] in calls[0][1]
        calls[0][0].fulfill(status=503)
        sync_api.expect(page.locator("#toast")).to_contain_text("Couldn't load article previews")
        search.fill("")
        sync_api.expect(first).to_have_text("Preview 0")
        assert all(ids[-1] not in batch for _, batch in calls)
        last = page.locator(".fcard .sn").last
        last.scroll_into_view_if_needed()
        sync_api.expect(last).to_have_text("Preview 39")
        assert any(ids[-1] in batch for _, batch in calls)

        # A refresh reuses loaded previews, and fetches again only those of changed articles. (A card the redraw
        # brings into view for the first time may load its own.)
        refresh = "async () => (await import('/js/live.js')).refresh()"
        loaded = lambda: {i for _, batch in calls[1:] for i in batch}  # noqa: E731  (the first answer failed)
        before, fetched = loaded(), len(calls)
        page.evaluate(refresh)
        sync_api.expect(page.locator(".fcard .sn").last).to_have_text("Preview 39")
        assert not {i for _, batch in calls[fetched:] for i in batch} & before
        with empty_db.tx() as c:
            c.execute("UPDATE articles SET text='Fuller text 39', text_quality='P' WHERE id=?", (ids[-1],))
        before, fetched = loaded(), len(calls)
        page.evaluate(refresh)
        sync_api.expect(page.locator(".fcard .sn").last).to_have_text("Fuller text 39")
        again = {i for _, batch in calls[fetched:] for i in batch}
        assert ids[-1] in again and not (again - {ids[-1]}) & before
        browser.close()


@pytest.mark.ui
def test_the_page_reads_whole_articles_where_they_are_read(pipeline_server, pipeline_db):
    sync_api = pytest.importorskip("playwright.sync_api")
    from shots import new_page

    (single, aid), (multi, pair) = single_and_shared(pipeline_db)
    with pipeline_db.tx() as c:
        source = repo.get_article(c, pair[1])
        sibling = repo.insert_article(c, Article(id=0, feed=source.feed, title="Another report from this outlet",
                                                 text="Earlier context from the same outlet.", quality="F",
                                                 at=source.at - timedelta(minutes=1), url="https://example.test/sibling"))
        repo.add_to_story(c, multi, sibling, source.at)
    tails = lengthen(pipeline_db, [aid, *pair, sibling])
    with sync_api.sync_playwright() as p:
        browser = p.chromium.launch()
        ctx, page = new_page(browser, (pipeline_server,))
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.add_init_script("try { localStorage.clear(); } catch {} window.__probe = true;")
        page.goto(pipeline_server)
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
        feed = pipeline_db.conn.execute("SELECT feed_id FROM articles WHERE id=?", (pair[1],)).fetchone()[0]
        page.evaluate("""async ([s, o, a, t]) => {
            const { lineDetail } = await import('/js/render/digest.js');
            const { S, SM } = await import('/js/state.js');
            S.developerTools = true;
            SM[s].facts = {
                ...(SM[s].facts ?? { shared: [], unique: [], claims: [] }),
                dropped: [{ o, t: 'A lighthouse painter was interviewed.', q: { o, t: 'lighthouse painter' }, closest: 'lighthouse keeper' }],
            };
            const holder = document.createElement('div');
            holder.innerHTML = lineDetail(SM[s], { o, a, t, f: 'text' });
            document.body.append(holder);
            holder.querySelector('.quote-open').click();
            holder.remove();
        }""", [multi, feed, pair[1], tails[pair[1]]])
        shows("#modal", tails[pair[1]])
        assert page.locator("#modal .article-title").count() == 1
        assert page.locator("#modal mark.near").first.inner_text() == "lighthouse keeper"
        assert "lighthouse painter" in page.locator("#modal .warnbox").inner_text()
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
        open_view(page, "headlines")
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
