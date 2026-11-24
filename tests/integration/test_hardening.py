"""Phase 8 hardening: migrations, backups, token auth, static digest, structured logs."""
from __future__ import annotations

import json
import logging
import sqlite3
import sys
from pathlib import Path

import pytest
from conftest import offline_resolver
from fastapi.testclient import TestClient
from pydantic import SecretStr

from gz import auth, logs
from gz import db as gzdb
from gz.server import create_app

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import backup_db  # noqa: E402


def test_migrations_apply_in_order_once(tmp_path):
    mig = tmp_path / "mig"
    mig.mkdir()
    (mig / "0002_add_col.sql").write_text("ALTER TABLE feeds ADD COLUMN lang TEXT;\n-- trailing comment\n")
    (mig / "0003_index.sql").write_text("CREATE INDEX feeds_lang ON feeds(lang);")
    c = gzdb.connect(tmp_path / "m.db")
    assert gzdb.init_schema(c, mig) == 3
    assert "lang" in [r[1] for r in c.execute("PRAGMA table_info(feeds)")]
    assert gzdb.init_schema(c, mig) == 3  # idempotent: nothing re-applied
    (mig / "0004_bad.sql").write_text("CREATE TABLE ok_one(x);\nCREATE TABLE broken(;\n")
    with pytest.raises(sqlite3.Error):
        gzdb.migrate(c, mig)
    assert c.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()[0] == "3"
    assert not c.execute("SELECT 1 FROM sqlite_master WHERE name='ok_one'").fetchone(), "a failed migration rolls back whole"


def test_backup_is_consistent_and_rotates(seeded_db, tmp_path):
    dest = tmp_path / "b"
    outs = [backup_db.backup(seeded_db.path, dest, keep=2) for _ in range(3)]
    assert len(list(dest.glob("gz-*.db"))) <= 2
    n = sqlite3.connect(outs[-1]).execute("SELECT COUNT(*) FROM articles").fetchone()[0]
    assert n == 174


def test_bind_refused_without_token():
    auth.check_bind("127.0.0.1", None)
    auth.check_bind("localhost", None)
    with pytest.raises(SystemExit):
        auth.check_bind("0.0.0.0", None)
    auth.check_bind("0.0.0.0", "s3cret")


def test_token_auth(cfg, seeded_db):
    cfg.server.auth_token = SecretStr("s3cret-token")
    with TestClient(create_app(cfg, seeded_db, resolver=offline_resolver)) as c:
        assert c.get("/api/healthz").status_code == 200
        assert c.get("/api/state").status_code == 401
        assert c.get("/").status_code == 401 and "access token" in c.get("/").text
        assert c.get("/api/state", headers={"Authorization": "Bearer wrong"}).status_code == 401
        assert c.get("/api/state", headers={"Authorization": "Bearer s3cret-token"}).status_code == 200
        r = c.get("/?token=s3cret-token", follow_redirects=False)
        assert r.status_code == 303 and "httponly" in r.headers["set-cookie"].lower()
        assert c.get("/api/state").status_code == 200   # the cookie now rides along
        assert c.get("/").status_code == 200


def test_static_digest(client):
    h = client.get("/api/digest.html")
    assert h.status_code == 200 and "<script" not in h.text.lower()
    assert "Mara Quint returns as Orvane CEO" in h.text and "Figures differ" in h.text
    assert "default-src 'none'" in h.headers["content-security-policy"]


def test_json_logs(tmp_path):
    f = tmp_path / "gz.log"
    logs.setup("info", f)
    logging.getLogger("gz.test").info("hello %s", "world", extra={"run_id": 7})
    for h in logging.getLogger().handlers:
        h.flush()
    rec = json.loads(f.read_text().strip().splitlines()[-1])
    assert rec["msg"] == "hello world" and rec["run_id"] == 7 and rec["level"] == "info"
    logs.setup("warning", None)
