"""Feed CRUD, a real test fetch, and server-side OPML import."""
from __future__ import annotations

import hashlib
import sqlite3
from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException, Request

from .. import repo
from ..db import Database
from ..ingest import clean, fulltext, opml
from ..ingest import fetch as ingest_fetch
from ..ingest.ssrf import UnsafeURL
from ..models import Feed, FeedCfg
from . import deps

router = APIRouter(prefix="/api")
EDITABLE = {"name", "folder", "type", "country", "paused"}


def fetch_summary(c: sqlite3.Connection, feed_id: str, n: int = 8) -> dict[str, Any]:
    rows = c.execute("SELECT status, ms, error, at FROM feed_fetch_log WHERE feed_id=? ORDER BY id DESC LIMIT ?",
                     (feed_id, n)).fetchall()
    if not rows:
        return {"n": 0}
    last = rows[0]
    return {"n": len(rows), "n304": sum(1 for r in rows if r["status"] == 304), "status": last["status"],
            "ms": last["ms"], "error": last["error"], "at": last["at"]}


def feed_out(c: sqlite3.Connection, f: Feed) -> dict:
    row = repo.feed_row(c, f.id)
    d = {"id": f.id, "name": f.name, "domain": f.domain, "url": f.url, "folder": f.folder, "type": f.type,
         "country": f.country, "health": f.health, "note": f.note, "paused": f.paused, "cfg": f.cfg.model_dump(),
         "fetch": fetch_summary(c, f.id), "next_try_at": row["next_try_at"], "last_ok_at": row["last_ok_at"]}
    if f.video:
        d["video"] = True
    return d


async def _check_url(request: Request, url: str) -> str:
    u = clean.safe_url(url)
    if not u:
        raise HTTPException(422, "feed URL must be http(s)")
    try:
        await request.app.state.runner.guard().check(u)
    except UnsafeURL as e:
        raise HTTPException(422, f"refused: {e}") from e
    return u


@router.post("/feeds")
async def add_feed(request: Request, body: dict = Body(...)):
    url = await _check_url(request, str(body.get("url", "")))
    db: Database = request.app.state.db
    with db.tx() as c:
        if c.execute("SELECT 1 FROM feeds WHERE url=?", (url,)).fetchone():
            raise HTTPException(409, "that feed is already here")
        folder = body.get("folder")
        if not c.execute("SELECT 1 FROM folders WHERE id=?", (folder,)).fetchone():
            raise HTTPException(422, "no such folder")
        name = clean.one_line(str(body.get("name") or ""), 200) or opml.domain_of(url) or url
        f = Feed(id="u" + hashlib.sha1(url.encode()).hexdigest()[:6], folder=folder, name=name, domain=opml.domain_of(url),
                 url=url, type=clean.one_line(str(body.get("type") or ""), 40) or "Other",
                 country=(clean.one_line(str(body.get("country") or ""), 3) or "—").upper(), sort=repo.next_feed_sort(c))
        repo.upsert_feed(c, f)
        return feed_out(c, f)


@router.patch("/feeds/{feed_id}")
async def edit_feed(feed_id: str, request: Request, body: dict = Body(...)):
    db: Database = request.app.state.db
    with db.tx() as c:
        f = repo.get_feed(c, feed_id)
        if not f:
            raise HTTPException(404, "no such feed")
        upd: dict[str, Any] = {}
        for k in EDITABLE & set(body):
            v = body[k]
            if k == "paused":
                upd[k] = bool(v)
            elif k == "folder":
                if not c.execute("SELECT 1 FROM folders WHERE id=?", (v,)).fetchone():
                    raise HTTPException(422, "no such folder")
                upd[k] = v
            else:
                upd[k] = clean.one_line(str(v), 3 if k == "country" else 200)
                if k == "country":
                    upd[k] = upd[k].upper() or "—"
        if "cfg" in body:
            if not isinstance(body["cfg"], dict):
                raise HTTPException(422, "cfg must be an object")
            try:
                upd["cfg"] = FeedCfg(**{**f.cfg.model_dump(), **body["cfg"]})
            except ValueError as e:
                raise HTTPException(422, f"bad cfg: {e}") from e
            if upd["cfg"].ft == "selector" and upd["cfg"].sel:
                try:
                    fulltext.css_to_xpath(upd["cfg"].sel)
                except ValueError as e:
                    raise HTTPException(422, str(e)) from e
        f = f.model_copy(update=upd)
        repo.upsert_feed(c, f)
        return feed_out(c, f)


@router.delete("/feeds/{feed_id}")
def delete_feed(feed_id: str, db: Database = Depends(deps.db)):
    with db.tx() as c:
        repo.delete_feed(c, feed_id)
    return {"id": feed_id, "deleted": True}


@router.post("/feeds/{feed_id}/test")
async def test_feed(feed_id: str, request: Request):
    """Fetch the feed now (unconditionally), then try full text on its latest item with the feed's method."""
    c = request.app.state.db.conn
    cfg = request.app.state.cfg
    f = repo.get_feed(c, feed_id)
    if not f:
        raise HTTPException(404, "no such feed")
    runner = request.app.state.runner
    guard = runner.guard()
    fetcher = ingest_fetch.Fetcher(guard, cfg.ingest.user_agent, cfg.ingest.timeout_s)
    async with guard.client() as client:
        res = await fetcher.fetch(client, f.model_copy(update={"cfg": f.cfg.model_copy(update={"cond": False})}), None, None)
        out: dict[str, Any] = {"status": res.status, "ms": round(res.ms), "error": res.error, "items": len(res.entries)}
        if res.error or not res.entries:
            return out
        latest = max(res.entries, key=lambda e: e.published.timestamp() if e.published else 0)
        feed_text = latest.content if f.cfg.ft == "feed" and len(latest.content) > len(latest.summary) else latest.summary
        out["latest"] = {"title": latest.title, "url": latest.url, "chars": len(latest.summary),
                         "quality": ingest_fetch.quality.classify(latest.summary, False), "preview": latest.summary[:240]}
        if f.cfg.ft == "feed":
            out["fulltext"] = {"method": "feed content", "chars": len(feed_text),
                               "quality": ingest_fetch.quality.classify(feed_text, feed_text is latest.content),
                               "paywall": False, "note": ""}
            return out
        method = "selector" if f.cfg.ft == "selector" else "reader"
        ft = await fulltext.fetch_fulltext(client, fulltext.HostRateLimit(0), latest.url, method, f.cfg.sel,
                                           ingest_fetch.user_agent(f, cfg.ingest.user_agent), cfg.ingest.timeout_s)
        out["fulltext"] = {"method": "Readability" if method == "reader" else "the selector", "chars": ft.chars,
                           "quality": ft.quality, "paywall": ft.paywall, "note": ft.note, "status": ft.status,
                           "preview": ft.text[:240]}
    return out


@router.post("/opml")
async def import_opml(request: Request):
    """Body: the OPML file (text/xml) or a multipart upload with field `file`."""
    ctype = request.headers.get("content-type", "")
    if ctype.startswith("multipart/"):
        form = await request.form()
        up = form.get("file")
        if up is None:
            raise HTTPException(422, "no file")
        data = await up.read()
    else:
        data = await request.body()
    try:
        outlines = opml.parse(data)
    except opml.OPMLError as e:
        raise HTTPException(422, str(e)) from e
    with request.app.state.db.tx() as c:
        st = opml.import_outlines(c, outlines)
    return {"added": len(st.added), "skipped": st.skipped, "invalid": st.invalid, "new_folders": st.new_folders,
            "feeds": st.added}
