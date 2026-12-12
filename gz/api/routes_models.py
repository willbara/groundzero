"""Settings → Model: model files (gz/modelfiles.py), which articles runs may extract from (the trial limit,
gz/pipeline/trial.py), and each model server's CPU/GPU choice and log (gz/servers.py). 409 with the reason when
something isn't allowed now."""
from __future__ import annotations

import asyncio

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from .. import perf, repo
from ..modelfiles import Refused as FileRefused
from ..pipeline import trial
from ..servers import Refused as ServerRefused
from ..time import parse_iso, to_iso, utc_now

router = APIRouter(prefix="/api")


def refused(e: Exception) -> HTTPException:
    return HTTPException(409, str(e))


def run_active(request: Request) -> bool:
    return request.app.state.runner.active is not None


# ── model files ──
@router.get("/models")
def models(request: Request):
    """The files of each folder, with what each has measured on this machine's runs (gz/perf.py)."""
    app = request.app
    with app.state.db.tx(write=False) as c:
        measured = perf.stats(c, app.state.cfg)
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
def download(request: Request, body: DownloadIn):
    try:
        return request.app.state.models.download(body.repo, body.path, body.role).as_dict()
    except FileRefused as e:
        raise refused(e) from e


@router.delete("/models/download/{role}/{name}")
def cancel(request: Request, role: str, name: str):
    try:
        request.app.state.models.cancel(role, name)
    except FileRefused as e:
        raise refused(e) from e
    return {"cancelled": name}


class ActivateIn(BaseModel):
    role: str
    name: str


@router.post("/models/activate")
async def activate(request: Request, body: ActivateIn):
    """Point the role's link at another file, and start that server again on it if it's running.

    Stop then start, not restart: the inbox's transient unit fixes the model path it was started with
    (scripts/inbox.sh), so only a fresh start reads the link again."""
    app = request.app
    if run_active(request):
        raise HTTPException(409, "A run is in progress. Wait for it to finish.")
    try:
        before = app.state.models.activate(body.role, body.name)
    except FileRefused as e:
        raise refused(e) from e
    srv, restarted = app.state.servers, False
    u = await asyncio.to_thread(srv.unit, body.role) if srv.managed and srv.unit_name(body.role) else None
    if u and u.loaded and u.active in ("active", "activating"):
        try:
            await srv.control(body.role, "stop", False)
            await srv.control(body.role, "start", False)
            restarted = True
        except ServerRefused as e:
            raise refused(e) from e
    return {"role": body.role, "name": body.name, "before": before, "restarted": restarted}


@router.delete("/models/{role}/{name}")
def delete(request: Request, role: str, name: str):
    try:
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
        did = await request.app.state.servers.set_reasoning(body.on, run_active(request))
    except ServerRefused as e:
        raise refused(e) from e
    return {"on": body.on, "result": did}


@router.put("/servers/{service}/profile")
async def set_profile(request: Request, service: str, body: ProfileIn):
    try:
        did = await request.app.state.servers.set_profile(service, body.profile, run_active(request))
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
