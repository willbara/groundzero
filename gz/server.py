"""FastAPI app factory and uvicorn entry: `uvicorn gz.server:app`."""
from __future__ import annotations

import json
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from .api.state import demo_shape
from .config import Config, get_config
from .db import Database


def create_app(cfg: Config | None = None, db: Database | None = None) -> FastAPI:
    cfg = cfg or get_config()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.db = db or Database(cfg.db_path)
        yield

    app = FastAPI(title="Groundzero", lifespan=lifespan)
    app.state.cfg = cfg
    if db is not None:
        app.state.db = db

    @app.get("/api/healthz")
    def healthz():
        return {"ok": True}

    @app.get("/api/state")
    def state(request: Request):
        return JSONResponse(demo_shape(request.app.state.db.conn, cfg))

    @app.get("/data.js")
    def data_js(request: Request):
        # Phase 2 shim: the unchanged demo frontend reads window.GZ_DATA from data.js.
        body = "window.GZ_DATA = " + json.dumps(demo_shape(request.app.state.db.conn, cfg), ensure_ascii=False) + ";\n"
        return Response(body, media_type="application/javascript", headers={"Cache-Control": "no-store"})

    app.mount("/", StaticFiles(directory=cfg.web_dir, html=True), name="web")
    return app


app = create_app()
