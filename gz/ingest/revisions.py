"""Edits: when a re-fetch shows a known URL with a changed headline or summary, record a revision.
This replaces the pre-recorded `edits` in the fixture; the UI's word diff renders old vs new."""
from __future__ import annotations

import re
import sqlite3
from datetime import datetime

from .. import repo
from ..models import Edit
from . import quality

_WS = re.compile(r"\s+")


def _same(a: str, b: str) -> bool:
    return _WS.sub(" ", a or "").strip() == _WS.sub(" ", b or "").strip()


def record(c: sqlite3.Connection, row: sqlite3.Row, title: str, summary: str, now: datetime) -> list[Edit]:
    """Compare a stored article row with fresh feed values; write revisions and update the article."""
    edits: list[Edit] = []
    if title and not _same(row["title"], title):
        edits.append(Edit(article_id=row["id"], field="title", old=row["title"], new=title, seen_at=now))
    if summary and not _same(row["summary"], summary):
        edits.append(Edit(article_id=row["id"], field="text", old=row["summary"], new=summary, seen_at=now))
    if not edits:
        return []
    for e in edits:
        repo.add_revision(c, e)
    cols = {}
    if any(e.field == "title" for e in edits):
        cols["title"] = title
    if any(e.field == "text" for e in edits):
        cols["summary"] = summary
        if row["text_quality"] != "F":  # no full text: the stored text is the summary, so it follows the edit
            cols["text"] = summary
            cols["text_quality"] = quality.classify(summary, False)
    repo.update_article(c, row["id"], **cols)
    return edits
