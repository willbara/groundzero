"""Per-user state kept on the server: settings, bookmarks, read state."""
from __future__ import annotations

from fastapi import APIRouter, Body, Depends, HTTPException

from .. import repo
from .. import settings as user_settings
from ..db import Database
from . import deps

router = APIRouter(prefix="/api")


@router.get("/settings")
def get_settings(db: Database = Depends(deps.db)):
    return user_settings.load(db.conn)


@router.put("/settings")
def put_settings(values: dict = Body(...), db: Database = Depends(deps.db)):
    try:
        with db.tx() as c:
            user_settings.save(c, values)
    except user_settings.SettingsError as e:
        raise HTTPException(422, str(e)) from e
    return user_settings.load(db.conn)


@router.post("/settings/reset")
def reset_settings(expected: dict = Body(...), db: Database = Depends(deps.db)):
    """Reset only the fields listed in the confirmation, provided their old values still match."""
    with db.tx() as c:
        current = user_settings.load(c)
        if any(k not in current or current[k] != v for k, v in expected.items()):
            raise HTTPException(409, "Settings changed. Review them before resetting.")
        if expected.get("provider") == "off":
            raise HTTPException(422, "Reset cannot turn the model on.")
        return user_settings.save(c, {k: user_settings.DEFAULTS[k] for k in expected})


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
def list_bookmarks(db: Database = Depends(deps.db)):
    return [{"id": r["article_id"], "savedAt": r["saved_at"]} for r in repo.bookmarks(db.conn)]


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
