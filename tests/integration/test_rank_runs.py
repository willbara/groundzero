"""Overview's movement arrows compare the last two runs that fetched feeds."""
from __future__ import annotations

from gz import repo
from gz.db import Database


def test_rank_times_are_the_last_two_finished_runs_that_fetched(tmp_path):
    db = Database(tmp_path / "t.db")
    with db.tx() as c:
        assert repo.rank_run_times(c) == []
        for i, stats in enumerate(({"fetched": 3}, {"fetched": 5}, {"fetched": 0}, {}), 1):
            repo.run_finish(c, repo.run_create(c, "manual", None, None), "ok", stats)
            c.execute("UPDATE runs SET finished_at=? WHERE id=?", (f"2026-11-26T0{i}:00:00Z", i))
        repo.run_create(c, "schedule", None, None)  # still running
    assert repo.rank_run_times(db.conn) == ["2026-11-26T02:00:00Z", "2026-11-26T01:00:00Z"]
