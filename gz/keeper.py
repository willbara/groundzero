"""Settings → Model, "Chat server: only for runs": the chat model's server is stopped between runs and started a few
minutes before each run that extracts, so its memory is free the rest of the time.

Every 20 s it compares what is wanted with what systemd says. Wanted: the model is On and a run is going (a manual
run may reach extraction), or the next whole run is due within LEAD. A server it just started is left running for at
least HOLD, so a run that starts late doesn't find it gone. Nothing happens unless the servers are run by systemd
(gz/servers.py) and the setting is on. With the model turned off, the server is stopped as soon as no run is using it
(it is not stopped mid-run), and "Always on" starts it again when the model is turned back on. An API server in its
place (gz/llm/api.py) counts as off: the app's own server has nothing to do.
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
        self.off_stopped = False  # the keeper stopped the server because the model was turned off
        self.task: asyncio.Task | None = None

    def wanted(self, settings: dict, now) -> bool:
        if settings.get("provider") != "local":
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
        if not srv.managed or not srv.unit_name("chat") or srv.model_lock.locked():
            return None
        async with srv.model_lock:
            return await self._manage(settings, srv)

    async def _manage(self, settings, srv) -> str | None:
        off = settings.get("provider") != "local"  # Off, or an API server does the work
        runs_only = settings.get("chatServer") == "runs"
        # "Always on" with the model on is left as it is; the keeper acts when the model is off, or to start it again
        if not (runs_only or off or self.off_stopped):
            return None
        now = utc_now()
        u = await asyncio.to_thread(srv.unit, "chat")
        run_active = self.app.state.runner.active is not None
        up = bool(u and u.loaded and u.active in ("active", "activating", "reloading"))
        try:
            if off:
                # stopped as soon as it is safe: a run in progress refuses, and the next tick tries again
                if up:
                    await srv.control("chat", "stop", run_active)
                    self.off_stopped, self.started_at = True, None
                    log.info("chat server stopped: the model is off, or an API server is used")
                    return "stop"
                return None
            if self.off_stopped:  # the model is back on: "always on" starts the server again; "only for runs" waits for a run
                if not runs_only:
                    await srv.control("chat", "start", run_active)
                    log.info("chat server started: the model is on")
                    self.off_stopped = False
                    return "start"
                self.off_stopped = False
            want = self.wanted(settings, now)
            if want and not up:
                await srv.control("chat", "start", run_active)
                self.started_at = now
                log.info("chat server started for a run")
                return "start"
            if runs_only and not want and up and not run_active and (self.started_at is None or now - self.started_at >= HOLD):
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
