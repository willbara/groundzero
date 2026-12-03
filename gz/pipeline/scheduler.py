"""Schedule fetches from each feed's persisted deadline and full runs from the extraction setting."""
from __future__ import annotations

import asyncio
import logging
import random
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta

from ..ingest.fetch import INTERVALS
from ..time import utc_now
from .runner import Busy, Runner

log = logging.getLogger("gz.scheduler")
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
    def __init__(self, runner: Runner, load_settings: Callable[[], dict],
                 fetch_due: Callable[[dict, datetime], datetime | None], seed: int | None = None,
                 last_run: Callable[[], datetime | None] = lambda: None,
                 resume: Callable[[], Awaitable[int | None]] | None = None):
        self.runner, self.load_settings = runner, load_settings
        self.fetch_due, self.last_run, self.resume = fetch_due, last_run, resume
        self.rng = random.Random(seed)
        self.next_at: datetime | None = None      # the next fetch
        self.extract_at: datetime | None = None   # the next whole run, or None when there are none of their own
        self._ready_at: datetime | None = None
        self._feed_due: datetime | None = None
        self._extract_min: int | None = None
        self._extract_last: datetime | None = None
        self._attempted: datetime | None = None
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
            self.task = None

    def _plan_fetch(self, settings: dict, now: datetime) -> None:
        due = self.fetch_due(settings, now)
        if due == self._feed_due:
            return
        self._feed_due = due
        if due is None:
            self.next_at = None
        else:
            # A new deadline gets one jitter value. A past deadline stays due across ticks until work is stored.
            jitter = self.rng.uniform(0, min(interval_min(settings) * 60 * 0.10, 180)) if due > now else 0
            self.next_at = max(self._ready_at or now, due + timedelta(seconds=jitter))

    def plan_first(self) -> datetime | None:
        now = utc_now()
        self._ready_at = now + timedelta(seconds=STARTUP_DELAY_S)
        self._plan_fetch(self.load_settings(), now)
        return self.next_at

    def plan_extract(self, settings: dict, now: datetime | None = None) -> datetime | None:
        m = extract_min(settings)
        last = max((t for t in (self._attempted, self.last_run() if m else None) if t), default=None)
        if m != self._extract_min or last != self._extract_last:
            self._extract_min, self._extract_last = m, last
            if m is None:
                self.extract_at = None
            else:
                now = now or utc_now()
                ready = self._ready_at or now
                self.extract_at = max(ready, next_after(last, m, self.rng)) if last and now - last < timedelta(minutes=m) \
                    else max(ready, now)
        return self.extract_at

    def refresh_deadlines(self) -> None:
        settings, now = self.load_settings(), utc_now()
        self._plan_fetch(settings, now)
        self.plan_extract(settings, now)

    async def tick(self) -> int | None:
        settings, now = self.load_settings(), utc_now()
        self._plan_fetch(settings, now)
        self.plan_extract(settings, now)
        if self._ready_at and now < self._ready_at:
            return None
        try:
            if self.resume and (resumed := await self.resume()) is not None:
                return resumed
            if self.extract_at and now >= self.extract_at:
                run_id = await self.runner.start("schedule")
                self._attempted = now
                self.plan_extract(settings)
                return run_id
            if self.next_at and now >= self.next_at:
                whole = settings.get("provider") != "off" and self._extract_min is None
                return await (self.runner.start("schedule") if whole else self.runner.start("fetch", FETCH_STAGES))
        except Busy:
            pass  # keep every due deadline; the active run may have done a different subset of stages
        return None

    async def _loop(self) -> None:
        self.plan_first()
        while True:
            try:
                await self.tick()
            except Exception:  # noqa: BLE001 - the scheduler must survive anything a run throws
                log.exception("scheduler tick failed")
            now = utc_now()
            due = [t for t in (self.next_at, self.extract_at) if t]
            if self._ready_at and self._ready_at > now:
                due.append(self._ready_at)
            delay = max(5.0, min(60.0, (min(due) - now).total_seconds())) if due else 60.0
            await asyncio.sleep(delay)
