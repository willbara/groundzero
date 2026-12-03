"""The inbox keeps collecting across restarts: the first fetch doesn't wait a whole interval, and an open page
can't stop the server from stopping."""
from __future__ import annotations

import asyncio
import os
import signal
import subprocess
import sys
import time
from datetime import timedelta

import httpx
import pytest
from conftest import ROOT, _free_port

from gz import repo
from gz.models import Feed, Folder
from gz.pipeline import scheduler
from gz.time import utc_now


def first_run_in(last_fetch) -> float:
    """Seconds from startup to the first scheduled run, when feeds were last fetched at `last_fetch`."""
    now = utc_now()
    s = scheduler.Scheduler(None, lambda: {"schedule": "Hourly"},
                            lambda _, now: last_fetch + timedelta(hours=1) if last_fetch else now, seed=0)
    return (s.plan_first() - now).total_seconds()


@pytest.mark.parametrize("ago", [None, timedelta(hours=2), timedelta(minutes=61), timedelta(days=3)])
def test_first_run_comes_soon_when_a_fetch_is_overdue(ago):
    wait = first_run_in(None if ago is None else utc_now() - ago)
    assert scheduler.STARTUP_DELAY_S - 1 <= wait <= scheduler.STARTUP_DELAY_S + 1


def test_first_run_keeps_the_interval_after_a_recent_fetch():
    wait = first_run_in(utc_now() - timedelta(minutes=10))  # a restart must not fetch every time
    assert 50 * 60 - 1 <= wait <= 53 * 60 + 1


def test_a_planned_run_waits_when_the_feeds_were_just_fetched():
    """A forced run fetches every feed after the next run was planned: running that one on time would find none due."""
    started = []

    class FakeRunner:
        async def start(self, trigger, stages=None):
            started.append(trigger)
            return len(started)

    fetched = {"at": utc_now() - timedelta(minutes=40)}
    s = scheduler.Scheduler(FakeRunner(), lambda: {"schedule": "Hourly", "provider": "off"},
                            lambda *_: fetched["at"] + timedelta(hours=1), seed=0)
    s.next_at = utc_now() - timedelta(seconds=1)
    assert asyncio.run(s.tick()) is None and not started
    assert timedelta(minutes=60) <= s.next_at - fetched["at"] <= timedelta(minutes=63)
    fetched["at"] = utc_now() - timedelta(minutes=60)
    s.next_at = utc_now() - timedelta(seconds=1)
    assert asyncio.run(s.tick()) == 1 and started == ["fetch"]


def test_last_fetch_ignores_runs_that_fetched_only_a_few_feeds(empty_db):
    with empty_db.tx() as c:
        repo.upsert_folder(c, Folder(id="f", name="F"))
        for i in range(4):
            repo.upsert_feed(c, Feed(id=f"x{i}", folder="f", name=f"x{i}", url=f"https://example.com/{i}"))
        for n in (2, 1):  # half the feeds counts, one of four does not
            rid = repo.run_create(c, "schedule", None, None)
            repo.run_finish(c, rid, "ok", {"fetched": n})
            c.execute("UPDATE runs SET started_at=? WHERE id=?", (f"2026-01-01T1{2 - n}:00:00Z", rid))
        assert repo.last_fetch_started(c).isoformat() == "2026-01-01T10:00:00+00:00"


def test_last_fetch_ignores_runs_that_fetched_nothing(empty_db):
    with empty_db.tx() as c:
        assert repo.last_fetch_started(c) is None
        fetched = repo.run_create(c, "schedule", None, None)
        repo.run_finish(c, fetched, "ok", {"fetched": 100})
        c.execute("UPDATE runs SET started_at='2026-01-01T10:00:00Z' WHERE id=?", (fetched,))
        for stats in ({}, {"fetched": 0}):  # a tally-only run, and one where no feed was due
            repo.run_finish(c, repo.run_create(c, "manual", None, None), "ok", stats)
        repo.run_create(c, "manual", None, None)  # still running
        assert repo.last_fetch_started(c).isoformat() == "2026-01-01T10:00:00+00:00"


def test_server_stops_while_a_page_is_listening_for_updates(cfg, any_db):
    port = _free_port()
    env = {**os.environ, "GZ_SERVER__DB_PATH": str(cfg.db_path), "GZ_SERVER__SCHEDULER": "false",
           "GZ_SERVER__LOG_JSON": "false"}
    server = subprocess.Popen([sys.executable, "-m", "gz", "--host", "127.0.0.1", "--port", str(port)], cwd=ROOT,
                              env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        url = f"http://127.0.0.1:{port}/api/"
        for _ in range(200):
            try:
                httpx.get(url + "healthz", timeout=1).raise_for_status()
                break
            except httpx.HTTPError:
                time.sleep(0.1)
        with httpx.Client(timeout=None) as client, client.stream("GET", url + "events") as page:
            lines = page.iter_lines()  # kept: a dropped iterator closes the connection
            assert next(lines).startswith("retry:")
            server.send_signal(signal.SIGTERM)
            try:
                server.wait(timeout=15)
            except subprocess.TimeoutExpired:
                pytest.fail("still running 15 s after SIGTERM")
    finally:
        if server.poll() is None:
            server.kill()
            server.wait()


def test_last_fetch_counts_feeds_fetched_by_a_run_that_was_stopped(empty_db):
    """A restart stopped a run after it fetched every feed but before it recorded that: the feeds' own times count."""
    with empty_db.tx() as c:
        repo.upsert_folder(c, Folder(id="f", name="F"))
        for i in range(4):
            repo.upsert_feed(c, Feed(id=f"x{i}", folder="f", name=f"x{i}", url=f"https://example.com/{i}"))
        rid = repo.run_create(c, "schedule", None, None)
        repo.run_finish(c, rid, "ok", {"fetched": 4})
        c.execute("UPDATE runs SET started_at='2026-01-01T10:00:00Z' WHERE id=?", (rid,))
        for i, at in enumerate(("11:00", "11:00", "11:00", "09:00")):  # the stopped run reached three of four
            c.execute("UPDATE feeds SET last_fetch_at=? WHERE id=?", (f"2026-01-01T{at}:00Z", f"x{i}"))
        assert repo.last_fetch_started(c).isoformat() == "2026-01-01T11:00:00+00:00"
        for i in (1, 2):  # only one of four reached: not half, so the run's time stands
            c.execute("UPDATE feeds SET last_fetch_at='2026-01-01T09:00:00Z' WHERE id=?", (f"x{i}",))
        assert repo.last_fetch_started(c).isoformat() == "2026-01-01T10:00:00+00:00"
