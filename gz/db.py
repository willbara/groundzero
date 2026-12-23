"""SQLite access: WAL mode, foreign keys on, one connection per thread."""
from __future__ import annotations

import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

SCHEMA = Path(__file__).with_name("schema.sql")
MIGRATIONS = Path(__file__).with_name("migrations")
SCHEMA_VERSION = 1  # the baseline schema.sql; later versions come from MIGRATIONS


def connect(path: str | Path) -> sqlite3.Connection:
    if str(path) != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=30, isolation_level=None, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 30000")
    if str(path) != ":memory:":
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA synchronous = NORMAL")
        # Reads walk the whole 72-hour window on every page load: keep the hot pages in this connection and let
        # the OS map the file instead of copying it. Temp sorts stay in memory rather than spilling to disk.
        conn.execute("PRAGMA cache_size = -32768")     # 32 MB per connection
        conn.execute("PRAGMA mmap_size = 134217728")   # 128 MB
        conn.execute("PRAGMA temp_store = MEMORY")
    return conn


def init_schema(conn: sqlite3.Connection, migrations: Path = MIGRATIONS) -> int:
    conn.executescript(SCHEMA.read_text())
    conn.execute("INSERT OR IGNORE INTO meta(key, value) VALUES ('schema_version', ?)", (str(SCHEMA_VERSION),))
    return migrate(conn, migrations)


def pending_migrations(conn: sqlite3.Connection, migrations: Path = MIGRATIONS) -> list[tuple[int, Path]]:
    cur = int(conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()[0])
    files = sorted((int(p.name.split("_", 1)[0]), p) for p in migrations.glob("[0-9][0-9][0-9][0-9]_*.sql"))
    return [(n, p) for n, p in files if n > cur]


def migrate(conn: sqlite3.Connection, migrations: Path = MIGRATIONS) -> int:
    """Apply versioned SQL files above the stored schema_version, each in one transaction."""
    for n, p in pending_migrations(conn, migrations):
        conn.execute("BEGIN IMMEDIATE")
        try:
            for stmt in _statements(p.read_text()):
                conn.execute(stmt)
            conn.execute("UPDATE meta SET value=? WHERE key='schema_version'", (str(n),))
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        conn.execute("COMMIT")
    return int(conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()[0])


def _statements(sql: str) -> list[str]:
    out, buf = [], ""
    for line in sql.splitlines(keepends=True):
        buf += line
        if sqlite3.complete_statement(buf):
            if buf.strip():
                out.append(buf.strip())
            buf = ""
    rest = [ln for ln in buf.splitlines() if ln.strip() and not ln.strip().startswith("--")]
    if rest:
        raise ValueError(f"incomplete SQL statement: {' '.join(rest)[:80]}")
    return out


class Database:
    """Thread-local connections to one SQLite file. `tx()` wraps a write transaction."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self._local = threading.local()
        init_schema(self.conn)  # executescript manages its own transaction

    @property
    def conn(self) -> sqlite3.Connection:
        c = getattr(self._local, "conn", None)
        if c is None:
            c = self._local.conn = connect(self.path)
        return c

    @contextmanager
    def tx(self, *, write: bool = True) -> Iterator[sqlite3.Connection]:
        """Read a consistent snapshot, or reserve the writer up front for a write transaction."""
        c = self.conn
        if c.in_transaction:  # nested: join the outer transaction
            yield c
            return
        c.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        try:
            yield c
        except BaseException:
            c.execute("ROLLBACK")
            raise
        else:
            c.execute("COMMIT")

    def fold_log(self) -> bool:
        """Write the -wal file into the database and empty it. SQLite does this when the last connection closes, but
        each worker thread keeps one open until the process ends. Gives up after 2 s if something is still reading or
        writing: nothing is lost then, as the next start uses the log as it is."""
        c = self.conn
        c.execute("PRAGMA busy_timeout = 2000")
        try:
            return c.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0] == 0
        except sqlite3.OperationalError:
            return False
        finally:
            c.execute("PRAGMA busy_timeout = 30000")

    def close(self) -> None:
        c = getattr(self._local, "conn", None)
        if c is not None:
            c.close()
            self._local.conn = None
