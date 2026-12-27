"""A reader's "This group is wrong", the grouping health figures, and the join record of a story, through the API."""
from __future__ import annotations

from conftest import make_cfg, offline_resolver
from fastapi.testclient import TestClient

from gz.pipeline import groupcheck
from gz.server import create_app


def test_report_health_and_grouping_through_the_api(seeded_db, tmp_path):
    app = create_app(make_cfg(tmp_path), seeded_db, resolver=offline_resolver)
    with TestClient(app) as client:
        assert client.get("/api/stories/no-such-story/grouping").status_code == 404

        sid = seeded_db.conn.execute("SELECT id FROM stories ORDER BY id LIMIT 1").fetchone()[0]
        lines = [{"o": "Outlet A", "t": "The bridge closed on Monday."}, {"o": "Outlet B", "t": "A bridge closed Monday."}]
        made = client.post("/api/groups/report", json={"story": sid, "lines": lines, "reason": "different_story"})
        assert made.status_code == 200 and made.json()["ok"] is True
        assert made.json()["key"] == groupcheck.key(lines)

        bad_reason = client.post("/api/groups/report", json={"story": sid, "lines": lines, "reason": "nope"})
        assert bad_reason.status_code == 422
        no_lines = client.post("/api/groups/report", json={"story": sid, "lines": [], "reason": "other"})
        assert no_lines.status_code == 422
        no_story = client.post("/api/groups/report", json={"story": "missing", "lines": lines, "reason": "other"})
        assert no_story.status_code == 422

        health = client.get("/api/groups/health").json()
        assert health["reports"] == 1 and health["reports_total"] == 1 and health["stories_reported"] == 1
        assert {r["reason"]: r["n"] for r in health["reasons"]}["different_story"] == 1
        assert health["groups_reported"] == 0  # the reported pair is not one of the groups on the pages

        grouping = client.get(f"/api/stories/{sid}/grouping").json()
        assert grouping["story"] == sid and grouping["rule"] is None  # no recorded rule in the fixture
        assert grouping["articles"] and sum(a["first"] for a in grouping["articles"]) <= 1
        assert all(a["rule"] is None for a in grouping["articles"])
        assert grouping["refused"] == []
