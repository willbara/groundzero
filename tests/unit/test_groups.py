"""Grouping reports: what a report is keyed by, and how the health figures are counted."""
from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pytest

from gz import groups
from gz.pipeline import groupcheck


SHARED = [
    {"o": "Outlet A", "t": "The bridge closed on Monday.", "a": 1, "s": 0},
    {"o": "Outlet B", "t": "A bridge closed Monday.", "a": 2, "s": 0},
]


def _story_with_a_shared_group(db):
    """A story whose shown facts carry one matched group: the shape the page reads from story_facts."""
    sid, last = db.conn.execute("SELECT id, last_at FROM stories ORDER BY id LIMIT 1").fetchone()
    facts = {"shared": [{"t": "The bridge closed Monday.", "o": ["Outlet A", "Outlet B"], "lines": SHARED}],
             "unique": [], "claims": [], "dropped": [], "checked": True, "moved": 0}
    db.conn.execute("INSERT OR REPLACE INTO story_facts(story_id, run_id, model, prompt_version, facts, sig, on_demand, "
                    "created_at) VALUES(?, NULL, 'm', 'v', ?, NULL, 0, ?)", (sid, json.dumps(facts), last))
    lines = [{"o": x["o"], "t": x["t"]} for x in SHARED]
    when = datetime.fromisoformat(last.replace("Z", "+00:00"))
    return sid, lines, when


def test_a_report_is_refused_unless_it_is_well_formed(seeded_db):
    sid, lines, when = _story_with_a_shared_group(seeded_db)
    with seeded_db.tx() as c:
        with pytest.raises(groups.ReportError):
            groups.record(c, sid, lines, "not_a_reason", when)
        with pytest.raises(groups.ReportError):
            groups.record(c, sid, [], "other", when)
        with pytest.raises(groups.ReportError):
            groups.record(c, sid, lines * 40, "other", when)  # over MAX_LINES
        with pytest.raises(groups.ReportError):
            groups.record(c, "no-such-story", lines, "other", when)


def test_a_reported_group_is_counted_once_on_the_pages(seeded_db):
    sid, lines, when = _story_with_a_shared_group(seeded_db)
    with seeded_db.tx() as c:
        key = groups.record(c, sid, lines, "partly_same", when)
    assert key == groupcheck.key(lines)
    with seeded_db.tx(write=False) as c:
        h = groups.health(c, when)
    assert h["groups_shown"] >= 1
    assert h["groups_reported"] == 1 and h["reports"] == 1 and h["stories_reported"] == 1
    assert {r["reason"]: r["n"] for r in h["reasons"]}["partly_same"] == 1


def test_reports_older_than_the_window_are_not_in_the_health_figures(seeded_db):
    sid, lines, when = _story_with_a_shared_group(seeded_db)
    with seeded_db.tx() as c:
        groups.record(c, sid, lines, "other", when)
    far_future = when + timedelta(days=groups.WINDOW_DAYS + 1)
    with seeded_db.tx(write=False) as c:
        h = groups.health(c, far_future)
    assert h["reports"] == 0 and h["groups_reported"] == 0 and h["groups_shown"] == 0
    assert h["reports_total"] == 1  # kept, just outside the window


def test_the_report_key_ignores_line_order_and_extra_fields(seeded_db):
    sid, lines, when = _story_with_a_shared_group(seeded_db)
    padded = [{**x, "a": 1, "s": 0} for x in reversed(lines)]
    assert groupcheck.key(padded) == groupcheck.key(lines)


def test_a_report_outlives_its_story(seeded_db):
    sid, lines, when = _story_with_a_shared_group(seeded_db)
    with seeded_db.tx() as c:
        groups.record(c, sid, lines, "other", when)
        c.execute("DELETE FROM stories WHERE id=?", (sid,))  # merged away or pruned
    with seeded_db.tx(write=False) as c:
        assert c.execute("SELECT COUNT(*) FROM group_reports").fetchone()[0] == 1
