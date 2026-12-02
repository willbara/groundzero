"""The scheduler's two timers: fetches (the cheap stages) and whole runs (model work included), 2026-12-02."""
from __future__ import annotations

import asyncio
from datetime import timedelta

import pytest

from gz.pipeline import scheduler
from gz.pipeline.runner import Busy, Runner
from gz.time import utc_now


class FakeRunner:
    def __init__(self):
        self.started: list[tuple[str, list | None]] = []
        self.busy = False

    async def start(self, trigger, stages=None):
        if self.busy:
            raise Busy("x")
        self.started.append((trigger, stages))
        return len(self.started)


def sched(settings, last_run=None, last_fetch=None):
    fr = FakeRunner()
    return fr, scheduler.Scheduler(fr, lambda: settings, seed=0, last_run=lambda: last_run, last_fetch=lambda: last_fetch)


def past():
    return utc_now() - timedelta(seconds=1)


def test_extract_interval_follows_the_setting_and_the_model():
    assert scheduler.extract_min({"provider": "local", "extractEvery": "Every 6 hours"}) == 360
    assert scheduler.extract_min({"provider": "local"}) == 180  # the default
    assert scheduler.extract_min({"provider": "local", "extractEvery": "Every fetch"}) is None
    assert scheduler.extract_min({"provider": "off", "extractEvery": "Hourly"}) is None


def test_a_fetch_runs_only_the_cheap_stages():
    fr, s = sched({"provider": "local", "schedule": "Hourly", "extractEvery": "Every 3 hours"}, last_run=utc_now())
    s.next_at = past()
    assert asyncio.run(s.tick()) == 1
    assert fr.started == [("fetch", scheduler.FETCH_STAGES)] and "extract" not in scheduler.FETCH_STAGES
    assert s.extract_at - utc_now() > timedelta(minutes=170)  # counted from the last whole run


def test_a_due_run_does_everything_and_pushes_the_next_fetch_on():
    fr, s = sched({"provider": "local", "schedule": "Hourly", "extractEvery": "Hourly"},
                  last_run=utc_now() - timedelta(hours=2))
    s.plan_extract(s.load_settings())
    assert s.extract_at - utc_now() <= timedelta(seconds=scheduler.STARTUP_DELAY_S + 1)  # overdue: soon after start
    s.extract_at = s.next_at = past()
    assert asyncio.run(s.tick()) == 1 and fr.started == [("schedule", None)]
    assert s.next_at > utc_now() + timedelta(minutes=59) and s.extract_at > utc_now() + timedelta(minutes=59)


def test_a_run_due_during_a_fetch_waits_for_it():
    fr, s = sched({"provider": "local", "extractEvery": "Hourly"}, last_run=utc_now() - timedelta(hours=2))
    s.plan_extract(s.load_settings())
    s.extract_at = due = past()
    fr.busy = True
    assert asyncio.run(s.tick()) is None and s.extract_at == due  # still due: tried again on the next tick
    fr.busy = False
    assert asyncio.run(s.tick()) == 1 and fr.started == [("schedule", None)]


@pytest.mark.parametrize("settings, trigger, stages", [
    ({"provider": "local", "extractEvery": "Every fetch"}, "schedule", None),  # the behaviour before the split
    ({"provider": "off", "extractEvery": "Hourly"}, "fetch", scheduler.FETCH_STAGES),  # no model: fetches only
])
def test_without_a_timer_of_its_own(settings, trigger, stages):
    fr, s = sched({"schedule": "Hourly", **settings})
    s.next_at = past()
    assert asyncio.run(s.tick()) == 1 and fr.started == [(trigger, stages)] and s.extract_at is None


def test_changing_the_setting_replans_the_run():
    settings = {"provider": "local", "extractEvery": "Twice a day"}
    _, s = sched(settings, last_run=utc_now() - timedelta(hours=1))
    assert s.plan_extract(settings) - utc_now() > timedelta(hours=10)
    settings["extractEvery"] = "Hourly"
    assert s.plan_extract(settings) - utc_now() < timedelta(minutes=1)  # an hour since the last: due now


def test_run_now_during_a_fetch_starts_when_it_ends():
    class Q(Runner):
        def __init__(self):
            super().__init__(None, None)
            self.made, self.gate = [], None

        def _create(self, trigger):
            self.made.append(trigger)
            return len(self.made)

        async def _run(self, run_id, stages, force, trigger="manual"):
            await self.gate.wait()
            self.active = self.active_trigger = None
            self._lock.release()

    async def go():
        r = Q()
        r.gate = asyncio.Event()
        await r.start("fetch", scheduler.FETCH_STAGES)
        with pytest.raises(Busy):
            await r.start("manual")
        assert r.queue_after_fetch("manual") and not r.queue_after_fetch("manual")  # one at a time
        await asyncio.sleep(0.05)
        assert r.made == ["fetch"] and r.active_trigger == "fetch"
        r.gate.set()
        await asyncio.wait_for(r.queued, 1)
        assert r.made == ["fetch", "manual"]

    asyncio.run(go())
