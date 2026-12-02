"""Phase 3: server-owned derived values, user state through the API, the API key never leaves the server."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

from gz import repo

ROOT = Path(__file__).resolve().parents[2]
GOLDEN = ROOT / "tests" / "golden"
def test_no_client_copy_of_server_logic():
    r = subprocess.run(["grep", "-rn", r"supportCheck\|sourcesOf", str(ROOT / "web" / "js")], capture_output=True, text=True)
    assert r.stdout == "", r.stdout


def counts(totals):
    """The totals both have. The demo counted "figures differ" cards (since removed); the app counts matched rows."""
    return {k: v for k, v in totals.items() if k not in ("differ", "matched")}


def test_state_derived_matches_golden_at_boot(client):
    s = client.get("/api/state").json()
    g = json.loads((GOLDEN / "demo_1715.json").read_text())
    assert counts(s["derived"]["totals"]) == counts(g["totals"])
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
    assert counts(d["totals"]) == {**counts(g["totals"]), "edits": 5, "ok": g["totals"]["ok"] - 1,
                                   "bad": g["totals"]["bad"] + 1}
    new_drop = [x for x in d["stories"]["n-quint"]["facts"]["dropped"] if x["o"] == "npr"]
    assert new_drop and new_drop[0]["q"]["t"].startswith("the government does not see Jensen's return")


def test_asof_unapplies_later_revisions(client):
    early = {a["id"]: a for a in client.get("/api/state").json()["articles"]}
    late = {a["id"]: a for a in client.get("/api/state", params={"asof": "2026-11-24T05:59:00Z"}).json()["articles"]}
    assert early[15]["h"] != late[15]["h"] and "ed" in late[15] and "ed" not in early[15]
    assert late[15]["h"] == "When You Run the Port They Let You Cut Safety Corners"


def test_settings_roundtrip_and_validation(any_client):
    client = any_client
    s = client.get("/api/settings").json()
    assert s["cutoff"] != 4
    assert client.put("/api/settings", json={"cutoff": 4, "mute": ["GTA"]}).json()["cutoff"] == 4
    assert client.get("/api/settings").json()["mute"] == ["GTA"]
    assert client.put("/api/settings", json={"cutoff": "x"}).status_code == 422
    assert client.put("/api/settings", json={"cutoff": 99}).status_code == 422
    assert client.put("/api/settings", json={"evil": 1}).status_code == 422
    assert client.put("/api/settings", json={"provider": "ollama"}).status_code == 422


def test_what_is_left_of_the_removed_api_option(any_client, any_db):
    """It stored a key it never used. The option and the key handling are gone."""
    client = any_client
    assert client.put("/api/settings", json={"provider": "api"}).status_code == 422
    assert client.put("/api/settings", json={"apiKey": "sk-test-1234567890"}).status_code == 422  # not taken and dropped
    # a page opened before the change sends the old fields with everything else: the rest is still saved
    old = {"cutoff": 5, "apiProvider": "Anthropic", "apiBase": "https://api.example.com", "apiModel": "m"}
    old |= {"ntfy": "gz-digest", "ntfyChanges": True}
    r = client.put("/api/settings", json=old)
    assert r.status_code == 200 and r.json()["cutoff"] == 5
    assert not {"apiProvider", "apiBase", "apiModel", "apiKey", "api_key_set"} & set(r.json())
    assert "api_key_set" not in client.get("/api/state").json()
    with any_db.tx() as c:  # an install that had chosen it carries on with the local server, which did the work
        repo.settings_put(c, {"provider": "api"})
    assert client.get("/api/settings").json()["provider"] == "local"
    assert client.get("/api/state").json()["settings"]["provider"] == "local"


def test_cutoff_change_changes_tiers(client):
    before = client.get("/api/derived").json()["totals"]["tierB"]
    client.put("/api/settings", json={"cutoff": 8})
    after = client.get("/api/derived").json()["totals"]["tierB"]
    assert before == 10 and after < before


def test_bookmarks_and_read_state(pipeline_client, pipeline_db):
    client, c = pipeline_client, pipeline_db.conn
    aid = c.execute("SELECT MIN(id) FROM articles").fetchone()[0]
    sid = c.execute("SELECT story_id FROM story_articles WHERE article_id=?", (aid,)).fetchone()[0]
    assert client.put(f"/api/bookmarks/{aid}").json()["saved"] is True
    assert client.put("/api/bookmarks/99999").status_code == 404
    assert [b["id"] for b in client.get("/api/state").json()["bookmarks"]] == [aid]
    client.delete(f"/api/bookmarks/{aid}")
    assert client.get("/api/bookmarks").json() == []
    client.post(f"/api/read/{sid}")
    assert client.get("/api/state").json()["read"] == [sid]
    client.delete(f"/api/read/{sid}")
    assert client.get("/api/state").json()["read"] == []


def test_export_has_bookmarks_and_feeds(pipeline_client, pipeline_db):
    client, c = pipeline_client, pipeline_db.conn
    aid = c.execute("SELECT MAX(id) FROM articles").fetchone()[0]
    client.put(f"/api/bookmarks/{aid}")
    body = client.get("/api/export").json()
    assert body["bookmarks"][0]["link"].startswith("https://")
    assert len(body["feeds"]) == c.execute("SELECT COUNT(*) FROM feeds").fetchone()[0] > 0
