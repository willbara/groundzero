from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, HTTPException

from .. import repo
from ..config import Config
from ..db import Database
from ..pipeline.extractive import extractive
from . import deps
from .state import demo_shape, derived_payload, full_state, snapshot

router = APIRouter(prefix="/api")


@router.get("/healthz")
def healthz():
    return {"ok": True}


@router.get("/state")
def state(asof: str | None = None, shape: str | None = None, c: sqlite3.Connection = Depends(deps.conn),
          cfg: Config = Depends(deps.cfg)):
    if shape == "demo":
        return demo_shape(c, cfg)
    return full_state(c, cfg, deps.parse_asof(asof))


@router.get("/derived")
def derived(asof: str | None = None, c: sqlite3.Connection = Depends(deps.conn)):
    """Server-owned story values (indep, copyOf, tier, lead, post-gate facts) and totals, as of an instant."""
    return derived_payload(snapshot(c, deps.parse_asof(asof)))


@router.post("/stories/{story_id}/extract")
def extract_now(story_id: str, asof: str | None = None, db: Database = Depends(deps.db)):
    """On-demand extraction ("extract now"). Until a model is wired in (phase 6) this lifts sentences
    verbatim from the summaries and the result is labelled demo."""
    c = db.conn
    at = deps.parse_asof(asof)
    snap = snapshot(c, at)
    d = snap.result.stories.get(story_id)
    if d is None:
        raise HTTPException(404, "no such story (or no articles yet)")
    with db.tx() as t:
        if not d.facts:
            repo.save_proposals(t, story_id, extractive(d.arts, d.copy_of))
        repo.set_story_extracted(t, story_id, None, on_demand=True)
    return derived_payload(snapshot(c, at))
