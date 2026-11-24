"""FastAPI app factory and uvicorn entry: `uvicorn gz.server:app`."""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from . import repo
from .api import routes_feeds, routes_llm, routes_runs, routes_state, routes_user
from .config import Config, get_config
from .db import Database
from .llm.services import LLM
from .llm.services import build as build_llm
from .pipeline.runner import Runner


def create_app(cfg: Config | None = None, db: Database | None = None, resolver=None, llm: LLM | None = None) -> FastAPI:
    cfg = cfg or get_config()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if getattr(app.state, "db", None) is None:
            app.state.db = Database(cfg.db_path)
        with app.state.db.tx() as c:
            repo.mark_stale_runs(c)
        app.state.llm = llm or build_llm(cfg)
        app.state.runner = Runner(app.state.db, cfg, resolver=resolver, services={"llm": app.state.llm})
        yield
        if app.state.runner.task and not app.state.runner.task.done():
            app.state.runner.task.cancel()
        await app.state.llm.aclose()

    app = FastAPI(title="Groundzero", lifespan=lifespan)
    app.state.cfg = cfg
    app.state.db = db

    @app.middleware("http")
    async def no_store_api(request, call_next):
        resp = await call_next(request)
        if request.url.path.startswith("/api/"):
            resp.headers["Cache-Control"] = "no-store"
        return resp

    app.include_router(routes_state.router)
    app.include_router(routes_user.router)
    app.include_router(routes_runs.router)
    app.include_router(routes_feeds.router)
    app.include_router(routes_llm.router)
    app.mount("/", StaticFiles(directory=cfg.web_dir, html=True), name="web")
    return app


app = create_app()
