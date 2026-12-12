"""Getting data out and back in: the JSON export and its restore, the sources as OPML, and a database copy.
(OPML import is in routes_feeds.)"""
from __future__ import annotations

import asyncio
import os
import tempfile
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse

from .. import backup, backups, repo
from .. import settings as user_settings
from ..config import Config
from ..db import Database
from ..ingest import opml
from ..time import utc_now
from . import deps

router = APIRouter(prefix="/api")


def _attachment(name: str) -> dict[str, str]:
    return {"Content-Disposition": f'attachment; filename="{name}"'}


@router.get("/export")
def export(db: Database = Depends(deps.db)):
    """Settings, folders, sources and saved articles as one JSON file."""
    with db.tx(write=False) as c:
        data = backup.export_config(c)
    return JSONResponse(data, headers=_attachment("groundzero-config.json"))


@router.get("/export/opml")
def export_opml(db: Database = Depends(deps.db)):
    with db.tx(write=False) as c:
        data = opml.export(repo.list_folders(c), repo.list_feeds(c))
    return Response(data, media_type="text/x-opml", headers=_attachment("groundzero-sources.opml"))


@router.post("/restore")
async def restore(request: Request, apply: bool = False, settings: bool = False):
    """Body: a JSON export. Says what a restore would add and change; `apply=true` does it, and `settings=true` also
    replaces the settings that differ."""
    # Another site's page can post plain text here unasked, but not JSON: the browser would ask first and be refused.
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
        raise HTTPException(415, "send the export as application/json")
    raw = bytearray()
    async for chunk in request.stream():
        raw += chunk
        if len(raw) > backup.MAX_BYTES:
            raise HTTPException(413, "that file is too large")
    try:
        data = backup.read(bytes(raw))
    except backup.RestoreError as e:
        raise HTTPException(422, str(e)) from e
    report = backup.restore(request.app.state.db, data, apply, settings)
    if apply:
        request.app.state.bus.publish_threadsafe("folders.changed", {"id": None})  # other open pages catch up
    return {**report, "applied": apply}


@router.get("/backups")
def backups_status(db: Database = Depends(deps.db), cfg: Config = Depends(deps.cfg)):
    """Settings → Data → Backups: the folder (made if missing), the schedule, the last copy and the copies kept."""
    with db.tx(write=False) as c:
        values = user_settings.load(c)
        d = backups.folder(values["backupDir"])
        last = backups.last_copy(c, d)
        feeds = backups.has_feeds(c)
    zone = user_settings.zone(values, cfg.time.display_tz)
    err = backups.check_folder(d)
    copies = backups.list_copies(d)
    nxt = backups.next_slot(utc_now(), values["backupEvery"], values["backupAt"], zone)
    return {"dir": str(d), "default": str(backups.DEFAULT_DIR), "error": err or "", "every": values["backupEvery"],
            "at": values["backupAt"], "keep": values["backupKeep"], "zone": zone,
            "next": nxt.isoformat() if nxt else None, "feeds": feeds, "last": last,
            "copies": copies[:40], "count": len(copies), "checkedCount": sum(c["checksum"] == "ok" for c in copies),
            "totalBytes": sum(c["bytes"] for c in copies)}


@router.post("/backups")
async def backups_now(db: Database = Depends(deps.db)):
    """Take a copy now, with the folder and retention chosen in Settings. The result is shown on the page."""
    with db.tx(write=False) as c:
        values = user_settings.load(c)
    return await asyncio.to_thread(backups.run_now, db, values)


@router.get("/backup")
def database_copy(db: Database = Depends(deps.db), cfg: Config = Depends(deps.cfg)):
    """A copy of the whole database. Pictures are files beside it and aren't included."""
    handle, name = tempfile.mkstemp(prefix=".download-", suffix=".db", dir=db.path.parent)  # beside it: same disk
    os.close(handle)
    copy = Path(name)
    try:
        backup.copy_database(db.path, copy)
        f = copy.open("rb")
    finally:
        copy.unlink(missing_ok=True)  # the open file keeps its contents until sent; nothing is left behind

    def chunks():
        with f:
            while block := f.read(1 << 20):
                yield block

    with db.tx(write=False) as c:
        zone = user_settings.zone(user_settings.load(c), cfg.time.display_tz)
    stamp = utc_now().astimezone(ZoneInfo(zone)).strftime("%Y-%m-%d-%H%M")
    return StreamingResponse(chunks(), media_type="application/vnd.sqlite3",
                             headers=_attachment(f"groundzero-{stamp}.db"))
