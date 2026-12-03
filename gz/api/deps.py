from __future__ import annotations

from datetime import datetime

from fastapi import HTTPException, Request

from ..config import Config
from ..db import Database
from ..time import parse_iso


def db(request: Request) -> Database:
    # A sync dependency and its handler can run on different worker threads. Hand the handler
    # the database so it gets its own thread's connection when it actually starts work.
    return request.app.state.db


def cfg(request: Request) -> Config:
    return request.app.state.cfg


def parse_asof(asof: str | None) -> datetime | None:
    if not asof:
        return None
    try:
        return parse_iso(asof)
    except ValueError as e:
        raise HTTPException(400, f"bad asof: {e}") from e
