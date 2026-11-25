"""Per-user state that the demo kept in localStorage: settings, bookmarks, read state, export."""
from __future__ import annotations

import sqlite3

import httpx
from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.responses import JSONResponse

from .. import notify, repo
from .. import settings as user_settings
from ..config import Config, get_config
from ..db import Database
from ..time import to_iso, utc_now
from . import deps

router = APIRouter(prefix="/api")


def _settings_out(c: sqlite3.Connection, cfg: Config) -> dict:
    return {**user_settings.load(c), "api_key_set": user_settings.api_key_set(cfg)}


@router.get("/settings")
def get_settings(c: sqlite3.Connection = Depends(deps.conn), cfg: Config = Depends(deps.cfg)):
    return _settings_out(c, cfg)


@router.put("/settings")
def put_settings(values: dict = Body(...), db: Database = Depends(deps.db), cfg: Config = Depends(deps.cfg)):
    key = values.pop("apiKey", None)
    try:
        with db.tx() as c:
            user_settings.save(c, values)
    except user_settings.SettingsError as e:
        raise HTTPException(422, str(e)) from e
    if key is not None:
        if not isinstance(key, str) or len(key) > 400:
            raise HTTPException(422, "apiKey: expected a string")
        user_settings.write_api_key(key.strip())
        get_config.cache_clear()
    return _settings_out(db.conn, cfg)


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


@router.get("/export")
def export(c: sqlite3.Connection = Depends(deps.conn)):
    """Config and bookmarks as one JSON file. No secrets: the API key is never included."""
    s = user_settings.load(c)
    feeds = repo.list_feeds(c)
    saved = repo.bookmarks(c)
    arts = {r["article_id"]: a for r in saved if (a := repo.get_article(c, r["article_id"]))}
    body = {
        "app": "groundzero", "version": 2, "exported": to_iso(utc_now()), "settings": s,
        "folders": [{"id": f.id, "name": f.name, "tone": s["folderTones"].get(f.id, f.tone)} for f in repo.list_folders(c)],
        "feeds": [{"name": f.name, "domain": f.domain, "url": f.url, "folder": f.folder, "type": f.type,
                   "country": f.country, **f.cfg.model_dump()} for f in feeds],
        "bookmarks": [{"link": a.url, "h": a.title, "f": a.feed, "at": to_iso(a.at), "savedAt": r["saved_at"]}
                      for r in saved if (a := arts.get(r["article_id"]))],
    }
    return JSONResponse(body, headers={"Content-Disposition": 'attachment; filename="groundzero-config.json"'})


@router.post("/notify/test")
async def notify_test(request: Request):
    """Send a real test ping to the configured ntfy topic."""
    c = request.app.state.db.conn
    s = user_settings.load(c)
    topic = (s.get("ntfy") or "").strip()
    if not topic:
        raise HTTPException(422, "no ntfy topic set")
    base = request.app.state.cfg.notify.ntfy_base
    try:
        await notify.send(base, topic, "Groundzero test", "Test ping from Groundzero",
                          transport=request.app.state.runner.services.get("ntfy_transport"))
    except httpx.HTTPError as e:
        raise HTTPException(502, f"ntfy at {base} failed: {type(e).__name__} {e}"[:200]) from e
    return {"sent": True, "topic": topic, "base": base}
