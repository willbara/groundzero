"""FastAPI app factory and uvicorn entry: `uvicorn gz.server:app`."""
from __future__ import annotations

import asyncio
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.staticfiles import StaticFiles

from . import auth, backups, memory, repo
from . import settings as user_settings
from .api import (
    routes_data,
    routes_feeds,
    routes_groups,
    routes_llama,
    routes_llm,
    routes_models,
    routes_runs,
    routes_state,
    routes_user,
    sse,
)
from .api.sse import Bus
from .config import ROOT, Config, get_config
from .db import Database
from .ingest.fetch import next_fetch_at
from .keeper import ChatKeeper
from .llamabuilds import LlamaBuilds
from .llm.services import LLM
from .llm.services import build as build_llm
from .logs import attach_file
from .modelfiles import ModelFiles
from .pipeline.runner import Runner
from .pipeline.scheduler import Scheduler
from .servers import Servers


def create_app(cfg: Config | None = None, db: Database | None = None, resolver=None, llm: LLM | None = None,
               services: dict | None = None) -> FastAPI:
    cfg = cfg or get_config()
    memory.limit_arenas()  # before the server's threads start: each would otherwise keep its own malloc pool

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if getattr(app.state, "db", None) is None:
            app.state.db = Database(cfg.db_path)
        with app.state.db.tx() as c:
            repo.mark_stale_runs(c)
        if os.environ.get("GZ_LOG_FILE"):   # set by scripts/dev.sh; `python -m gz` sets this up itself
            attach_file(ROOT / os.environ["GZ_LOG_FILE"], cfg.server.log_level)
        app.state.llm = llm or build_llm(cfg)
        app.state.servers = Servers(cfg)
        app.state.models = ModelFiles(cfg)
        app.state.llama = LlamaBuilds(cfg)
        if embed_file := app.state.models.active()["embed"]:
            cfg.use_embed_file(embed_file)
            app.state.llm.embedder.expected_file = embed_file
        app.state.bus = Bus()
        app.state.bus.loop = asyncio.get_running_loop()

        def publish_run_event(event, value):
            if event == "run.done" and app.state.scheduler.task:
                app.state.scheduler.refresh_deadlines()
            app.state.bus.publish_threadsafe(event, value)

        # stages run in worker threads, so events must be handed to the loop thread-safely
        app.state.runner = Runner(app.state.db, cfg, resolver=resolver, emit=publish_run_event,
                                  services={"llm": app.state.llm, **(services or {})})
        app.state.scheduler = Scheduler(app.state.runner, lambda: user_settings.load(app.state.db.conn),
                                        lambda settings, now: next_fetch_at(app.state.db.conn, settings, now),
                                        last_run=lambda: repo.last_run_started(app.state.db.conn),
                                        resume=app.state.runner.resume_pending)
        frozen = repo.clock(app.state.db.conn)[1]
        app.state.keeper = ChatKeeper(app)
        app.state.copies = backups.Keeper(app.state.db, cfg)  # Settings → Data → Backups
        if cfg.server.scheduler and not frozen:
            app.state.scheduler.start()
            app.state.keeper.start()
            app.state.copies.start()
        yield
        await app.state.copies.stop()
        await app.state.keeper.stop()
        await app.state.models.close()
        await app.state.llama.close()
        await app.state.scheduler.stop()
        await app.state.runner.stop()
        await app.state.llm.aclose()
        app.state.db.fold_log()  # last: nothing above writes any more

    app = FastAPI(title="Groundzero", lifespan=lifespan)
    app.state.cfg = cfg
    app.state.db = db

    app.middleware("http")(auth.refuse_other_sites)
    if cfg.server.auth_token and cfg.server.auth_token.get_secret_value():
        app.middleware("http")(auth.middleware(cfg.server.auth_token.get_secret_value()))
    else:
        app.middleware("http")(auth.local_names_only)

    @app.middleware("http")
    async def no_store_api(request, call_next):
        resp = await call_next(request)
        path = request.url.path
        if path.startswith("/api/") and not (path.startswith(("/api/images/", "/api/icons/")) and resp.status_code == 200):
            resp.headers["Cache-Control"] = "no-store"
        return resp

    # Text compresses to about a third. The live-updates stream is left alone (text/event-stream is excluded).
    app.add_middleware(GZipMiddleware, minimum_size=1000, compresslevel=5)

    app.include_router(routes_state.router)
    app.include_router(routes_user.router)
    app.include_router(routes_data.router)
    app.include_router(routes_groups.router)
    app.include_router(routes_runs.router)
    app.include_router(routes_feeds.router)
    app.include_router(routes_llm.router)
    app.include_router(routes_models.router)
    app.include_router(routes_llama.router)
    app.include_router(sse.router)
    app.mount("/", StaticFiles(directory=cfg.web_dir, html=True), name="web")
    return app


app = create_app()
