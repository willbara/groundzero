"""The write-ahead log is folded into the database when the app stops."""
from __future__ import annotations

import threading
import time

from conftest import make_cfg, offline_resolver
from fastapi.testclient import TestClient

from gz.db import Database, connect
from gz.server import create_app


def _log(db: Database) -> int:
    return db.path.with_name(db.path.name + "-wal").stat().st_size


def _held_by_another_thread(db: Database):
    """A worker thread's connection, idle but open, as the app's threads leave them. Returns the way to end it."""
    ready, done = threading.Event(), threading.Event()

    def work():
        db.conn.execute("SELECT COUNT(*) FROM meta").fetchone()
        ready.set()
        done.wait(10)

    t = threading.Thread(target=work)
    t.start()
    ready.wait(10)
    return lambda: (done.set(), t.join(10))


def test_stopping_the_app_empties_the_log(tmp_path):
    db = Database(tmp_path / "gz.db")
    end = _held_by_another_thread(db)
    try:
        with TestClient(create_app(make_cfg(tmp_path), db, resolver=offline_resolver)):
            with db.tx() as c:
                c.execute("INSERT INTO meta(key, value) VALUES('kept', 'yes')")
            assert _log(db) > 0
        assert _log(db) == 0
    finally:
        end()
    with_only_the_file = connect(db.path)
    assert with_only_the_file.execute("SELECT value FROM meta WHERE key='kept'").fetchone()[0] == "yes"


def test_a_reader_still_going_delays_it_briefly_and_loses_nothing(tmp_path):
    db, reader = Database(tmp_path / "gz.db"), connect(tmp_path / "gz.db")
    reader.execute("BEGIN")
    reader.execute("SELECT COUNT(*) FROM meta").fetchone()
    with db.tx() as c:
        c.execute("INSERT INTO meta(key, value) VALUES('kept', 'yes')")
    t0 = time.monotonic()
    assert db.fold_log() is False and time.monotonic() - t0 < 8
    reader.execute("COMMIT")
    assert db.fold_log() is True and _log(db) == 0
    assert reader.execute("SELECT value FROM meta WHERE key='kept'").fetchone()[0] == "yes"
    assert db.conn.execute("PRAGMA busy_timeout").fetchone()[0] == 30000
