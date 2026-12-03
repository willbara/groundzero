"""GET /api/servers and POST /api/servers/{service}/{action} (Settings → Model)."""
from __future__ import annotations


def test_servers_lists_the_three_with_health_and_no_controls_without_systemd(client):
    d = client.get("/api/servers").json()
    assert [s["id"] for s in d["services"]] == ["app", "chat", "embed"]
    assert d["managed"] is False and all(s["actions"] == [] for s in d["services"])
    assert d["services"][0]["health"]["ok"] is True and d["services"][0]["process"]["pid"] > 0
    chat = d["services"][1]
    assert chat["health"]["state"] in ("down", "loading", "ok") and chat["config"]["Prompt"]


def test_control_refuses_what_it_cant_do(client):
    r = client.post("/api/servers/chat/restart")
    assert r.status_code == 409 and "systemd" in r.json()["detail"]
    assert client.post("/api/servers/chat/explode").status_code == 404
    assert client.post("/api/servers/mail/start").status_code == 404
