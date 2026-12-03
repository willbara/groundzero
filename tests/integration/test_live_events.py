"""Phase 7: real runs from the browser, live events to every client, scheduler."""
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

from gz import repo
from gz.llm.services import build
from gz.pipeline import scheduler
from gz.server import create_app


@pytest.fixture
def fake_app(cfg, seeded_db):
    with seeded_db.tx() as c:
        c.execute("DELETE FROM facts")
    chat, emb = FakeLlama(), FakeLlama()
    chat.chat_router = router()
    app = create_app(cfg, seeded_db, resolver=offline_resolver,
                     llm=build(cfg, chat_transport=chat.transport(), embed_transport=emb.transport()))
    return app, chat


@pytest.fixture
def fake_server(fake_app):
    app, chat = fake_app
    yield from ((url, chat) for url in serve_app(app))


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
    base, _ = fake_server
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

        async def start(self, trigger, stages=None):
            if self.busy:
                raise scheduler.Busy("x")
            self.started += 1
            return self.started

    import asyncio
    fr = FakeRunner()
    deadline = {"at": t0}
    s = scheduler.Scheduler(fr, lambda: {"schedule": "Hourly", "provider": "off"}, lambda *_: deadline["at"], seed=0)
    s.next_at = datetime.now(UTC) - timedelta(seconds=1)
    assert asyncio.run(s.tick()) == 1
    deadline["at"] = datetime.now(UTC) + timedelta(hours=1)
    assert asyncio.run(s.tick()) is None  # not due yet
    assert s.next_at > datetime.now(UTC)
    deadline["at"] = datetime.now(UTC) - timedelta(seconds=1)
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
    base, _ = fake_server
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


@pytest.mark.ui
def test_run_events_share_one_browser_paint(live_server):
    from playwright.sync_api import sync_playwright
    from shots import new_page

    with sync_playwright() as p:
        browser = p.chromium.launch()
        _, page = new_page(browser, (live_server,))
        page.add_init_script("""window.EventSource = class extends EventTarget {
            constructor() { super(); window.testEvents = this; }
        };""")
        page.goto(live_server)
        page.click('[data-act="view"][data-v="pipeline"]')
        result = page.evaluate("""() => {
            const paints = [], raf = window.requestAnimationFrame;
            window.requestAnimationFrame = cb => paints.push(cb);
            const emit = (name, data) => window.testEvents.dispatchEvent(
                new MessageEvent(name, { data: JSON.stringify(data) }));
            const stage = { run_id: 999, stage: 'embed', index: 1 };
            try {
                emit('run.stage', { ...stage, progress: 0 });
                for (let i = 0; i < 5; i++) emit('run.log', {
                    ...stage, ts: '2026-11-23T23:15:00Z', html: `test-line-${i}`
                });
                emit('run.stage', { ...stage, progress: 0.5 });
                const log = document.querySelector('#log'), before = log.textContent;
                for (const paint of paints) paint();
                return [paints.length, before, log.textContent.match(/test-line-\\d/g)];
            } finally { window.requestAnimationFrame = raf; }
        }""")
        assert result[0] == 1 and "test-line-" not in result[1]
        assert result[2] == [f"test-line-{i}" for i in range(5)]
        browser.close()


def test_run_now_during_a_scheduled_fetch_is_queued(client):
    runner, queued = client.app.state.runner, []

    async def busy(*a, **k):
        raise scheduler.Busy("run #7 is active")

    runner.start, runner.active, runner.active_trigger = busy, 7, "fetch"
    runner.queue_after_fetch = lambda *a: queued.append(a) or True
    r = client.post("/api/runs", json={})
    assert r.status_code == 202 and r.json() == {"queued": True, "after": 7} and queued == [("manual", None, False)]
    runner.active_trigger = "manual"  # a whole run is going: no queue, as before
    assert client.post("/api/runs", json={}).status_code == 409
    runner.active = runner.active_trigger = None
