"""Phase 8 hardening: migrations, backups, token auth, static digest, structured logs."""
from __future__ import annotations

import json
import logging
import re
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


def test_token_auth(cfg, any_db):
    cfg.server.auth_token = SecretStr("s3cret-token")
    with TestClient(create_app(cfg, any_db, resolver=offline_resolver)) as c:
        assert c.get("/api/healthz").status_code == 200
        assert c.get("/api/state").status_code == 401
        assert c.get("/").status_code == 401 and "access token" in c.get("/").text
        assert c.get("/api/state", headers={"Authorization": "Bearer wrong"}).status_code == 401
        assert c.get("/api/state", headers={"Authorization": "Bearer s3cret-token"}).status_code == 200
        r = c.get("/?token=s3cret-token", follow_redirects=False)
        assert r.status_code == 303 and "httponly" in r.headers["set-cookie"].lower()
        assert c.get("/api/state").status_code == 200   # the cookie now rides along
        assert c.get("/").status_code == 200


# What a browser sends from a page that isn't the app's. Over plain HTTP beyond localhost there is only Origin.
FOREIGN = [{"Origin": "https://evil.example"}, {"Origin": "null"}, {"Origin": "http://localhost:9999"},
           {"Sec-Fetch-Site": "cross-site"}, {"Sec-Fetch-Site": "same-site", "Origin": "http://localhost:9999"}]
OWN = [{},  # scripts send neither
       {"Origin": "http://localhost"}, {"Origin": "https://localhost"},  # the second: behind an HTTPS proxy
       {"Sec-Fetch-Site": "same-origin", "Origin": "https://news.example"},  # a proxy that rewrites Host
       {"Sec-Fetch-Site": "none"}]


def test_other_websites_cannot_change_anything(any_client):
    spec = any_client.app.openapi()["paths"]  # every route, so a new one is covered without being listed here
    changing = [(m.upper(), re.sub(r"\{\w+\}", "x", path)) for path, ops in spec.items() for m in ops if m != "get"]
    assert {("POST", "/api/opml"), ("POST", "/api/runs"), ("POST", "/api/read/x")} <= set(changing)
    folders, runs = any_client.get("/api/export").json()["folders"], any_client.get("/api/runs").json()
    for headers in FOREIGN:
        for method, path in changing:
            r = any_client.request(method, path, headers=headers)
            assert r.status_code == 403, (method, path, headers)
        assert any_client.post("/api/folders", json={"name": "Theirs"}, headers=headers).status_code == 403
        assert any_client.get("/api/state", headers=headers).status_code == 200  # reading is left to the browser
    assert any_client.get("/api/export").json()["folders"] == folders
    assert any_client.get("/api/runs").json() == runs


@pytest.mark.parametrize("headers", OWN)
def test_own_page_and_scripts_can_change(any_client, headers):
    assert any_client.post("/api/folders", json={"name": "Mine"}, headers=headers).status_code == 200


def test_a_token_does_not_let_other_websites_in(cfg, any_db):
    cfg.server.auth_token = SecretStr("s3cret-token")
    with TestClient(create_app(cfg, any_db, resolver=offline_resolver)) as c:
        c.get("/?token=s3cret-token")
        assert c.post("/api/folders", json={"name": "A"}, headers={"Origin": "http://localhost:9999"}).status_code == 403
        assert c.post("/api/folders", json={"name": "B"}, headers={"Origin": "http://localhost"}).status_code == 200


# What a browser sends after another site's name has been pointed at this machine: to it, the page is the app's own.
REBOUND = ["evil.example", "evil.example:8000", "localhost.evil.example", "127.0.0.1.evil.example", "192.168.1.5:8000",
           "[::1", ""]
LOCAL = ["localhost", "LocalHost:8000", "127.0.0.1", "127.0.0.1:8000", "[::1]", "[::1]:8000"]


def test_without_a_token_only_local_names_are_answered(any_client):
    for host in REBOUND:
        own = {"Host": host, "Origin": f"http://{host}", "Sec-Fetch-Site": "same-origin"}
        for path in ("/", "/api/state", "/api/export", "/api/backup", "/api/healthz"):
            assert any_client.get(path, headers=own).status_code == 403, (host, path)
        assert any_client.post("/api/folders", json={"name": "Theirs"}, headers=own).status_code == 403, host
    assert "Theirs" not in any_client.get("/api/export").text
    for host in LOCAL:
        assert any_client.get("/api/state", headers={"Host": host}).status_code == 200, host


def test_with_a_token_any_name_works(cfg, any_db):
    cfg.server.auth_token = SecretStr("s3cret-token")
    with TestClient(create_app(cfg, any_db, resolver=offline_resolver)) as c:
        h = {"Host": "news.home.example", "Authorization": "Bearer s3cret-token"}
        assert c.get("/api/state", headers=h).status_code == 200


def test_static_digest(client):
    h = client.get("/api/digest.html")
    assert h.status_code == 200 and "<script" not in h.text.lower()
    assert "Mara Quint returns as Orvane CEO" in h.text and "Figures differ" not in h.text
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
