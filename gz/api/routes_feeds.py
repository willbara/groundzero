"""Feed and folder CRUD, a real test fetch, and server-side OPML import."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException, Request

from .. import repo, settings
from ..db import Database
from ..ingest import clean, fulltext, opml
from ..ingest import fetch as ingest_fetch
from ..ingest.ssrf import UnsafeURL
from ..models import Feed, FeedCfg, Folder
from . import deps
from .state import feed_out

router = APIRouter(prefix="/api")
EDITABLE = {"name", "folder", "type", "country", "paused"}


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
        if not folder and not repo.list_folders(c):  # a new install has none yet: the first source makes one
            folder = opml.new_folder(c, clean.one_line(str(body.get("folder_name") or ""), 80) or "News").id
        elif not c.execute("SELECT 1 FROM folders WHERE id=?", (folder,)).fetchone():
            raise HTTPException(422, "no such folder")
        name = clean.one_line(str(body.get("name") or ""), 200) or opml.domain_of(url) or url
        f = Feed(id=opml.new_feed_id(c, url), folder=folder, name=name, domain=opml.domain_of(url),
                 url=url, type=clean.one_line(str(body.get("type") or ""), 40) or "Other",
                 country=(clean.one_line(str(body.get("country") or ""), 3) or "—").upper(), sort=repo.next_feed_sort(c))
        repo.upsert_feed(c, f)
        return feed_out(c, f, request.app.state.cfg)


@router.patch("/feeds/{feed_id}")
async def edit_feed(feed_id: str, request: Request, body: dict = Body(...)):
    db: Database = request.app.state.db
    url = None
    if "url" in body:  # a new address passes the same checks as a new feed's
        url = str(body["url"]).strip()
        old = repo.get_feed(db.conn, feed_id)
        if old and url != old.url:  # looked up before the transaction opens: it can take a while
            url = await _check_url(request, url)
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
        moved = upd.get("folder", f.folder) != f.folder
        now_feed_only = "cfg" in upd and upd["cfg"].ft == "feed" and f.cfg.ft != "feed"
        readdressed = url is not None and url != f.url
        new_site = False
        if readdressed:
            if c.execute("SELECT 1 FROM feeds WHERE url=? AND id<>?", (url, feed_id)).fetchone():
                raise HTTPException(409, "another source already has that address")
            upd |= {"url": url, "health": "ok", "note": ""}
            # on the same host the site stays as it was: an OPML file may have named one the address doesn't show
            if new_site := opml.domain_of(url) != opml.domain_of(f.url):
                upd |= {"domain": opml.domain_of(url), "video": False}
        f = f.model_copy(update=upd)
        repo.upsert_feed(c, f)
        if readdressed:
            repo.forget_feed_address(c, feed_id, new_site)
        elif now_feed_only:
            repo.update_feed_fetch_state(c, feed_id, etag=None, last_modified=None)
        if moved:
            repo.refile_feed_stories(c, f.id)
        request.app.state.bus.publish_threadsafe("feed.changed", {"id": f.id})
        return feed_out(c, f, request.app.state.cfg)


@router.delete("/feeds/{feed_id}")
def delete_feed(feed_id: str, request: Request, db: Database = Depends(deps.db)):
    """Remove a source and, with it, the articles that came from it."""
    with db.tx() as c:
        if not repo.get_feed(c, feed_id):
            raise HTTPException(404, "no such feed")
        n = repo.delete_feed(c, feed_id)
    request.app.state.bus.publish_threadsafe("feed.removed", {"id": feed_id})
    return {"id": feed_id, "deleted": True, "articles": n}


def _folder(c, folder_id: str) -> Folder:
    if f := next((f for f in repo.list_folders(c) if f.id == folder_id), None):
        return f
    raise HTTPException(404, "no such folder")


def _folder_name(c, body: dict, folder_id: str | None = None) -> str:
    """The name asked for, if no other folder has it (OPML import finds folders by name, ignoring case)."""
    name = clean.one_line(str(body.get("name") or ""), 80)
    if not name:
        raise HTTPException(422, "a folder needs a name")
    if any(f.name.casefold() == name.casefold() and f.id != folder_id for f in repo.list_folders(c)):
        raise HTTPException(409, "there is already a folder with that name")
    return name


@router.post("/folders")
def add_folder(request: Request, body: dict = Body(...), db: Database = Depends(deps.db)):
    with db.tx() as c:
        fo = opml.new_folder(c, _folder_name(c, body))
    request.app.state.bus.publish_threadsafe("folders.changed", {"id": fo.id})
    return fo.model_dump()


@router.patch("/folders/{folder_id}")
def rename_folder(folder_id: str, request: Request, body: dict = Body(...), db: Database = Depends(deps.db)):
    with db.tx() as c:
        fo = _folder(c, folder_id)
        fo = fo.model_copy(update={"name": _folder_name(c, body, folder_id)})
        repo.upsert_folder(c, fo)
    request.app.state.bus.publish_threadsafe("folders.changed", {"id": folder_id})
    return fo.model_dump()


@router.delete("/folders/{folder_id}")
def delete_folder(folder_id: str, request: Request, db: Database = Depends(deps.db)):
    """Only an empty one: sources are moved out first, one by one."""
    with db.tx() as c:
        _folder(c, folder_id)
        if c.execute("SELECT 1 FROM feeds WHERE folder_id=?", (folder_id,)).fetchone():
            raise HTTPException(409, "this folder still has sources: move them to another folder first")
        repo.delete_folder(c, folder_id)
        # its colour, rules and place go with it
        have = settings.load(c)
        if gone := {k: {i: v for i, v in have[k].items() if i != folder_id}
                    for k in ("folderTones", "folderRules") if folder_id in (have[k] or {})}:
            settings.save(c, gone)
        if folder_id in have["folderOrder"]:
            settings.save(c, {"folderOrder": [i for i in have["folderOrder"] if i != folder_id]})
    request.app.state.bus.publish_threadsafe("folders.changed", {"id": folder_id})
    return {"id": folder_id, "deleted": True}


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
    values = settings.load(c)
    ic = settings.ingest_cfg(cfg.ingest, values)
    fetcher = ingest_fetch.Fetcher(guard, ic.user_agent, ic.timeout_s)
    async with guard.client() as client:
        res = await fetcher.fetch(client, f.model_copy(update={"cfg": f.cfg.model_copy(update={"cond": False})}), None, None)
        out: dict[str, Any] = {"status": res.status, "ms": round(res.ms), "error": res.error, "items": len(res.entries)}
        if res.error or not res.entries:
            return out
        latest = max(res.entries, key=lambda e: e.published.timestamp() if e.published else 0)
        feed_only = f.cfg.ft == "feed" or values["fulltext"] == "feed"
        feed_text, full = ingest_fetch.entry_text(latest, feed_only)
        out["latest"] = {"title": latest.title, "url": latest.url, "chars": len(latest.summary),
                         "quality": ingest_fetch.quality.classify(latest.summary, False), "preview": latest.summary[:240]}
        if feed_only:
            out["fulltext"] = {"method": "feed content", "chars": len(feed_text),
                               "quality": ingest_fetch.quality.classify(feed_text, full),
                               "paywall": False, "note": ""}
            return out
        method = "selector" if f.cfg.ft == "selector" else "reader"
        ft = await fulltext.fetch_fulltext(client, fulltext.HostRateLimit(0), latest.url, method, f.cfg.sel,
                                           ingest_fetch.user_agent(f, ic.user_agent), ic.timeout_s)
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
