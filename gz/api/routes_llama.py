"""Settings → Model's llama.cpp build (gz/llamabuilds.py): what each side runs, the releases on GitHub, installing one,
choosing one and removing one. 409 with the reason when something isn't allowed now."""
from __future__ import annotations

import asyncio
import logging
import subprocess

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from ..llamabuilds import PROFILES
from ..llamabuilds import Refused as BuildRefused
from ..pipeline.runner import Busy
from ..servers import Refused as ServerRefused

router = APIRouter(prefix="/api/llama")
log = logging.getLogger("gz.llama")


def refused(e: Exception) -> HTTPException:
    return HTTPException(409, str(e))


@router.get("")
async def listing(request: Request):
    return await asyncio.to_thread(request.app.state.llama.listing)


@router.get("/releases")
async def releases(request: Request, refresh: bool = False):
    try:
        return {"releases": await request.app.state.llama.releases(refresh)}
    except BuildRefused as e:
        raise refused(e) from e


class InstallIn(BaseModel):
    tag: str
    profile: str
    vulkan: bool = False


@router.post("/install")
async def install(request: Request, body: InstallIn):
    try:
        return request.app.state.llama.install(body.tag.strip().lower(), body.profile, vulkan=body.vulkan).as_dict()
    except BuildRefused as e:
        raise refused(e) from e


@router.delete("/install/{build}")
async def cancel(request: Request, build: str):
    try:
        await request.app.state.llama.cancel(build)
    except BuildRefused as e:
        raise refused(e) from e
    return {"cancelled": build}


@router.delete("/builds/{build}")
async def remove(request: Request, build: str):
    try:
        await asyncio.to_thread(request.app.state.llama.remove, build)
    except BuildRefused as e:
        raise refused(e) from e
    return {"removed": build}


class SelectIn(BaseModel):
    build: str | None   # an installed build, or null for the one config/models.toml names


@router.put("/{profile}")
async def select(request: Request, profile: str, body: SelectIn):
    """Run this side on another build. The servers on that side start again on it; if one won't start, the old
    choice comes back (as a model switch does)."""
    if profile not in PROFILES:
        raise HTTPException(404, f"no such side: {profile}")
    app = request.app
    try:
        async with app.state.servers.model_lock, app.state.runner.reserve_idle():
            return {"profile": profile, "build": body.build, "restarted": await _switch(app, profile, body.build)}
    except (Busy, BuildRefused, ServerRefused, OSError, subprocess.TimeoutExpired) as e:
        raise refused(e) from e


async def _up(client, seconds: int = 90) -> bool:
    try:
        async with asyncio.timeout(seconds):
            while not (await client.status()).ok:
                await asyncio.sleep(0.5)
        return True
    except TimeoutError:
        return False


async def _switch(app, profile: str, build: str | None) -> list[str]:
    builds, srv, llm = app.state.llama, app.state.servers, app.state.llm
    before = await asyncio.to_thread(builds.selected, profile)
    if build is not None and not (builds.dir / build / "llama-server").is_file():
        raise BuildRefused(f"{build} isn't installed")
    running = []
    for role, client in (("chat", llm.chat), ("embed", llm.embed_client)):
        if await asyncio.to_thread(srv.profile, role) != profile:
            continue
        u = await asyncio.to_thread(srv.unit, role)
        if u and u.loaded and u.active in ("active", "activating", "reloading"):
            running.append((role, client))
        elif (await client.status()).state != "down":
            raise ServerRefused(f"Stop the {role} server running outside Groundzero before choosing another build.")
    if running and not srv.managed:
        raise ServerRefused("This server is not run by systemd here, so it can't be restarted from the page.")
    builds.select(profile, build)
    done = []
    try:
        for role, client in running:
            await srv.control(role, "restart", False)
            done.append(role)
            if not await _up(client):
                raise ServerRefused(f"The {role} server didn't start on {build or 'the default build'}. See its log under Model servers.")
    except (Exception, asyncio.CancelledError):
        builds.select(profile, before)
        for role, client in running[:len(done)]:
            try:
                await srv.control(role, "restart", False)
                await _up(client)
            except (ServerRefused, OSError, subprocess.TimeoutExpired):
                log.exception("could not restart the %s server on its previous build", role)
        raise
    return done
