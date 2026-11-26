"""Per-user state that the demo kept in localStorage: settings, bookmarks, read state."""
from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Body, Depends, HTTPException

from .. import repo
from .. import settings as user_settings
from ..db import Database
from . import deps

router = APIRouter(prefix="/api")


@router.get("/settings")
def get_settings(c: sqlite3.Connection = Depends(deps.conn)):
    return user_settings.load(c)


@router.put("/settings")
def put_settings(values: dict = Body(...), db: Database = Depends(deps.db)):
    try:
        with db.tx() as c:
            user_settings.save(c, values)
    except user_settings.SettingsError as e:
        raise HTTPException(422, str(e)) from e
    return user_settings.load(db.conn)


@router.put("/bookmarks/{article_id}")
def bookmark_on(article_id: int, db: Database = Depends(deps.db)):
    with db.tx() as c:
        if not repo.get_article(c, article_id):
            raise HTTPException(404, "no such article")
        repo.bookmark_set(c, article_id, True)
    return {"id": article_id, "saved": True}


@router.delete("/bookmarks/{article_id}")
def bookmark_off(article_id: int, db: Database = Depends(deps.db)):
    with db.tx() as c:
        repo.bookmark_set(c, article_id, False)
    return {"id": article_id, "saved": False}


@router.get("/bookmarks")
def list_bookmarks(c: sqlite3.Connection = Depends(deps.conn)):
    return [{"id": r["article_id"], "savedAt": r["saved_at"]} for r in repo.bookmarks(c)]


@router.post("/read/{story_id}")
def mark_read(story_id: str, db: Database = Depends(deps.db)):
    with db.tx() as c:
        repo.read_set(c, story_id, True)
    return {"id": story_id, "read": True}


@router.delete("/read/{story_id}")
def mark_unread(story_id: str, db: Database = Depends(deps.db)):
    with db.tx() as c:
        repo.read_set(c, story_id, False)
    return {"id": story_id, "read": False}
