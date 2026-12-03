"""Settings → Model, "Chat server: only for runs": the chat model's server is stopped between runs and started a few
minutes before each run that extracts, so its memory is free the rest of the time.

Every 20 s it compares what is wanted with what systemd says. Wanted: the model is On and a run is going (a manual
run may reach extraction), or the next whole run is due within LEAD. A server it just started is left running for at
least HOLD, so a run that starts late doesn't find it gone. Nothing happens unless the servers are run by systemd
(gz/servers.py) and the setting is on; with it off, the server is left as it is.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import timedelta

from . import settings as user_settings
from .pipeline.scheduler import extract_min
from .servers import Refused
from .time import utc_now

log = logging.getLogger("gz.keeper")
LEAD = timedelta(minutes=4)   # a model loads in well under this on the target
HOLD = timedelta(minutes=6)
EVERY_S = 20


class ChatKeeper:
    def __init__(self, app):
        self.app = app
        self.started_at = None
        self.task: asyncio.Task | None = None

    def wanted(self, settings: dict, now) -> bool:
        if settings.get("provider") == "off":
            return False
        if self.app.state.runner.active is not None:
            return True
        sch = self.app.state.scheduler
        # a whole run of its own, or, with "Every fetch", the next fetch (each one is then a whole run)
        due = sch.next_at if extract_min(settings) is None else sch.extract_at
        return due is not None and due - now <= LEAD

    async def tick(self) -> str | None:
        settings = user_settings.load(self.app.state.db.conn)
        srv = self.app.state.servers
        if settings.get("chatServer") != "runs" or not srv.managed or not srv.unit_name("chat"):
            return None
        now, run_active = utc_now(), self.app.state.runner.active is not None
        u = await asyncio.to_thread(srv.unit, "chat")
        up = bool(u and u.loaded and u.active in ("active", "activating", "reloading"))
        want = self.wanted(settings, now)
        try:
            if want and not up:
                await srv.control("chat", "start", run_active)
                self.started_at = now
                log.info("chat server started for a run")
                return "start"
            if not want and up and not run_active and (self.started_at is None or now - self.started_at >= HOLD):
                await srv.control("chat", "stop", run_active)
                self.started_at = None
                log.info("chat server stopped between runs")
                return "stop"
        except Refused as e:
            log.warning("chat keeper: %s", e)
        return None

    def start(self) -> None:
        self.task = asyncio.create_task(self._loop())

    async def _loop(self) -> None:
        while True:
            try:
                await self.tick()
            except Exception:  # noqa: BLE001 - it must outlive anything a check throws
                log.exception("chat keeper tick failed")
            await asyncio.sleep(EVERY_S)

    async def stop(self) -> None:
        if self.task:
            self.task.cancel()
            try:
                await self.task
            except asyncio.CancelledError:
                pass
            self.task = None
