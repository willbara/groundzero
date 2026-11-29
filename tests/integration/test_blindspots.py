"""Blindspots: a story enough independent sources reported that the source in question didn't have. The page
counts which sources are in which story; its "closest headline" is shown on request and counts nothing."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

import numpy as np
import pytest

from gz import repo
from gz.api.state import closest_articles
from gz.llm.embed import normalize, to_blob
from gz.models import Article, Feed, Folder

MODEL = "test-embed"
NOW = datetime.now(UTC).replace(microsecond=0)


def add(c, feed: str, n: int, vec, hours_ago: float = 1, story: str | None = None) -> int:
    at = NOW - timedelta(hours=hours_ago)
    aid = repo.insert_article(c, Article(id=0, feed=feed, title=f"article {n}", url=f"https://x.test/{n}", at=at))
    v = normalize(np.array(vec, dtype=np.float32))
    c.execute("INSERT INTO embeddings(article_id, model, dim, vec) VALUES (?,?,?,?)", (aid, MODEL, len(v), to_blob(v)))
    if story:
        repo.add_to_story(c, story, aid, at)
    return aid


def test_the_closest_article_is_the_nearest_one_outside_the_story_and_inside_the_window(empty_db):
    with empty_db.tx() as c:
        repo.upsert_folder(c, Folder(id="news", name="News"))
        for f in ("ran", "missed", "quiet"):
            repo.upsert_feed(c, Feed(id=f, folder="news", name=f))
        repo.create_story(c, "s1", "news", NOW)
        add(c, "ran", 1, [1, 0, 0], story="s1")
        far = add(c, "missed", 2, [0, 1, 0])
        near = add(c, "missed", 3, [0.9, 0.1, 0])
        add(c, "missed", 4, [1, 0, 0], hours_ago=500)  # the nearest of all, but too old to be on the page
        add(c, "ran", 5, [1, 0, 0], story="s1")         # in the story: never offered as outside it
    got = closest_articles(empty_db.conn, MODEL, "s1", ["ran", "missed", "quiet"])
    assert set(got) == {"missed"}  # "ran" has nothing outside the story, "quiet" nothing at all
    assert got["missed"]["id"] == near != far and 0.9 < got["missed"]["sim"] <= 1
    # as of before the article existed, there is nothing to offer
    assert closest_articles(empty_db.conn, MODEL, "s1", ["missed"], NOW - timedelta(hours=2)) == {}
    assert closest_articles(empty_db.conn, MODEL, "nope", ["missed"]) == {}
    assert closest_articles(empty_db.conn, "another-model", "s1", ["missed"]) == {}


def test_the_closest_route_takes_a_list_of_feeds_and_caps_it(any_client):
    assert any_client.get("/api/stories/nope/closest", params={"feeds": "a,b"}).json() == {}
    assert any_client.get("/api/stories/nope/closest", params={"feeds": ",".join(map(str, range(201)))}).status_code == 422


def test_your_sources_are_a_saved_setting(any_client):
    assert any_client.get("/api/settings").json()["mySources"] == []
    assert any_client.put("/api/settings", json={"mySources": ["a", "b"]}).json()["mySources"] == ["a", "b"]
    assert any_client.put("/api/settings", json={"mySources": "a"}).status_code == 422


@pytest.mark.ui
def test_the_page_counts_what_a_source_missed_and_compares_two_sides(live_server):
    sync_api = pytest.importorskip("playwright.sync_api")
    from shots import new_page

    base = live_server.rstrip("/")
    with sync_api.sync_playwright() as p:
        browser = p.chromium.launch()
        _, page = new_page(browser, (live_server,))
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(live_server)
        page.wait_for_selector(".ov-sec")
        state = page.request.get(base + "/api/state").json()
        need = state["settings"]["minSources"]
        feeds = {f["id"]: f for f in state["feeds"]}
        # who is in which story, worked out here from the server's snapshot
        who: dict[str, set] = {}
        for a in state["articles"]:
            who.setdefault(a["s"], set()).add(a["f"])
        folder_of = {s["id"]: s["folder"] for s in state["stories"]}
        listed = [s for s, d in state["derived"]["stories"].items() if d["indep"] >= need and s in who]
        folder = max({folder_of[s] for s in listed}, key=lambda f: sum(folder_of[s] == f for s in listed))
        stories = {s: who[s] for s in listed if folder_of[s] == folder}
        ok = sorted((f for f, x in feeds.items() if x["folder"] == folder and x["health"] == "ok" and not x.get("paused")),
                    key=lambda f: -sum(f in w for w in stories.values()))
        broken = [f for f, x in feeds.items() if x["folder"] == folder and x["health"] != "ok"]
        mine, other = ok[0], ok[-1]
        missed = {s for s, w in stories.items() if mine not in w}

        page.click('[data-act="view"][data-v="blind"]')
        assert f"at least {need} independent sources" in page.inner_text(".bs-what")
        page.click(f'[data-act="blfolder"][data-val="{folder}"]')
        assert page.locator(".bs-row").count() == 0  # nothing is claimed until you say what you read

        page.click('[data-act="blpick"][data-for="mine"]')
        page.check(f'.pick input[value="{mine}"]')
        page.click('[data-act="picksave"]')
        rows = lambda: set(page.eval_on_selector_all(".bs-row", "r => r.map(e => e.dataset.sid)"))  # noqa: E731
        assert rows() == missed
        if missed:
            first = page.locator(".bs-row").first
            assert first.locator(".bs-near").count() == 0  # only when asked for
            first.locator('[data-act="blclose"]').click()
            page.wait_for_selector(".bs-near-head, .bs-near .note:not(:text('Looking'))")
            assert "may be unrelated" in first.locator(".bs-near").inner_text().lower()
            assert rows() == missed
            first.locator('[data-act="blclose"]').click()
            assert page.locator(".bs-near").count() == 0
        page.wait_for_timeout(0)
        page.clock.run_for(1000)
        page.reload()  # the address bar brings Blindspots back
        page.wait_for_selector('[data-act="view"][data-v="blind"][aria-current="page"]')
        assert page.request.get(base + "/api/settings").json()["mySources"] == [mine]

        # clearing empties the folder on show, stays on it, and leaves other folders' picks alone
        elsewhere = next(f for f, x in feeds.items() if x["folder"] != folder)
        assert page.request.put(base + "/api/settings", data={"mySources": [mine, elsewhere]}).ok
        page.reload()  # the address bar brings Blindspots back
        page.wait_for_selector('[data-act="view"][data-v="blind"][aria-current="page"]')
        page.click('[data-act="view"][data-v="blind"]')
        page.click(f'[data-act="blfolder"][data-val="{folder}"]')
        page.click('[data-act="blclear"]')
        assert page.get_attribute(f'[data-act="blfolder"][data-val="{folder}"]', "aria-pressed") == "true"
        assert page.locator(".bs-row").count() == 0 and page.locator('[data-act="blclear"]').count() == 0
        page.clock.run_for(1000)
        page.wait_for_timeout(500)
        assert page.request.get(base + "/api/settings").json()["mySources"] == [elsewhere]

        # compare: the four groups are the stories, each once
        page.click('[data-act="view"][data-v="blind"]')
        page.click('[data-act="bltab"][data-val="compare"]')
        page.click(f'[data-act="blfolder"][data-val="{folder}"]')
        for side, feed in (("a", mine), ("b", other)):
            page.click(f'[data-act="blpick"][data-for="{side}"]')
            page.click('[data-act="pickset"][data-type=":none"]')
            page.check(f'.pick input[value="{feed}"]')
            page.click('[data-act="picksave"]')
        want = {"a": {s for s, w in stories.items() if mine in w and other not in w},
                "both": {s for s, w in stories.items() if mine in w and other in w},
                "b": {s for s, w in stories.items() if other in w and mine not in w},
                "none": {s for s, w in stories.items() if mine not in w and other not in w}}
        for bucket, ids in want.items():
            page.click(f'[data-act="blbucket"][data-val="{bucket}"]')
            assert int(page.inner_text(f'[data-act="blbucket"][data-val="{bucket}"] b')) == len(ids), bucket
            assert rows() == ids, bucket
        # choosing side A's source for side B takes it off side A, never both
        page.click('[data-act="blpick"][data-for="b"]')
        page.click('[data-act="pickset"][data-type=":rest"]')
        page.click('[data-act="picksave"]')
        assert "Everyone else" in page.inner_text(".bs-sides")

        # the table: every source of the folder once, a broken one set apart and never said to have missed anything
        page.click('[data-act="bltab"][data-val="table"]')
        table = page.eval_on_selector_all('[data-act="blsource"]', "r => r.map(e => e.dataset.f)")
        assert sorted(table) == sorted(f for f, x in feeds.items() if x["folder"] == folder)
        if broken:
            page.click(f'[data-act="blsource"][data-f="{broken[0]}"]')
            assert page.locator(".bs-row").count() == 0 and "No data" in page.inner_text(".bs")
            page.click('[data-act="bltab"][data-val="table"]')

        # a row leads to what that source didn't have
        page.click(f'[data-act="blsource"][data-f="{other}"]')
        assert rows() == {s for s, w in stories.items() if other not in w}

        # stories only one source ran moved to All headlines, as a filter
        page.click('[data-act="view"][data-v="digest"]')
        page.click('#side [data-act="scope"][data-scope="all"]')
        page.locator('[data-act="gosingles"]').first.click()
        assert page.get_attribute('[data-act="hlone"][data-val="one"]', "aria-pressed") == "true"

        page.set_viewport_size({"width": 390, "height": 844})
        page.locator('[data-act="view"][data-v="blind"]').first.click()
        for tab in ("mine", "compare", "table"):
            page.click(f'[data-act="bltab"][data-val="{tab}"]')
            assert page.evaluate("document.documentElement.scrollWidth") <= 390, tab
        assert not errors, errors
        browser.close()
