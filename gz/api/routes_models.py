"""Settings → Model: model files (gz/modelfiles.py), which articles runs may extract from (the trial limit,
gz/pipeline/trial.py), and each model server's CPU/GPU choice and log (gz/servers.py). 409 with the reason when
something isn't allowed now."""
from __future__ import annotations

import asyncio
import logging
import subprocess

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from .. import perf, repo
from ..modelfiles import Refused as FileRefused
from ..pipeline import trial
from ..pipeline.runner import Busy
from ..servers import Refused as ServerRefused
from ..time import parse_iso, to_iso, utc_now

router = APIRouter(prefix="/api")
log = logging.getLogger("gz.models")


def refused(e: Exception) -> HTTPException:
    return HTTPException(409, str(e))


def run_active(request: Request) -> bool:
    return request.app.state.runner.active is not None


# ── model files ──
@router.get("/models")
async def models(request: Request):
    """The files of each folder, with what each has measured on this machine's runs (gz/perf.py)."""
    app = request.app
    def measured_stats():
        with app.state.db.tx(write=False) as c:
            return perf.stats(c, app.state.cfg)

    measured = await asyncio.to_thread(measured_stats)
    return app.state.models.listing(measured)


@router.get("/models/hf")
async def hf_files(request: Request, repo: str, role: str = "chat"):
    try:
        return {"repo": repo, "role": role, "files": await request.app.state.models.hf_files(repo, role)}
    except FileRefused as e:
        raise refused(e) from e


class DownloadIn(BaseModel):
    repo: str
    path: str
    role: str = "chat"


@router.post("/models/download")
async def download(request: Request, body: DownloadIn):
    try:
        return request.app.state.models.download(body.repo, body.path, body.role).as_dict()
    except FileRefused as e:
        raise refused(e) from e


@router.delete("/models/download/{role}/{name}")
async def cancel(request: Request, role: str, name: str):
    try:
        await request.app.state.models.cancel(role, name)
    except FileRefused as e:
        raise refused(e) from e
    return {"cancelled": name}


class ActivateIn(BaseModel):
    role: str
    name: str


@router.post("/models/activate")
async def activate(request: Request, body: ActivateIn):
    """Point the role's link at another file, and start that server again on it if it's running.

    Stop then start: a transient unit (scripts/inbox.sh) is gone once stopped, and its start reads the link afresh."""
    try:
        async with request.app.state.servers.model_lock, request.app.state.runner.reserve_idle():
            before, restarted = await _activate(request.app, body.role, body.name)
    except (Busy, FileRefused, ServerRefused, OSError, subprocess.TimeoutExpired) as e:
        raise refused(e) from e
    return {"role": body.role, "name": body.name, "before": before, "restarted": restarted}


async def _activate(app, role: str, name: str) -> tuple[str, bool]:
    files, srv, llm = app.state.models, app.state.servers, app.state.llm
    files.check_selection(role, name)
    link = files.links[role]
    target = link.readlink() if link.is_symlink() else None
    before = files.active()[role] or ""
    client = llm.embed_client if role == "embed" else llm.chat
    unit = await asyncio.to_thread(srv.unit, role)
    running = bool(unit and unit.loaded and unit.active in ("active", "activating", "reloading"))
    if not running and (await client.status()).state != "down":
        raise ServerRefused("Stop the server running outside Groundzero before choosing another model.")
    stopped = switched = False
    try:
        if running:
            await srv.control(role, "stop", False)
            stopped = True
            if (await client.status()).state != "down":
                raise ServerRefused("Another server is still answering at the configured address.")
        files.activate(role, name, configure=False)
        switched = True
        if running:
            await srv.control(role, "start", False)
            await _wait_for_model(client, name)
    except (Exception, asyncio.CancelledError):
        if switched:
            files.set_link(role, target)
        if stopped and target is not None:
            try:
                if switched:
                    await srv.control(role, "stop", False)
                await srv.control(role, "start", False)
            except (ServerRefused, OSError, subprocess.TimeoutExpired):
                log.exception("could not restart the previous %s model", role)
        raise
    if role == "embed":
        app.state.cfg.use_embed_file(name)
        llm.embedder.expected_file = name
    return before, running


async def _wait_for_model(client, name: str) -> None:
    try:
        async with asyncio.timeout(90):
            while True:
                status = await client.status()
                if status.ok:
                    if status.model != name.removesuffix(".gguf"):
                        raise ServerRefused(f"The server reports {status.model or 'no model'} instead of {name}.")
                    return
                await asyncio.sleep(0.5)
    except TimeoutError as e:
        raise ServerRefused(f"The server did not finish loading {name}.") from e


@router.delete("/models/{role}/{name}")
async def delete(request: Request, role: str, name: str):
    try:
        async with request.app.state.servers.model_lock:
            request.app.state.models.delete(role, name)
    except FileRefused as e:
        raise refused(e) from e
    return {"deleted": name, "role": role}


# ── which articles runs may extract from ──
class LimitIn(BaseModel):
    since: str | None   # "now", an ISO time, or null for no limit


@router.put("/trial")
def set_limit(request: Request, body: LimitIn):
    """The trial limit: runs send the model only articles first seen from `since`. Null removes it (and its end)."""
    if body.since is None:
        since = None
    elif body.since == "now":
        since = to_iso(utc_now())
    else:
        try:
            since = to_iso(parse_iso(body.since))
        except (ValueError, TypeError) as e:
            raise HTTPException(422, f"not a time: {body.since!r}") from e
    with request.app.state.db.tx() as c:
        repo.meta_set(c, trial.SINCE, since)
        if since is None:
            repo.meta_set(c, trial.UNTIL, None)
    return {"extractSince": since}


# ── each model server: CPU or GPU, and its log ──
class ProfileIn(BaseModel):
    profile: str


class ReasoningIn(BaseModel):
    on: bool


@router.put("/servers/chat/reasoning")
async def set_reasoning(request: Request, body: ReasoningIn):
    try:
        srv = request.app.state.servers
        async with srv.model_lock:
            did = await srv.set_reasoning(body.on, run_active(request))
    except ServerRefused as e:
        raise refused(e) from e
    return {"on": body.on, "result": did}


@router.put("/servers/{service}/profile")
async def set_profile(request: Request, service: str, body: ProfileIn):
    try:
        srv = request.app.state.servers
        async with srv.model_lock:
            did = await srv.set_profile(service, body.profile, run_active(request))
    except ValueError as e:
        raise HTTPException(404, str(e)) from e
    except ServerRefused as e:
        raise refused(e) from e
    return {"service": service, "profile": body.profile, "result": did}


@router.get("/servers/{service}/log")
async def server_log(request: Request, service: str, lines: int = 40):
    if service not in ("app", "chat", "embed"):
        raise HTTPException(404, f"no such server: {service}")
    try:
        return {"service": service, "lines": await asyncio.to_thread(request.app.state.servers.log, service, max(5, min(lines, 200)))}
    except ServerRefused as e:
        raise refused(e) from e
