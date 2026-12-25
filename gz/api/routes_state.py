from __future__ import annotations

import re
from datetime import timedelta
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse

from .. import memory, repo
from ..config import Config
from ..db import Database
from ..ingest import icons, images
from ..llm.client import LLMError
from ..pipeline import extract, facts_job, refresh
from ..time import parse_iso, to_iso, utc_now
from . import deps
from .state import (
    PREVIEW_CHARS,
    closest_articles,
    derived_payload,
    full_state,
    full_texts,
    snapshot,
    storage,
)

router = APIRouter(prefix="/api")


@router.get("/healthz")
def healthz():
    return {"ok": True}


def _picture(folder: Path, name: str, pattern: re.Pattern, media_type: str) -> FileResponse:
    """A stored picture. A name is made from the file's content, so a browser may keep it."""
    path = folder / name
    if not pattern.fullmatch(name) or not path.is_file():
        raise HTTPException(404, "no such picture")
    return FileResponse(path, media_type=media_type, headers={
        "Cache-Control": "private, max-age=31536000, immutable", "X-Content-Type-Options": "nosniff"})


@router.get("/images/{name}")
def headline_image(name: str, db: Database = Depends(deps.db)):
    return _picture(images.directory(db.path), name, images.NAME, "image/jpeg")


@router.get("/icons/{name}")
def source_icon(name: str, db: Database = Depends(deps.db)):
    return _picture(icons.directory(db.path), name, icons.NAME, "image/png")


@router.get("/storage")
def storage_use(db: Database = Depends(deps.db)):
    with db.tx(write=False) as c:
        return storage(c, db.path)


@router.get("/storage/old")
def storage_old(days: int = Query(ge=1, le=3650), db: Database = Depends(deps.db)):
    """How many articles "Delete old articles" would delete now, for its confirmation."""
    with db.tx(write=False) as c:
        return {"days": days, "articles": len(repo.old_articles(c, utc_now() - timedelta(days=days)))}


@router.get("/state")
def state(request: Request, asof: str | None = None,
          db: Database = Depends(deps.db), cfg: Config = Depends(deps.cfg), defer_previews: bool = False):
    with db.tx(write=False) as c:
        out = full_state(c, cfg, deps.parse_asof(asof), defer_previews=defer_previews)
    sch = getattr(request.app.state, "scheduler", None)
    runner = getattr(request.app.state, "runner", None)
    on = bool(sch and sch.task)
    out["scheduler"] = on  # False: runs start only from Run now ([server] scheduler, or a frozen-clock database)
    out["nextRun"] = to_iso(sch.next_at) if on and sch.next_at else None  # the next fetch
    out["nextExtract"] = to_iso(sch.extract_at) if on and sch.extract_at else None  # the next whole run of its own
    out["activeRun"] = runner.active if runner else None
    out["activeTrigger"] = runner.active_trigger if runner else None
    # Returned as is: FastAPI would first walk all ~6 MB of the dict to make it JSON-safe, which costs more than the
    # encoding itself, and nothing here needs that (every value is already a str, number, bool, list or dict).
    resp = JSONResponse(out)  # encoded here: the dict and the build's working memory are garbage after this
    del out
    memory.trim()  # about 2 ms; without it the build's peak (several builds at once after a run) stays held
    return resp


@router.get("/articles/text")
def article_text(ids: str, db: Database = Depends(deps.db), preview: bool = False):
    """Return {id: text} for up to 500 article IDs. `preview` limits each to the snapshot preview length."""
    try:
        want = [int(x) for x in ids.split(",")]
    except ValueError:
        raise HTTPException(422, "ids must be article numbers") from None
    if len(want) > 500:
        raise HTTPException(422, "at most 500 ids at a time")
    with db.tx(write=False) as c:
        texts = full_texts(c, want)
    return {aid: text[:PREVIEW_CHARS] for aid, text in texts.items()} if preview else texts


@router.get("/derived")
def derived(asof: str | None = None, db: Database = Depends(deps.db)):
    """Server-owned story values (indep, copyOf, tier, lead, post-gate facts) and totals, as of an instant."""
    with db.tx(write=False) as c:
        snap = snapshot(c, deps.parse_asof(asof))
    return derived_payload(snap)


@router.get("/stories/{story_id}/closest")
def closest(story_id: str, feeds: str, asof: str | None = None,
            db: Database = Depends(deps.db), cfg: Config = Depends(deps.cfg)):
    """`feeds`: up to 200 feed ids, comma-separated. Each one's nearest article to a story it isn't in."""
    want = list(dict.fromkeys(f for f in feeds.split(",") if f))
    if len(want) > 200:
        raise HTTPException(422, "at most 200 feeds at a time")
    with db.tx(write=False) as c:
        return closest_articles(c, cfg.embed.name, story_id, want, deps.parse_asof(asof))


@router.post("/stories/{story_id}/extract")
async def extract_now(story_id: str, request: Request, asof: str | None = None):
    """On-demand extraction ("extract now") with the chat model. Does not count toward the daily cap."""
    db: Database = request.app.state.db
    c = db.conn
    at = deps.parse_asof(asof)
    snap = snapshot(c, at)
    if snap.settings.get("provider") == "off":
        raise HTTPException(409, "the LLM is switched off (Settings → Model)")
    d = snap.result.stories.get(story_id)
    if d is None:
        raise HTTPException(404, "no such story (or no articles yet)")
    lines: list[str] = []
    bus = request.app.state.bus

    def progress(frac: float, step: str) -> None:  # the page's "Extracting facts…" bar (live.js)
        bus.publish("extract.progress", {"id": story_id, "progress": round(frac, 3), "step": step})

    try:
        jobs = await facts_job.extract_now(db, request.app.state.llm, request.app.state.cfg, snap.settings, d,
                                           repo.list_feeds(c), lambda html, level="info": lines.append(html), progress)
    except LLMError as e:
        raise HTTPException(503, f"model server unavailable: {e}") from e
    except facts_job.SourceRemoved as e:
        raise HTTPException(409, str(e)) from e
    if not jobs:
        raise HTTPException(502, "; ".join(lines) or "extraction failed")
    out = derived_payload(snapshot(c, at))
    out["log"] = lines
    return out


# "Has this story moved?": the share of the bar each part takes
DOWNLOAD_SHARE, READ_FROM = 0.35, 0.4


def _story_to_refresh(db: Database, story_id: str, at):
    with db.tx(write=False) as c:
        snap = snapshot(c, at)
        d = snap.result.stories.get(story_id)
        if d is None:
            raise HTTPException(404, "no such story (or no articles yet)")
        return snap.settings, d, {f.id: f for f in repo.list_feeds(c)}, facts_job.paywall_hint(db)


@router.get("/stories/{story_id}/refresh")
def refresh_plan(story_id: str, asof: str | None = None, db: Database = Depends(deps.db)):
    """Count the pages Refresh all can fetch in this story's current window."""
    settings, d, feeds, hint = _story_to_refresh(db, story_id, deps.parse_asof(asof))
    return {"pages": len(refresh.readable(d.arts, feeds, settings, hint, all_articles=True))}


@router.post("/stories/{story_id}/refresh")
async def refresh_story(story_id: str, request: Request, asof: str | None = None,
                        all_articles: bool = False, expected_pages: int | None = None):
    """Download the story's articles again; if their text changed or articles joined since it was read, read it again
    from its newest development and follow it from now on (pipeline/refresh.py). Returns the derived payload and
    `refresh`: {tried, changed, failed, joined, moved, read}. With the model off it only downloads."""
    db: Database = request.app.state.db
    c = db.conn
    at = deps.parse_asof(asof)
    settings, d, feeds, hint = _story_to_refresh(db, story_id, at)
    bus, cfg, llm = request.app.state.bus, request.app.state.cfg, request.app.state.llm

    def progress(frac: float, step: str) -> None:  # the reader's bar (live.js extract.progress)
        bus.publish("extract.progress", {"id": story_id, "progress": round(frac, 3), "step": step})

    arts = refresh.readable(d.arts, feeds, settings, hint, all_articles=all_articles)
    if all_articles and (not arts or len(arts) != expected_pages):
        raise HTTPException(409, "The number of available pages changed. Check it again before refreshing.")
    got = await refresh.download_again(
        db, cfg, settings, request.app.state.runner.guard(), arts, feeds,
        lambda done, total: progress(DOWNLOAD_SHARE * done / max(1, total), f"Downloading articles again · {done} of {total}"),
        all_articles=all_articles)
    with db.tx() as t:
        repo.mark_refreshed(t, story_id, utc_now())
    if got.changed:
        progress(DOWNLOAD_SHARE, "Updating the story")
        try:
            await llm.embedder.ensure(db, got.changed)
        except LLMError:
            pass  # the next run makes them; the story is read from what is stored
    snap = snapshot(c, at)
    d = snap.result.stories.get(story_id) or d
    meta = repo.story_fact_meta(c).get(story_id)
    since = parse_iso(meta["created_at"]) if meta else None
    joined = sum(1 for a in d.arts if since and a.first_seen_at and a.first_seen_at > since)
    newest = facts_job.chosen_articles(c, d, feeds, hint, cfg.embed.name, latest=True)[0]
    busiest = facts_job.chosen_articles(c, d, feeds, hint, cfg.embed.name)[0]
    report = {"tried": got.tried, "changed": len(got.changed), "failed": got.failed, "joined": joined,
              "moved": {a.id for a in newest} != {a.id for a in busiest}, "read": False, "summary": False}
    if snap.settings.get("provider") != "off" and newest and extract.signature(newest) != (meta["sig"] if meta else None):
        with db.tx() as t:
            repo.follow(t, story_id)
        lines: list[str] = []
        try:
            jobs = await facts_job.extract_now(
                db, llm, cfg, snap.settings, d, list(feeds.values()), lambda html, level="info": lines.append(html),
                lambda frac, step: progress(READ_FROM + (1 - READ_FROM) * frac, step), follow=True)
        except LLMError as e:
            raise HTTPException(503, f"model server unavailable: {e}") from e
        except facts_job.SourceRemoved as e:
            raise HTTPException(409, str(e)) from e
        if not jobs:
            raise HTTPException(502, "; ".join(lines) or "extraction failed")
        report["read"] = True
    elif meta and snap.settings.get("provider") != "off":  # not read again: its summary may be missing or out of date
        progress(READ_FROM, "Writing the summary")
        report["summary"] = await facts_job.remake_summary(db, llm, cfg, snap.settings, d, list(feeds.values()))
    progress(1.0, "Done")
    out = derived_payload(snapshot(c, at))
    out["refresh"] = report
    return out


@router.get("/digest.html", response_class=HTMLResponse)
def digest_html(db: Database = Depends(deps.db), cfg: Config = Depends(deps.cfg)):
    """Static HTML digest (no JavaScript), e.g. to save or mail."""
    from ..export import digest_html as render
    with db.tx(write=False) as c:
        html = render(c, cfg)
    return HTMLResponse(html, headers={"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'"})
