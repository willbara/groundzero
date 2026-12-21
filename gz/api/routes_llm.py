from __future__ import annotations

import asyncio
import os
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from .. import chatapi, repo
from .. import settings as user_settings
from ..config import ROOT, place_of
from ..llm.services import using
from ..pipeline.runner import Busy
from ..servers import ACTIONS, SERVICES, Refused

router = APIRouter(prefix="/api")


@router.get("/llm/status")
async def llm_status(request: Request):
    """Real health of the chat server in use and the embed server: model, n_ctx, slots, latency. Backs "Test connection"."""
    with request.app.state.db.tx(write=False) as c:
        llm = using(request.app.state.llm, user_settings.load(c))
    chat, emb = await asyncio.gather(llm.chat.status(), llm.embed_client.status())
    return {"chat": chat.as_dict(), "embed": {**emb.as_dict(), "name": llm.embedder.model}}


def _model_bytes(path: str) -> int | None:
    """Size of the model file the server loads (a symlink is followed), or None if it isn't there."""
    p = Path(os.path.expanduser(path))
    try:
        return (p if p.is_absolute() else ROOT / p).resolve().stat().st_size
    except OSError:
        return None


async def _api_server(app, ask: bool) -> dict:
    """The API server as the page may know it: whether there is a token, never the token. `ask`: whether it answers."""
    a, client = app.state.cfg.chat_api, app.state.llm.api
    return {"ready": a.ready, "url": a.url, "host": urlsplit(a.url).netloc, "model": a.model, "token": bool(a.key),
            "place": place_of(a.url) if a.url else "",
            "health": (await client.status()).as_dict() if ask and client else None}


class ChatApiIn(BaseModel):
    url: str
    model: str
    key: str | None = None   # None keeps the saved token, "" is no token


@router.put("/chat-api")
async def save_chat_api(request: Request, body: ChatApiIn):
    """Settings → Model → API server → Edit. In use at once, without a restart."""
    app = request.app
    try:
        async with app.state.runner.reserve_idle():
            new = chatapi.changed(app.state.cfg.chat_api, body.url, body.model, body.key)
            await asyncio.to_thread(chatapi.save, new)
            app.state.cfg.chat_api = new
            app.state.llm.api = app.state.llm.api.renewed(new)
    except chatapi.Refused as e:
        raise HTTPException(422, str(e)) from None
    except Busy as e:
        raise HTTPException(409, "A run is in progress. Save this when it ends.") from e
    return await _api_server(app, True)


@router.get("/servers")
async def servers(request: Request, fresh: bool = False):
    """Settings → Model's server rows (gz/servers.py): each server's health, its systemd unit, and what may be done."""
    app = request.app
    cfg, srv, llm = app.state.cfg, app.state.servers, app.state.llm
    chat, emb = await asyncio.gather(llm.chat.status(), llm.embed_client.status())
    units = await asyncio.gather(*(asyncio.to_thread(srv.unit, s) for s in SERVICES))
    unit = dict(zip(SERVICES, units, strict=True))
    profiles = dict(zip(("chat", "embed"), await asyncio.gather(*(asyncio.to_thread(srv.profile, s) for s in ("chat", "embed"))), strict=True))
    with app.state.db.tx(write=False) as c:
        since = repo.meta_get(c, "extract_since") or None
        until = repo.meta_get(c, "extract_until") or None
        us = user_settings.load(c)
        provider, chat_server = us.get("provider"), us.get("chatServer")
    run_active = app.state.runner.active is not None
    if fresh and llm.api:
        llm.api.forget_health()
    api = await _api_server(app, provider == "api_server")
    u = lambda s: unit[s].__dict__ if unit[s] else None  # noqa: E731

    def actions(s: str, answers: bool) -> list[str]:
        if not srv.managed or not srv.unit_name(s):
            return []
        # a unit that is up but whose model is still loading (or was just restarted) is running, not stopped
        up = answers or (unit[s] is not None and unit[s].active in ("active", "activating", "reloading"))
        if s == "app":
            return ["restart", "stop"] if up and unit[s] and unit[s].loaded else []
        return ["restart", "stop"] if up else ["start"]

    c, e = cfg.chat, cfg.embed
    reasoning = srv.reasoning()
    return {
        "managed": srv.managed, "runActive": run_active, "provider": provider, "extractSince": since, "extractUntil": until,
        "gpu": srv.gpu_available(), "chatServer": chat_server, "api": api,
        "services": [
            {"id": "app", "name": "Groundzero", "role": "Web app, scheduler and pipeline",
             "url": f"http://{cfg.server.host}:{cfg.server.port}", "health": {"ok": True, "state": "ok"},
             "unit": u("app"), "process": srv.app_process(), "start": srv.app_start(), "actions": actions("app", True)},
            {"id": "chat", "name": chat.model or c.name or "Chat model", "role": "Extracts facts and checks matched groups",
             "url": c.url, "health": chat.as_dict(), "unit": u("chat"), "actions": actions("chat", chat.state != "down"),
             "profile": profiles["chat"], "model_bytes": _model_bytes(c.model), "reasoning": reasoning,
             "config": {"Context": c.ctx, "Parallel slots": c.parallel, "Threads": c.threads, "Max output": c.max_tokens,
                        "Temperature": c.temperature, "Seed": c.seed, "Thinking": "on" if reasoning["on"] else "off",
                        "Prompt": c.prompt}},
            {"id": "embed", "name": (llm.embedder.model or e.name).removesuffix("-spm"),
             "role": "Groups similar articles and facts", "url": e.url, "health": emb.as_dict(), "unit": u("embed"),
             "profile": profiles["embed"], "model_bytes": _model_bytes(e.model),
             "actions": actions("embed", emb.state != "down"),
             "config": {"Context": e.ctx, "Threads": e.threads, "Batch": e.batch, "Pooling": e.pooling}},
        ],
    }


@router.post("/servers/{service}/{action}")
async def control(request: Request, service: str, action: str):
    """Start, stop or restart one of the app's servers. 409 with the reason when it isn't allowed now."""
    if service not in SERVICES or action not in ACTIONS:
        raise HTTPException(404, f"no such server action: {service} {action}")
    try:
        srv = request.app.state.servers
        async with srv.model_lock:
            did = await srv.control(service, action, request.app.state.runner.active is not None)
    except Refused as e:
        raise HTTPException(409, str(e)) from e
    return {"service": service, "action": action, "result": did}


@router.get("/bench")
def bench():
    """The latest model benchmark from scripts/bench.py (tests/golden/bench/latest.json), if any."""
    import json

    from ..config import bench_file
    p = bench_file()
    if not p.exists():
        return {"rows": [], "missing": True}
    return json.loads(p.read_text())
