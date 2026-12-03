from __future__ import annotations

from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.responses import JSONResponse

from .. import repo
from ..db import Database
from ..pipeline.runner import STAGES, Busy
from . import deps

router = APIRouter(prefix="/api")


@router.post("/runs")
async def start_run(request: Request, body: dict | None = Body(default=None)):
    """Start a run now. Body (optional): {"stages": [...], "force": bool, "wait": bool}. During a scheduled fetch the
    run starts when the fetch ends: 202 {"queued": true, "after": the fetch's run id}. 409 if a run is active."""
    body = body or {}
    stages = body.get("stages")
    if stages is not None and (not isinstance(stages, list) or set(stages) - set(STAGES)):
        raise HTTPException(422, f"stages must be a subset of {STAGES}")
    runner = request.app.state.runner
    try:
        if body.get("wait"):
            run_id = await runner.run("manual", stages, bool(body.get("force")))
        else:
            run_id = await runner.start("manual", stages, bool(body.get("force")))
    except Busy as e:
        if runner.active_trigger == "fetch" and not body.get("wait"):
            runner.queue_after_fetch("manual", stages, bool(body.get("force")))
            return JSONResponse({"queued": True, "after": runner.active}, status_code=202)
        raise HTTPException(409, str(e)) from e
    return repo.run_get(request.app.state.db.conn, run_id)


@router.get("/runs")
def list_runs(limit: int = 20, db: Database = Depends(deps.db)):
    return repo.runs_list(db.conn, min(max(limit, 1), 200))


@router.get("/runs/{run_id}")
def get_run(run_id: int, db: Database = Depends(deps.db)):
    with db.tx(write=False) as c:
        r = repo.run_get(c, run_id)
    if not r:
        raise HTTPException(404, "no such run")
    return r
