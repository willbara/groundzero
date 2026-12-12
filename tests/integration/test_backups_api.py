"""Settings → Data → Backups and the time zone, through the API: what the page reads and writes."""
from __future__ import annotations

from conftest import make_cfg, offline_resolver
from fastapi.testclient import TestClient

from gz.server import create_app


def test_backup_status_copy_and_checksum_through_the_api(seeded_db, tmp_path):
    folder = tmp_path / "copies"
    app = create_app(make_cfg(tmp_path), seeded_db, resolver=offline_resolver)
    with TestClient(app) as client:
        assert client.put("/api/settings", json={"backupDir": str(folder), "backupKeep": 7}).status_code == 200

        status = client.get("/api/backups").json()
        assert status["dir"] == str(folder) and status["error"] == ""
        assert status["default"].endswith("data/backups") and status["copies"] == [] and status["last"] is None
        assert status["totalBytes"] == 0
        assert status["next"] is not None and status["every"] == "Daily" and status["at"] == "03:30"

        made = client.post("/api/backups").json()
        assert made["ok"] is True and made["file"].startswith("gz-") and made["scheduled"] is False

        status = client.get("/api/backups").json()
        assert [c["name"] for c in status["copies"]] == [made["file"]]
        assert status["copies"][0]["checksum"] == "ok"
        assert status["totalBytes"] == status["copies"][0]["bytes"] > 0
        assert status["last"]["ok"] is True and status["last"]["file"] == made["file"]


def test_a_folder_that_cannot_be_written_is_reported_on_the_page(seeded_db, tmp_path):
    blocker = tmp_path / "a-file"
    blocker.write_text("not a folder")
    app = create_app(make_cfg(tmp_path), seeded_db, resolver=offline_resolver)
    with TestClient(app) as client:
        client.put("/api/settings", json={"backupDir": str(blocker / "copies")})
        status = client.get("/api/backups").json()
        assert status["error"] != ""
        made = client.post("/api/backups").json()
        assert made["ok"] is False and "cannot write" in made["error"]


def test_the_chosen_time_zone_reaches_the_page_and_bad_zones_are_refused(seeded_db, tmp_path):
    app = create_app(make_cfg(tmp_path), seeded_db, resolver=offline_resolver)
    with TestClient(app) as client:
        assert client.get("/api/state?defer_previews=true").json()["tzName"] == "America/Chicago"
        assert client.put("/api/settings", json={"displayTz": "Europe/London"}).status_code == 200
        assert client.get("/api/state?defer_previews=true").json()["tzName"] == "Europe/London"
        assert client.put("/api/settings", json={"displayTz": ""}).status_code == 200
        assert client.get("/api/state?defer_previews=true").json()["tzName"] == "America/Chicago"
        assert client.put("/api/settings", json={"displayTz": "Mars/Olympus_Mons"}).status_code in (400, 422)
        assert client.put("/api/settings", json={"backupAt": "99:00"}).status_code in (400, 422)
