"""Grouping: a reader's report on a matched group, the health figures, and the join record of one story."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .. import groups
from ..db import Database
from ..time import utc_now
from . import deps

router = APIRouter(prefix="/api")


class Line(BaseModel):
    o: str = Field(max_length=200)
    t: str = Field(max_length=2000)


class ReportIn(BaseModel):
    story: str = Field(max_length=200)
    lines: list[Line] = Field(max_length=groups.MAX_LINES)
    reason: str = Field(max_length=40)


@router.post("/groups/report")
def report_group(body: ReportIn, db: Database = Depends(deps.db)):
    try:
        with db.tx() as c:
            key = groups.record(c, body.story, [x.model_dump() for x in body.lines], body.reason, utc_now())
    except groups.ReportError as e:
        raise HTTPException(422, str(e)) from e
    return {"ok": True, "key": key}


@router.get("/groups/health")
def group_health(db: Database = Depends(deps.db)):
    with db.tx(write=False) as c:
        return groups.health(c, utc_now())


@router.get("/stories/{story_id}/grouping")
def story_grouping(story_id: str, db: Database = Depends(deps.db)):
    """Developer tools: each article's join score and the rule it joined by. Nothing is changed."""
    with db.tx(write=False) as c:
        try:
            return groups.grouping(c, story_id)
        except LookupError as e:
            raise HTTPException(404, f"no story {story_id}") from e
