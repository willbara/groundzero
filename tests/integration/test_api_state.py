"""Phase 3: server-owned derived values, user state through the API, the API key never leaves the server."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from gz import settings as user_settings

ROOT = Path(__file__).resolve().parents[2]
GOLDEN = ROOT / "tests" / "golden"
KEY = "sk-test-DO-NOT-LEAK-1234567890"


@pytest.fixture
def secrets_tmp(tmp_path, monkeypatch):
    p = tmp_path / "secrets.toml"
    monkeypatch.setattr(user_settings, "secrets_path", lambda: p)
    return p


def test_no_client_copy_of_server_logic():
    r = subprocess.run(["grep", "-rn", r"supportCheck\|sourcesOf", str(ROOT / "web" / "js")], capture_output=True, text=True)
    assert r.stdout == "", r.stdout


def test_state_derived_matches_golden_at_boot(client):
    s = client.get("/api/state").json()
    g = json.loads((GOLDEN / "demo_1715.json").read_text())
    assert s["derived"]["totals"] == g["totals"]
    for gs in g["stories"]:
        d = s["derived"]["stories"][gs["id"]]
        assert (d["indep"], d["copyOf"], d["tier"], d["lead"]) == (gs["indep"], gs["copyOf"], gs["tier"], gs["lead"])


def test_derived_asof_all_articles(client):
    g = json.loads((GOLDEN / "demo_all.json").read_text())
    d = client.get("/api/derived", params={"asof": "2026-11-24T05:59:00Z"}).json()
    assert set(d["stories"]) == {s["id"] for s in g["stories"]}
    # Intended difference from the demo: by 23:59 every edit is applied (the demo never applies them at boot),
    # and the gate re-checks against current text. NPR's 19:19 edit rewrote "Jensen's return" as "Quint's
    # return", so that verbatim quote no longer exists and its claim is dropped: one fewer verified, one more dropped.
    assert d["totals"] == {**g["totals"], "edits": 5, "ok": g["totals"]["ok"] - 1, "bad": g["totals"]["bad"] + 1}
    new_drop = [x for x in d["stories"]["n-quint"]["facts"]["dropped"] if x["o"] == "npr"]
    assert new_drop and new_drop[0]["q"]["t"].startswith("the government does not see Jensen's return")


def test_asof_unapplies_later_revisions(client):
    early = {a["id"]: a for a in client.get("/api/state").json()["articles"]}
    late = {a["id"]: a for a in client.get("/api/state", params={"asof": "2026-11-24T05:59:00Z"}).json()["articles"]}
    assert early[15]["h"] != late[15]["h"] and "ed" in late[15] and "ed" not in early[15]
    assert late[15]["h"] == "When You Run the Port They Let You Cut Safety Corners"


def test_extract_now_demo_fallback(client):
    st = client.get("/api/state").json()
    tally_only = next(sid for sid, d in st["derived"]["stories"].items() if d["indep"] >= 2 and not d["facts"])
    d = client.post(f"/api/stories/{tally_only}/extract").json()["stories"][tally_only]
    assert d["extracted"] is True and d["facts"]["demo"] is True and d["facts"]["checked"] is True
    for r in d["facts"]["shared"] + d["facts"]["unique"]:
        assert r["ok"] is True  # lifted verbatim, so every quote is found
    assert client.post("/api/stories/nope/extract").status_code == 404


def test_settings_roundtrip_and_validation(client, secrets_tmp):
    s = client.get("/api/settings").json()
    assert s["cutoff"] == 3 and s["api_key_set"] is False and "apiKey" not in s
    assert client.put("/api/settings", json={"cutoff": 4, "mute": ["GTA"]}).json()["cutoff"] == 4
    assert client.get("/api/settings").json()["mute"] == ["GTA"]
    assert client.put("/api/settings", json={"cutoff": "x"}).status_code == 422
    assert client.put("/api/settings", json={"cutoff": 99}).status_code == 422
    assert client.put("/api/settings", json={"evil": 1}).status_code == 422
    assert client.put("/api/settings", json={"provider": "ollama"}).status_code == 422


def test_cutoff_change_changes_tiers(client):
    before = client.get("/api/derived").json()["totals"]["tierB"]
    client.put("/api/settings", json={"cutoff": 8})
    after = client.get("/api/derived").json()["totals"]["tierB"]
    assert before == 10 and after < before


def test_api_key_never_returned(client, secrets_tmp):
    r = client.put("/api/settings", json={"apiKey": KEY})
    assert r.status_code == 200 and r.json()["api_key_set"] is True
    assert KEY in secrets_tmp.read_text() and (secrets_tmp.stat().st_mode & 0o777) == 0o600
    for url in ("/api/settings", "/api/state", "/api/export", "/api/derived", "/api/bookmarks", "/api/state?shape=demo"):
        body = client.get(url).text
        assert KEY not in body, url
    assert client.get("/api/state").json()["api_key_set"] is True
    client.put("/api/settings", json={"apiKey": ""})
    assert client.get("/api/settings").json()["api_key_set"] is False


def test_bookmarks_and_read_state(client):
    assert client.put("/api/bookmarks/1").json()["saved"] is True
    assert client.put("/api/bookmarks/99999").status_code == 404
    assert [b["id"] for b in client.get("/api/state").json()["bookmarks"]] == [1]
    client.delete("/api/bookmarks/1")
    assert client.get("/api/bookmarks").json() == []
    client.post("/api/read/n-quint")
    assert client.get("/api/state").json()["read"] == ["n-quint"]
    client.delete("/api/read/n-quint")
    assert client.get("/api/state").json()["read"] == []


def test_export_has_no_secrets_and_has_bookmarks(client, secrets_tmp):
    client.put("/api/settings", json={"apiKey": KEY})
    client.put("/api/bookmarks/2")
    r = client.get("/api/export")
    body = r.json()
    assert KEY not in r.text and "apiKey" not in body["settings"]
    assert body["bookmarks"][0]["link"].startswith("https://") and len(body["feeds"]) == 25
