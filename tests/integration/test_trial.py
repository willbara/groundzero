"""A trial limits what runs send the model to newly collected articles; "Extract facts" is not limited."""
from __future__ import annotations

import json

from test_pipeline_extract import ex, run  # noqa: F401 - the fixture

from gz import repo
from gz.pipeline import trial

OLD, SINCE, NEW, LATE = ("2000-01-01T00:00:00Z", "2001-01-01T00:00:00Z", "2001-06-01T00:00:00Z",
                         "2002-01-01T00:00:00Z")


def sent(db):
    """(article, run) for every extraction call so far."""
    return {(r[0], r[1]) for r in db.conn.execute("SELECT article_id, run_id FROM llm_calls WHERE kind='extract'")}


def start(db, until=None):
    with db.tx() as c:
        c.execute("UPDATE articles SET first_seen_at=?", (OLD,))
        repo.meta_set(c, trial.SINCE, SINCE)
        repo.meta_set(c, trial.UNTIL, until)


def see(db, story, when):
    with db.tx() as c:
        c.execute("UPDATE articles SET first_seen_at=? WHERE id IN (SELECT article_id FROM story_articles "
                  "WHERE story_id=?)", (when, story))


def chosen(client, db):
    """Two stories a run extracts when nothing limits it."""
    run(client)
    ids = [r[0] for r in db.conn.execute("SELECT story_id FROM story_facts ORDER BY story_id LIMIT 2")]
    with db.tx() as c:
        for table in ("story_facts", "facts", "llm_calls", "model_outputs"):
            c.execute(f"DELETE FROM {table}")
    return ids


def test_runs_send_only_new_articles(ex):  # noqa: F811
    client, chat, db = ex
    new, late = chosen(client, db)
    start(db, until=LATE)
    before = chat.count("chat")
    assert run(client)["stats"]["extracted"] == 0 and chat.count("chat") == before  # nothing is new
    assert not (trial.directory(db.path) / "extractions.jsonl").exists()

    see(db, new, NEW)
    see(db, late, LATE)  # at the end of the window: out
    r = run(client)
    assert r["stats"]["extracted"] == 1, r
    stored = {x[0] for x in db.conn.execute("SELECT story_id FROM story_facts")}
    assert stored == {new}
    got = {a for a, _ in sent(db)}
    assert got and got <= {x[0] for x in db.conn.execute("SELECT id FROM articles WHERE first_seen_at=?", (NEW,))}
    rows = (trial.directory(db.path) / "extractions.jsonl").read_text().splitlines()
    rec = json.loads(rows[-1])
    assert len(rows) == 1 and rec["story_id"] == new and rec["run_id"] and not rec["on_demand"]
    assert {a["id"] for a in rec["articles"]} == got and all(a["text"] is not None for a in rec["articles"])


def test_extract_button_reads_old_articles_and_runs_keep_the_result(ex):  # noqa: F811
    client, chat, db = ex
    story, _ = chosen(client, db)
    start(db)
    assert client.post(f"/api/stories/{story}/extract").status_code == 200
    assert sent(db) and {r for _, r in sent(db)} == {None}
    facts = db.conn.execute("SELECT facts FROM story_facts WHERE story_id=?", (story,)).fetchone()[0]

    # new coverage that would qualify the story on its own, with different text from what the button read
    see(db, story, NEW)
    with db.tx() as c:
        c.execute("UPDATE articles SET title=title || ' (updated)' WHERE first_seen_at=?", (NEW,))
    calls = chat.count("chat")
    run(client)
    assert chat.count("chat") == calls
    row = db.conn.execute("SELECT facts, on_demand FROM story_facts WHERE story_id=?", (story,)).fetchone()
    assert row[0] == facts and row[1] == 1
    rec = json.loads((trial.directory(db.path) / "extractions.jsonl").read_text().splitlines()[-1])
    assert rec["on_demand"] and rec["run_id"] is None


def test_unchanged_articles_are_not_read_again(ex):  # noqa: F811
    client, chat, db = ex
    story, _ = chosen(client, db)
    start(db)
    see(db, story, NEW)
    run(client)

    def stored():
        return db.conn.execute("SELECT facts FROM story_facts WHERE story_id=?", (story,)).fetchone()[0]

    first, calls, logged = stored(), chat.count("chat"), len(sent(db))
    with db.tx() as c:  # as if the story had not been extracted: the run picks the same articles again
        for table in ("story_facts", "facts"):
            c.execute(f"DELETE FROM {table}")
        c.execute("UPDATE stories SET extract_sig=NULL")
    assert run(client)["stats"]["extracted"] == 1
    assert chat.count("chat") == calls and len(sent(db)) == logged and stored() == first
    rec = json.loads((trial.directory(db.path) / "extractions.jsonl").read_text().splitlines()[-1])
    assert rec["articles"] and all(a["reused"] for a in rec["articles"])

    # changed text is a different request, so it is read
    with db.tx() as c:
        c.execute("UPDATE articles SET title=title || ' (updated)' WHERE first_seen_at=?", (NEW,))
        c.execute("UPDATE stories SET extract_sig=NULL")
    run(client)
    assert chat.count("chat") > calls

    with db.tx() as c:  # a deleted article takes its saved answers with it
        c.execute("DELETE FROM articles WHERE first_seen_at=?", (NEW,))
    assert not db.conn.execute("SELECT COUNT(*) FROM model_outputs m LEFT JOIN articles a ON a.id=m.article_id "
                               "WHERE a.id IS NULL").fetchone()[0]
