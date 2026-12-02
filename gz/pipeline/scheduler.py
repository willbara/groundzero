"""Scheduler: two timers, both asyncio with jitter.

Fetches (settings.schedule): the cheap stages only (FETCH_STAGES: fetch, quality, embed, group, tally), so feeds and
stories stay fresh without waking the model. Folders may override the schedule (settings.folderRules[folder].schedule).
The scheduler wakes at the shortest interval in use; the ingest stage then fetches only feeds whose own folder/feed
interval is due, so a 3-hourly folder is not fetched every 30 minutes.

Runs (settings.extractEvery): the whole pipeline, model work included, which fetches and groups too. "Every fetch"
makes every fetch a whole run (the behaviour before 2026-12-02); with the model off there are only fetches. A run
due while a fetch is going starts when it ends; a fetch due while a run is going is skipped (the run fetched).

The first run after a start counts from the last fetch, not from the start: if one is overdue it comes at
once (after STARTUP_DELAY_S), so restarts and short sessions don't leave gaps in what is collected.
A planned run that comes within one interval of a fetch of most feeds waits until they are due again.
"""
from __future__ import annotations

import asyncio
import logging
import random
from collections.abc import Callable
from datetime import datetime, timedelta

from ..time import utc_now
from .runner import Busy, Runner

log = logging.getLogger("gz.scheduler")
INTERVALS = {"Every 30 min": 30, "Hourly": 60, "Every 3 hours": 180}
EXTRACT_INTERVALS = {"Every fetch": 0, "Hourly": 60, "Every 3 hours": 180, "Every 6 hours": 360, "Twice a day": 720}
FETCH_STAGES = ["ingest", "quality", "embed", "cluster", "tally"]
STARTUP_DELAY_S = 30  # let the network and the model servers come up


def extract_min(settings: dict) -> int | None:
    """Minutes between whole runs; None when there are none of their own (the model is off, or every fetch is one)."""
    if settings.get("provider") == "off":
        return None
    return EXTRACT_INTERVALS.get(settings.get("extractEvery", "Every 3 hours"), 180) or None


def interval_min(settings: dict) -> int:
    base = INTERVALS.get(settings.get("schedule", "Hourly"), 60)
    rules = settings.get("folderRules") or {}
    folder = [INTERVALS[r["schedule"]] for r in rules.values() if isinstance(r, dict) and r.get("schedule") in INTERVALS]
    return min([base, *folder])


def next_after(last: datetime, minutes: int, rng: random.Random) -> datetime:
    """Next run: one interval after the last, plus up to 10% jitter (capped at 3 min) so feeds are not hit on the dot."""
    jitter = rng.uniform(0, min(minutes * 60 * 0.10, 180))
    return last + timedelta(minutes=minutes, seconds=jitter)


class Scheduler:
    def __init__(self, runner: Runner, load_settings: Callable[[], dict], seed: int | None = None,
                 last_fetch: Callable[[], datetime | None] = lambda: None,
                 last_run: Callable[[], datetime | None] = lambda: None):
        self.runner, self.load_settings, self.last_fetch, self.last_run = runner, load_settings, last_fetch, last_run
        self.rng = random.Random(seed)
        self.next_at: datetime | None = None      # the next fetch
        self.extract_at: datetime | None = None   # the next whole run, or None when there are none of their own
        self._extract_min: int | None = None
        self.task: asyncio.Task | None = None

    def start(self) -> None:
        self.task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        if self.task:
            self.task.cancel()
            try:
                await self.task
            except asyncio.CancelledError:
                pass

    def plan(self, last: datetime | None = None) -> datetime:
        self.next_at = next_after(last or utc_now(), interval_min(self.load_settings()), self.rng)
        return self.next_at

    def plan_first(self) -> datetime:
        now = utc_now()
        soon = now + timedelta(seconds=STARTUP_DELAY_S)
        last = self.last_fetch()
        overdue = last is None or now - last >= timedelta(minutes=interval_min(self.load_settings()))
        self.next_at = soon if overdue else max(soon, self.plan(last))
        return self.next_at

    def plan_extract(self, settings: dict) -> datetime | None:
        """Plan the next whole run from the last one; at once (after the startup delay) if one is overdue."""
        m = extract_min(settings)
        if m != self._extract_min or (m and self.extract_at is None):
            self._extract_min = m
            if m is None:
                self.extract_at = None
            else:
                now, last = utc_now(), self.last_run()
                soon = now + timedelta(seconds=STARTUP_DELAY_S)
                self.extract_at = soon if last is None or now - last >= timedelta(minutes=m) else \
                    max(soon, next_after(last, m, self.rng))
        return self.extract_at

    async def tick(self) -> int | None:
        """Start a whole run or a fetch if one is due. Returns the run id, or None."""
        settings = self.load_settings()
        if self.plan_extract(settings) and utc_now() >= self.extract_at:
            try:
                run_id = await self.runner.start("schedule")
            except Busy:
                return None  # a fetch is going: start when it ends (the next tick, a few seconds on)
            self.extract_at = next_after(utc_now(), self._extract_min, self.rng)
            self.plan()  # the run fetched: the next fetch is an interval on
            return run_id
        return await self.fetch_tick(settings)

    async def fetch_tick(self, settings: dict) -> int | None:
        if self.next_at is None:
            self.plan()
        if utc_now() < self.next_at:
            return None
        last, gap = self.last_fetch(), timedelta(minutes=interval_min(self.load_settings()))
        if last is not None and utc_now() - last < gap - timedelta(seconds=30):
            self.plan(last)  # fetched since this run was planned (a forced run): running now would find nothing due
            return None
        whole = settings.get("provider") != "off" and extract_min(settings) is None  # "Every fetch"
        try:
            run_id = await (self.runner.start("schedule") if whole else self.runner.start("fetch", FETCH_STAGES))
        except Busy:
            log.info("scheduled fetch skipped: a run is active")
            run_id = None
        self.plan()
        return run_id

    async def _loop(self) -> None:
        self.plan_first()
        while True:
            try:
                await self.tick()
            except Exception:  # noqa: BLE001 - the scheduler must survive anything a run throws
                log.exception("scheduler tick failed")
            due = [t for t in (self.next_at, self.extract_at) if t]
            delay = max(5.0, min(60.0, (min(due) - utc_now()).total_seconds())) if due else 60.0
            await asyncio.sleep(delay)
