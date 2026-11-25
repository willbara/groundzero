"""Phase 7: real runs from the browser, live events to every client, ntfy, scheduler."""
from __future__ import annotations

import json
import threading
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from conftest import offline_resolver, serve_app
from fakellama import FakeLlama
from fastapi.testclient import TestClient
from llmfix import router

from gz import notify, repo
from gz.api.state import snapshot
from gz.llm.services import build
from gz.pipeline import scheduler
from gz.server import create_app


class NtfyStub:
    def __init__(self):
        self.posts: list[tuple[str, str, dict]] = []

    def transport(self):
        return httpx.MockTransport(lambda r: (self.posts.append((str(r.url), r.content.decode(), dict(r.headers))),
                                              httpx.Response(200, json={"id": "x"}))[1])


@pytest.fixture
def fake_app(cfg, seeded_db):
    with seeded_db.tx() as c:
        c.execute("DELETE FROM facts")
    chat, emb, ntfy = FakeLlama(), FakeLlama(), NtfyStub()
    chat.chat_router = router()
    app = create_app(cfg, seeded_db, resolver=offline_resolver,
                     llm=build(cfg, chat_transport=chat.transport(), embed_transport=emb.transport()),
                     services={"ntfy_transport": ntfy.transport()})
    return app, chat, ntfy


@pytest.fixture
def fake_server(fake_app):
    app, chat, ntfy = fake_app
    yield from ((url, chat, ntfy) for url in serve_app(app))


def collect_events(base: str, out: list, ready: threading.Event, stop_on="run.done", timeout=30):
    with httpx.stream("GET", base + "api/events", timeout=timeout) as r:
        ready.set()
        ev = None
        for line in r.iter_lines():
            if line.startswith("event: "):
                ev = line[7:]
            elif line.startswith("data: ") and ev:
                out.append((ev, json.loads(line[6:])))
                if ev == stop_on:
                    return


def test_two_clients_see_a_run_live(fake_server):
    base, chat, ntfy = fake_server
    httpx.put(base + "api/settings", json={"ntfy": "gz-test"}).raise_for_status()  # off until a topic is chosen
    a, b, ra, rb = [], [], threading.Event(), threading.Event()
    ts = [threading.Thread(target=collect_events, args=(base, a, ra)), threading.Thread(target=collect_events, args=(base, b, rb))]
    for t in ts:
        t.start()
    assert ra.wait(5) and rb.wait(5)
    run = httpx.post(base + "api/runs", json={}, timeout=10).json()
    for t in ts:
        t.join(30)
    for evs in (a, b):
        kinds = [e for e, _ in evs]
        assert "run.stage" in kinds and "run.log" in kinds and kinds[-1] == "run.done"
        assert evs[-1][1]["run_id"] == run["id"]
        stages = [d["stage"] for e, d in evs if e == "run.stage"]
        assert stages[0] == "embed" and "ingest" not in stages, "fixture runs skip fetching"
        assert any(e == "story.updated" for e, _ in evs)
    final = httpx.get(base + f"api/runs/{run['id']}").json()
    assert final["status"] == "ok", [ln["html"] for ln in final["log"]]
    # history and the last run's log come back in /api/state for the Pipeline view
    st = httpx.get(base + "api/state").json()
    assert st["runs"][0]["id"] == run["id"] and st["lastRun"]["log"] and st["timing"]["n"] > 0
    # the digest ping went to the stub ntfy server
    assert ntfy.posts and ntfy.posts[0][0].endswith("/gz-test") and ntfy.posts[0][2]["title"].startswith("=?UTF-8?B?")


def test_a_new_install_sends_no_notifications(fake_app):
    app, _, ntfy = fake_app
    with TestClient(app) as client:
        run = client.post("/api/runs", json={"stages": ["render"], "wait": True}).json()
        assert run["status"] == "ok" and any("no topic set" in ln["html"] for ln in run["log"])
        assert client.post("/api/notify/test").status_code == 422
    assert ntfy.posts == []


def test_ntfy_only_changes(fake_app):
    app, _, ntfy = fake_app
    with TestClient(app) as client:
        client.put("/api/settings", json={"ntfy": "gz-test"})
        r1 = client.post("/api/runs", json={"stages": ["render"], "wait": True}).json()
        r2 = client.post("/api/runs", json={"stages": ["render"], "wait": True}).json()
        assert len(ntfy.posts) == 1
        assert any("nothing changed" in ln["html"] for ln in r2["log"]) and r1["status"] == "ok"
        client.put("/api/settings", json={"ntfyChanges": False})
        client.post("/api/runs", json={"stages": ["render"], "wait": True})
        assert len(ntfy.posts) == 2
        assert client.post("/api/notify/test").json()["sent"] is True and len(ntfy.posts) == 3


def test_changes_since(seeded_db):
    c = seeded_db.conn
    listed = {d.id for d in snapshot(c).result.ranked()}
    ch = notify.changes_since(c, "1970-01-01T00:00:00Z", listed)
    # 18 of the demo's 20 stories have two sources by the demo clock; the others' second article is still to come
    assert ch.new == len(listed) == 18 and ch.edits == 5 and ch.any
    assert notify.changes_since(c, "1970-01-01T00:00:00Z", set(sorted(listed)[:3])).new == 3  # only listed stories
    late = notify.changes_since(c, "2030-01-01T00:00:00Z", listed)
    assert not late.any


def test_scheduler_interval_jitter_and_tick():
    assert scheduler.interval_min({"schedule": "Hourly"}) == 60
    assert scheduler.interval_min({"schedule": "Hourly", "folderRules": {"news": {"schedule": "Every 30 min"}}}) == 30
    import random
    rng = random.Random(1)
    t0 = datetime(2026, 1, 1, tzinfo=UTC)
    for _ in range(50):
        n = scheduler.next_after(t0, 60, rng)
        assert timedelta(minutes=60) <= n - t0 <= timedelta(minutes=63)

    class FakeRunner:
        def __init__(self):
            self.started = 0
            self.busy = False

        async def start(self, trigger):
            if self.busy:
                raise scheduler.Busy("x")
            self.started += 1
            return self.started

    import asyncio
    fr = FakeRunner()
    s = scheduler.Scheduler(fr, lambda: {"schedule": "Hourly"}, seed=0)
    s.next_at = datetime.now(UTC) - timedelta(seconds=1)
    assert asyncio.run(s.tick()) == 1 and s.next_at > datetime.now(UTC)
    assert asyncio.run(s.tick()) is None  # not due yet
    s.next_at = datetime.now(UTC) - timedelta(seconds=1)
    fr.busy = True
    assert asyncio.run(s.tick()) is None and fr.started == 1


def test_scheduler_off_on_fixture_db(client):
    assert client.get("/api/state").json()["nextRun"] is None


def test_stale_running_row_closed_on_startup(cfg, any_db):
    with any_db.tx() as c:
        rid = repo.run_create(c, "manual", None, "v1")
    with TestClient(create_app(cfg, any_db, resolver=offline_resolver)):
        pass
    assert repo.run_get(any_db.conn, rid)["status"] == "err"


@pytest.mark.ui
def test_run_now_in_browser_two_clients(fake_server):
    from playwright.sync_api import sync_playwright
    from shots import new_page
    base, _, _ = fake_server
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx1, p1 = new_page(browser, (base,))
        ctx2, p2 = new_page(browser, (base,))
        errors = []
        for pg in (p1, p2):
            pg.on("pageerror", lambda e: errors.append(str(e)))
            pg.goto(base)
            pg.wait_for_selector(".ov-sec")
            pg.click('[data-act="view"][data-v="pipeline"]')
        p1.click('[data-act="run"]')
        for pg in (p1, p2):   # both see the log stream and the finished run
            pg.wait_for_function("document.querySelector('#log')?.innerText.includes('run #1 finished')", timeout=20000)
            pg.wait_for_function("document.querySelector('.tbl tbody')?.innerText.includes('#1')", timeout=20000)
        log2 = p2.inner_text("#log")
        hist = p2.inner_text(".tbl tbody")
        strip = p2.inner_text("#strip")
        for x in (ctx1, ctx2, browser):
            x.close()
    assert not errors, errors
    assert "fixture data: feeds are not fetched" in log2 and "support check" in log2 and "quotes verified" in log2
    from gz.llm import prompts
    assert prompts.active().VERSION in hist and "digest ready" in strip.lower()  # the run history names the prompt used
    assert "\t97\t" in hist, "stories as of the run clock (the fixture's later items are not published yet)"
