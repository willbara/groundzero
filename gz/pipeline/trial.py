"""A live trial of extraction (docs/research/TRIAL.md): which articles runs may send to the model, and a record of
every result.

On while the database has `extract_since` in `meta` (scripts/trial.py sets it). Runs then send the model only
articles first seen from that time, and before `extract_until` if that is set. "Extract facts" on a story is
not limited.

The record exists because a story's facts are replaced when it is extracted again. It holds article text, so it
stays beside the database (`data/<name>-trial/`, gitignored).
"""
from __future__ import annotations

import json
import logging
import sqlite3
from datetime import datetime
from pathlib import Path

from .. import repo
from ..db import Database
from ..models import Article
from ..time import parse_iso, to_iso, utc_now

log = logging.getLogger("gz.trial")

SINCE, UNTIL = "extract_since", "extract_until"


def window(c: sqlite3.Connection) -> tuple[datetime, datetime | None] | None:
    """(since, until) while a trial is on, else None."""
    since = repo.meta_get(c, SINCE)
    if not since:
        return None
    until = repo.meta_get(c, UNTIL)
    return parse_iso(since), parse_iso(until) if until else None


def allowed(a: Article, w: tuple[datetime, datetime | None]) -> bool:
    since, until = w
    seen = a.first_seen_at
    return seen is not None and seen >= since and (until is None or seen < until)


def directory(db_path: str | Path) -> Path:
    p = Path(db_path)
    return p.with_name(f"{p.stem}-trial")


def append(db_path: str | Path, name: str, row: dict) -> None:
    folder = directory(db_path)
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / name).open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def record(db: Database, job, shaped: dict, run_id: int | None, model: str, prompt: str, on_demand: bool) -> None:
    """Append one saved extraction: what the model was sent, what it said, and what was kept. Does nothing
    outside a trial, and never fails the run."""
    try:
        if window(db.conn) is None:
            return
        r = job.result
        append(db.path, "extractions.jsonl", {
            "at": to_iso(utc_now()), "run_id": run_id, "on_demand": on_demand, "story_id": r.story.id,
            "sig": job.sig, "model": model, "prompt": prompt,
            "story": {"title": r.story.title, "articles": len(r.story.arts), "outlets": len(r.story.feeds)},
            "skipped_feeds": r.skipped,
            "articles": [{
                "id": a.article.id, "feed": a.article.feed, "title": a.article.title, "text": a.article.text,
                "quality": a.article.quality, "published_at": to_iso(a.article.at),
                "first_seen_at": to_iso(a.article.first_seen_at) if a.article.first_seen_at else None,
                "tokens_in": a.tokens_in, "truncated": a.truncated, "ctx_cut": a.ctx_cut, "cut_off": a.cut_off,
                "error": a.error, "reused": a.reused, "prompt_tokens": a.prompt_tokens, "completion_tokens": a.completion_tokens,
                "prompt_ms": round(a.prompt_ms), "gen_ms": round(a.gen_ms), "items": a.items,
            } for a in r.articles],
            "rows": [{"article": x.get("article"), "kind": x["kind"], "status": x.get("status"),
                      "why": (x.get("info") or {}).get("why")} for x in job.rows],
            "facts": shaped,
        })
    except Exception:  # noqa: BLE001 - measuring must not lose the run's result
        log.exception("trial record failed")
