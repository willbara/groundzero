"""Run scheduler: asyncio, interval from settings.schedule, with jitter.

Folders may override the schedule (settings.folderRules[folder].schedule). The scheduler wakes at the
shortest interval in use; the ingest stage then fetches only feeds whose own folder/feed interval is
due, so a 3-hourly folder is not fetched every 30 minutes.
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
    def __init__(self, runner: Runner, load_settings: Callable[[], dict], seed: int | None = None):
        self.runner, self.load_settings = runner, load_settings
        self.rng = random.Random(seed)
        self.next_at: datetime | None = None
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

    async def tick(self) -> int | None:
        """Start a scheduled run if one is due. Returns the run id, or None."""
        if self.next_at is None:
            self.plan()
        if utc_now() < self.next_at:
            return None
        try:
            run_id = await self.runner.start("schedule")
        except Busy:
            log.info("scheduled run skipped: a run is active")
            run_id = None
        self.plan()
        return run_id

    async def _loop(self) -> None:
        self.plan()
        while True:
            try:
                await self.tick()
            except Exception:  # noqa: BLE001 - the scheduler must survive anything a run throws
                log.exception("scheduler tick failed")
            delay = max(5.0, min(60.0, (self.next_at - utc_now()).total_seconds())) if self.next_at else 60.0
            await asyncio.sleep(delay)
