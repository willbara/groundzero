"""Run and fetch history follows "Delete old articles": kept for good on Never, otherwise removed after each run
once older than the chosen period. What the app still shows or measures from stays, however old: recent runs, each
source's last fetches and the last extraction timings."""
from __future__ import annotations

from datetime import timedelta

from conftest import offline_resolver
from fastapi.testclient import TestClient

from gz import repo
from gz.api.state import fetch_summary, timing_split
from gz.models import Feed, Folder
from gz.server import create_app
from gz.time import to_iso, utc_now

TABLES = ("runs", "run_log", "feed_fetch_log", "llm_calls", "story_events", "facts", "story_facts")


def counts(c) -> dict[str, int]:
    return {t: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in TABLES}


def history(db, old_runs=80, new_runs=5, old_days=100):
    """Hourly runs from long ago, a few recent ones; two sources, one of them paused long ago."""
    now = utc_now()
    with db.tx() as c:
        repo.upsert_folder(c, Folder(id="news", name="News"))
        for f in ("busy", "paused"):
            repo.upsert_feed(c, Feed(id=f, folder="news", name=f))
        repo.create_story(c, "s1", "news", now)
        ats = [now - timedelta(days=old_days) + timedelta(hours=i) for i in range(old_runs)]
        ats += [now - timedelta(days=2) + timedelta(hours=i) for i in range(new_runs)]
        for n, at in enumerate(ats):
            rid = repo.run_create(c, "schedule", None, None)
            repo.run_finish(c, rid, "ok", {"fetched": 2})
            c.execute("UPDATE runs SET started_at=? WHERE id=?", (to_iso(at), rid))
            c.execute("INSERT INTO run_log(run_id,ts,stage,html_safe_text) VALUES(?,?,'ingest','line')", (rid, to_iso(at)))
            for f in ("busy",) if n >= 20 else ("busy", "paused"):
                c.execute("INSERT INTO feed_fetch_log(feed_id,at,status,ms) VALUES(?,?,200,?)", (f, to_iso(at), n))
            c.execute("INSERT INTO llm_calls(run_id,kind,ok,at) VALUES(?,'embed',1,?)", (rid, to_iso(at)))
            if n < 3:  # the only extraction timings are old ones
                c.execute("INSERT INTO llm_calls(run_id,kind,ok,prompt_ms,gen_ms,at) VALUES(?,'extract',1,10,20,?)", (rid, to_iso(at)))
            if n == 0:
                c.execute("INSERT INTO facts(story_id,feed_id,kind,text,quote,run_id) VALUES('s1','busy','unique','t','q',?)", (rid,))
                c.execute("INSERT INTO story_facts(story_id,run_id,facts,created_at) VALUES('s1',?,'{}',?)", (rid, to_iso(at)))
        repo.log_story_event(c, "s1", "refused_join", {})
        c.execute("UPDATE story_events SET at=?", (to_iso(ats[0]),))


def trim(db, days=30):
    with db.tx() as c:
        return repo.trim_history(c, utc_now() - timedelta(days=days))


def test_trim_keeps_everything_recent_and_everything_still_used(empty_db):
    history(empty_db)
    c = empty_db.conn
    shown = ([fetch_summary(c, f) for f in ("busy", "paused")], timing_split(c), repo.runs_list(c, 10),
             repo.last_fetch_started(c))
    trim(empty_db)
    assert ([fetch_summary(c, f) for f in ("busy", "paused")], timing_split(c), repo.runs_list(c, 10),
            repo.last_fetch_started(c)) == shown
    assert shown[0][1]["n"] == 8 and shown[1]["n"] == 3
    left = counts(c)
    assert left["runs"] == left["run_log"] == 50  # the newest 50 runs, though 45 of them are old
    # each source's last 8 fetches: the busy one's recent 5 plus 3, the paused one's old 8
    assert dict(c.execute("SELECT feed_id, COUNT(*) FROM feed_fetch_log GROUP BY feed_id")) == {"busy": 8, "paused": 8}
    assert c.execute("SELECT COUNT(*) FROM llm_calls WHERE kind='embed' AND at < ?",
                     (to_iso(utc_now() - timedelta(days=30)),)).fetchone()[0] == 0
    # grouping records are left alone, and facts outlive the run that made them
    assert left["story_events"] == left["facts"] == left["story_facts"] == 1
    assert c.execute("SELECT run_id FROM facts").fetchone()[0] is None
    assert c.execute("PRAGMA foreign_key_check").fetchall() == []
    assert not any(trim(empty_db).values())  # nothing more the second time


def test_nothing_recent_is_trimmed_however_much_there_is(empty_db):
    history(empty_db, old_runs=0, new_runs=47)
    before = counts(empty_db.conn)
    assert not any(trim(empty_db).values()) and counts(empty_db.conn) == before


def test_history_follows_delete_old_articles(cfg, empty_db):
    history(empty_db, old_days=45)
    c = empty_db.conn
    before = counts(c)
    with TestClient(create_app(cfg, empty_db, resolver=offline_resolver)) as client:
        def run(days=None):
            if days is not None:
                client.put("/api/settings", json={"deleteAfter": days}).raise_for_status()
            r = client.post("/api/runs", json={"stages": ["tally"], "wait": True}).json()
            assert r["status"] == "ok", r["log"]
            return r

        run()  # the default is Never
        assert counts(c)["runs"] == before["runs"] + 1 and counts(c)["feed_fetch_log"] == before["feed_fetch_log"]
        run(90)  # nothing here is that old
        assert counts(c)["runs"] == before["runs"] + 2 and counts(c)["feed_fetch_log"] == before["feed_fetch_log"]
        last = run(30)
        assert counts(c)["runs"] == 50 and counts(c)["feed_fetch_log"] == 16
        assert c.execute("SELECT COUNT(*) FROM run_log WHERE run_id=?", (last["id"],)).fetchone()[0] > 0
        run(0)  # back to Never: it grows again
        assert counts(c)["runs"] == 51
