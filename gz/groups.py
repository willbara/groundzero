"""Grouping, as a reader sees it: a "This group is wrong" report on one matched group, the health figures for the
groups on the pages, and the join record behind one story (for developer tools only).

A report is keyed by groupcheck.key(lines): the same two lines are the same group, however the story is rebuilt.
"""
from __future__ import annotations

import json
import sqlite3
from collections.abc import Sequence
from datetime import datetime, timedelta

from .pipeline import groupcheck
from .time import to_iso

REASONS = {
    "different_story": "Different story",
    "partly_same": "Only partly the same fact",
    "other": "Something else",
}
WINDOW_DAYS = 30
MAX_LINES = 50


class ReportError(ValueError):
    """A report that cannot be recorded: unknown reason, no lines, or a story that is not there."""


def record(c: sqlite3.Connection, story_id: str, lines: Sequence[dict], reason: str, at: datetime) -> str:
    if reason not in REASONS:
        raise ReportError(f"reason must be one of {', '.join(REASONS)}")
    clean = [{"o": str(x["o"]), "t": str(x["t"])} for x in lines]
    if not clean or len(clean) > MAX_LINES:
        raise ReportError(f"a group has 1 to {MAX_LINES} lines")
    if c.execute("SELECT 1 FROM stories WHERE id=?", (story_id,)).fetchone() is None:
        raise ReportError(f"no story {story_id}")
    key = groupcheck.key(clean)
    c.execute("INSERT INTO group_reports(group_key, story_id, reason, at) VALUES(?,?,?,?)",
              (key, story_id, reason, to_iso(at)))
    return key


def health(c: sqlite3.Connection, now: datetime) -> dict:
    """Over the last WINDOW_DAYS: matched groups on the pages (stories active in that time), and how many were reported."""
    since = to_iso(now - timedelta(days=WINDOW_DAYS))
    shown: set[str] = set()
    for (raw,) in c.execute("SELECT sf.facts FROM story_facts sf JOIN stories s ON s.id = sf.story_id "
                            "WHERE s.last_at >= ?", (since,)):
        for row in json.loads(raw).get("shared", []):
            shown.add(groupcheck.key(row.get("lines", [])))
    reported = {r[0] for r in c.execute("SELECT DISTINCT group_key FROM group_reports WHERE at >= ?", (since,))}
    reasons = {r["reason"]: r["n"] for r in c.execute(
        "SELECT reason, COUNT(*) AS n FROM group_reports WHERE at >= ? GROUP BY reason", (since,))}
    recent = c.execute("SELECT COUNT(*) AS n, COUNT(DISTINCT story_id) AS s FROM group_reports WHERE at >= ?",
                       (since,)).fetchone()
    total = c.execute("SELECT COUNT(*) FROM group_reports").fetchone()[0]
    return {
        "days": WINDOW_DAYS,
        "groups_shown": len(shown),
        "groups_reported": len(shown & reported),
        "reports": recent["n"],
        "stories_reported": recent["s"],
        "reports_total": total,
        "reasons": [{"reason": k, "label": REASONS[k], "n": reasons.get(k, 0)} for k in REASONS],
    }


def grouping(c: sqlite3.Connection, story_id: str) -> dict:
    """Each article's original rule and score. Older joins have no recorded rule."""
    story = c.execute("SELECT id, folder_id FROM stories WHERE id=?", (story_id,)).fetchone()
    if story is None:
        raise LookupError(story_id)
    articles = [dict(r) for r in c.execute(
        "SELECT sa.article_id, sa.sim, sa.join_rule, sa.joined_at, a.title, a.published_at, f.name AS outlet "
        "FROM story_articles sa JOIN articles a ON a.id = sa.article_id JOIN feeds f ON f.id = a.feed_id "
        "WHERE sa.story_id=? ORDER BY a.published_at, sa.article_id", (story_id,))]
    # A merge or a folder split can leave several articles without individual scores.
    unscored = sum(a["sim"] is None and not a["join_rule"] for a in articles)
    for a in articles:
        raw = a.pop("join_rule")
        a["rule"] = json.loads(raw) if raw else None
        a["first"] = a["sim"] is None and not raw and (unscored == 1 or story_id == f"s{a['article_id']}")
    rules = [a["rule"] for a in articles if not a["first"]]
    refused = [{"at": r["at"], "detail": json.loads(r["detail"])} for r in c.execute(
        "SELECT at, detail FROM story_events WHERE story_id=? AND kind='refused_join' ORDER BY at", (story_id,))]
    return {
        "story": story_id,
        "folder": story["folder_id"],
        "rule": rules[0] if rules and all(r == rules[0] for r in rules) else None,
        "articles": articles,
        "refused": refused,
    }
