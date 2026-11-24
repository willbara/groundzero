"""FastAPI app factory and uvicorn entry: `uvicorn gz.server:app`."""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from .api import routes_state, routes_user
from .config import Config, get_config
from .db import Database


def create_app(cfg: Config | None = None, db: Database | None = None) -> FastAPI:
    cfg = cfg or get_config()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if getattr(app.state, "db", None) is None:
            app.state.db = Database(cfg.db_path)
        yield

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
    app.mount("/", StaticFiles(directory=cfg.web_dir, html=True), name="web")
    return app


app = create_app()
