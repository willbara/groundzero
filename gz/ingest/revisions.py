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


def record(c: sqlite3.Connection, row: sqlite3.Row, title: str, summary: str, now: datetime,
           *, feed_content: str | None = None) -> list[Edit]:
    """Compare a stored article row with fresh feed values; write revisions and update the article."""
    edits: list[Edit] = []
    if title and not _same(row["title"], title):
        edits.append(Edit(article_id=row["id"], field="title", old=row["title"], new=title, seen_at=now))
    if summary and not _same(row["summary"], summary):
        edits.append(Edit(article_id=row["id"], field="text", old=row["summary"], new=summary, seen_at=now))
    # Feed-only can fill a stored teaser, or update content previously stored from this feed.
    content_changed = bool(feed_content and (row["text_quality"] != "F" or not row["fulltext_at"]
                                            or row["fulltext_note"] == "feed content")
                           and not _same(row["text"], feed_content))
    for e in edits:
        repo.add_revision(c, e)
    cols = {}
    if any(e.field == "title" for e in edits):
        cols["title"] = title
    if any(e.field == "text" for e in edits):
        cols["summary"] = summary
        if row["text_quality"] != "F" and row["fulltext_note"] != "feed content":
            cols["text"] = summary
            cols["text_quality"] = quality.classify(summary, False)
    if content_changed:
        cols.update(text=feed_content, text_quality=quality.classify(feed_content, True), fulltext_note="feed content")
    if cols:
        repo.update_article(c, row["id"], **cols)
        if cols.get("title", row["title"]) != row["title"] or cols.get("text", row["text"]) != row["text"]:
            repo.forget_vectors(c, row["id"])
    return edits
