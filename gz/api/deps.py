from __future__ import annotations

import sqlite3
from datetime import datetime

from fastapi import HTTPException, Request

from ..config import Config
from ..db import Database
from ..time import parse_iso


def db(request: Request) -> Database:
    return request.app.state.db


def conn(request: Request) -> sqlite3.Connection:
    return request.app.state.db.conn


def cfg(request: Request) -> Config:
    return request.app.state.cfg


def parse_asof(asof: str | None) -> datetime | None:
    if not asof:
        return None
    try:
        return parse_iso(asof)
    except ValueError as e:
        raise HTTPException(400, f"bad asof: {e}") from e
