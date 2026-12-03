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


def test_a_running_unit_whose_model_isnt_answering_yet_is_offered_restart_and_stop_not_start(client):
    """Right after a restart the unit is active while the model loads: the page must not offer Start then."""
    import subprocess

    from gz.servers import Servers

    cfg = client.app.state.cfg
    cfg.server.units = {"app": "gz-inbox", "chat": "gz-inbox-chat", "embed": "gz-inbox-embed"}
    active = {"gz-inbox", "gz-inbox-chat"}

    def run(cmd):
        state = "active" if cmd[3] in active else "inactive"
        return subprocess.CompletedProcess(cmd, 0, f"LoadState=loaded\nActiveState={state}\n", "")
    srv = Servers(cfg, run)
    srv.managed = True
    client.app.state.servers = srv
    by = {s["id"]: s for s in client.get("/api/servers").json()["services"]}
    assert by["chat"]["health"]["ok"] is False  # nothing listens at the test's chat address
    assert by["chat"]["actions"] == ["restart", "stop"]
    assert by["embed"]["actions"] == ["start"]  # stopped and not answering
