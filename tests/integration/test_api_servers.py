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
    assert by["app"]["actions"] == ["restart", "stop"] and by["app"]["start"] == "scripts/inbox.sh start"


def test_the_limit_on_which_articles_runs_extract_from_is_set_and_removed_from_the_page(client):
    from gz import repo
    from gz.pipeline import trial

    r = client.put("/api/trial", json={"since": "now"})
    assert r.status_code == 200 and r.json()["extractSince"]
    assert client.get("/api/servers").json()["extractSince"] == r.json()["extractSince"]
    assert client.put("/api/trial", json={"since": "2026-12-01T06:00:00Z"}).json()["extractSince"] == "2026-12-01T06:00:00Z"
    assert client.put("/api/trial", json={"since": "soon"}).status_code == 422
    assert client.put("/api/trial", json={"since": None}).json()["extractSince"] is None
    with client.app.state.db.tx(write=False) as c:
        assert trial.window(c) is None and repo.meta_get(c, trial.UNTIL) is None


def test_cpu_or_gpu_and_logs_need_systemd(client):
    d = client.get("/api/servers").json()
    assert {s["id"]: s.get("profile") for s in d["services"]}["chat"] in ("cpu", "gpu") and isinstance(d["gpu"], bool)
    assert client.put("/api/servers/chat/profile", json={"profile": "cpu"}).status_code == 409
    assert client.put("/api/servers/chat/profile", json={"profile": "tpu"}).status_code == 404
    assert client.get("/api/servers/chat/log").status_code == 409


def test_model_files_are_listed_from_the_apps_own_folder(client):
    d = client.get("/api/models").json()
    chat, embed = d["roles"]["chat"], d["roles"]["embed"]
    assert chat["files"] == [] and embed["files"] == [] and chat["active"] is None and embed["active"] is None
    assert chat["folder"] == "models/chat" and embed["folder"] == "models/embedding" and chat["tested"] and embed["tested"]
    for role in ("chat", "embed"):
        assert client.post("/api/models/activate", json={"role": role, "name": "../x.gguf"}).status_code == 409
        assert client.delete(f"/api/models/{role}/nothing.gguf").status_code == 409
    assert client.post("/api/models/activate", json={"role": "images", "name": "x.gguf"}).status_code == 409


def test_the_keeper_starts_the_chat_server_before_a_run_and_stops_it_after(client):
    """"Only for runs": wanted while a run is going or one is due within a few minutes, and the model is On."""
    import asyncio
    import subprocess
    from datetime import timedelta

    from gz import keeper as k
    from gz import settings as user_settings
    from gz.servers import Servers
    from gz.time import utc_now

    app = client.app
    state = {"active": "inactive"}
    calls: list[list[str]] = []

    def run(cmd):
        calls.append(cmd)
        if cmd[2] == "show":
            return subprocess.CompletedProcess(cmd, 0, f"LoadState=loaded\nActiveState={state['active']}\n", "")
        act = next((w for w in cmd if w in ("start", "stop")), None)      # control() may wrap it in `env URL=…`
        state["active"] = {"start": "active", "stop": "inactive"}.get(act, state["active"])
        return subprocess.CompletedProcess(cmd, 0, "", "")
    app.state.cfg.server.units = {"app": "gz-app", "chat": "gz-chat", "embed": "gz-embed"}
    srv = Servers(app.state.cfg, run)
    srv.managed = True
    app.state.servers = srv
    with app.state.db.tx() as c:
        user_settings.save(c, {**user_settings.load(c), "chatServer": "runs", "provider": "local", "extractEvery": "Hourly"})
    keeper, sch = k.ChatKeeper(app), app.state.scheduler
    sch.extract_at = utc_now() + timedelta(hours=1)
    assert asyncio.run(keeper.tick()) is None                      # not due yet: left stopped
    sch.extract_at = utc_now() + timedelta(minutes=2)
    assert asyncio.run(keeper.tick()) == "start" and state["active"] == "active"
    sch.extract_at = utc_now() + timedelta(hours=1)
    assert asyncio.run(keeper.tick()) is None                      # held a few minutes after starting
    keeper.started_at -= k.HOLD
    assert asyncio.run(keeper.tick()) == "stop" and state["active"] == "inactive"
    with app.state.db.tx() as c:
        user_settings.save(c, {**user_settings.load(c), "chatServer": "always"})
    sch.extract_at = utc_now()
    assert asyncio.run(keeper.tick()) is None and state["active"] == "inactive"   # on, "always": nothing to do while stopped
    # "Always on" and the model turned off: a server that is running is stopped, even with nothing due
    state["active"] = "active"
    with app.state.db.tx() as c:
        user_settings.save(c, {**user_settings.load(c), "provider": "off"})
    assert asyncio.run(keeper.tick()) == "stop" and state["active"] == "inactive"
    assert asyncio.run(keeper.tick()) is None                      # stays stopped while off
    # turned back on: "Always on" starts the server again
    with app.state.db.tx() as c:
        user_settings.save(c, {**user_settings.load(c), "provider": "local"})
    assert asyncio.run(keeper.tick()) == "start" and state["active"] == "active"


def test_turning_the_model_off_stops_a_running_server_during_a_run_only_after_the_run(client):
    """A run in progress refuses the stop; the keeper keeps trying and stops it when the run ends."""
    import asyncio
    import subprocess

    from gz import keeper as k
    from gz import settings as user_settings
    from gz.servers import Servers

    app = client.app
    state = {"active": "active"}

    def run(cmd):
        if cmd[2] == "show":
            return subprocess.CompletedProcess(cmd, 0, f"LoadState=loaded\nActiveState={state['active']}\n", "")
        act = next((w for w in cmd if w in ("start", "stop")), None)
        state["active"] = {"start": "active", "stop": "inactive"}.get(act, state["active"])
        return subprocess.CompletedProcess(cmd, 0, "", "")
    app.state.cfg.server.units = {"app": "gz-app", "chat": "gz-chat", "embed": "gz-embed"}
    srv = Servers(app.state.cfg, run)
    srv.managed = True
    app.state.servers = srv
    with app.state.db.tx() as c:
        user_settings.save(c, {**user_settings.load(c), "chatServer": "always", "provider": "off"})
    keeper = k.ChatKeeper(app)
    app.state.runner.active = 1  # a run in progress
    try:
        assert asyncio.run(keeper.tick()) is None and state["active"] == "active"   # refused: left running for now
        app.state.runner.active = None
        assert asyncio.run(keeper.tick()) == "stop" and state["active"] == "inactive"
    finally:
        app.state.runner.active = None
        with app.state.db.tx() as c:
            user_settings.save(c, {**user_settings.load(c), "provider": "local", "chatServer": "always"})


def test_switching_the_embedding_model_through_the_api_renames_what_the_embedder_stores_under(client, tmp_path):
    from pathlib import Path

    cfg = client.app.state.cfg
    models = Path(cfg.chat.model).parent
    for name in ("first-Q8_0.gguf", "second-F16.gguf"):
        (models / "embedding").mkdir(parents=True, exist_ok=True)
        (models / "embedding" / name).write_bytes(b"GGUF" + b"\0" * 64)
    Path(cfg.embed.model).symlink_to("embedding/first-Q8_0.gguf")
    r = client.post("/api/models/activate", json={"role": "embed", "name": "second-F16.gguf"})
    assert r.status_code == 200 and r.json()["before"] == "first-Q8_0.gguf" and r.json()["restarted"] is False
    assert Path(cfg.embed.model).resolve().name == "second-F16.gguf"
    assert cfg.embed.name == "second-F16" and cfg.embed.pooling == "mean"      # no entry: the file's own name, defaults
    assert client.app.state.llm.embedder.model == "second-F16"                  # the embedder follows at once
    d = client.get("/api/models").json()["roles"]["embed"]
    assert d["active"] == "second-F16.gguf" and [f["active"] for f in d["files"]] == [False, True]


def test_model_download_can_be_started_and_cancelled_through_the_api(client):
    import asyncio

    import httpx

    async def downloading(_request):
        await asyncio.sleep(30)
        return httpx.Response(200)

    client.app.state.models.transport = httpx.MockTransport(downloading)
    body = {"repo": "someone/New-GGUF", "path": "New-Q4.gguf"}
    for _ in range(2):
        res = client.post("/api/models/download", json=body)
        assert res.status_code == 200 and res.json()["state"] == "starting"
        assert client.get("/api/models").json()["downloads"][0]["name"] == body["path"]
        assert client.delete(f"/api/models/download/chat/{body['path']}").status_code == 200
        assert client.get("/api/models").json()["downloads"] == []


def test_an_unmanaged_running_embed_server_blocks_activation(client):
    from gz.llm.client import Status

    app = client.app
    model = app.state.models
    folder = model.dirs["embed"]
    folder.mkdir(parents=True)
    for name in ("first.gguf", "second.gguf"):
        (folder / name).write_bytes(b"GGUF")
    model.activate("embed", "first.gguf")

    async def status():
        return Status(url="http://localhost:1", state="ok", ok=True, model="first")

    app.state.llm.embed_client.status = status
    res = client.post("/api/models/activate", json={"role": "embed", "name": "second.gguf"})
    assert res.status_code == 409
    assert model.active()["embed"] == "first.gguf" and app.state.llm.embedder.model == "first"


def test_managed_embed_switch_waits_for_the_expected_model_and_rolls_back(client):
    from types import SimpleNamespace

    from gz.llm.client import Status

    state = client.app.state
    files, srv = state.models, state.servers
    folder = files.dirs["embed"]
    folder.mkdir(parents=True)
    for name in ("first.gguf", "second.gguf"):
        (folder / name).write_bytes(b"GGUF")
    files.activate("embed", "first.gguf")
    running, refuse_new = "first", True
    srv.unit = lambda _: SimpleNamespace(loaded=True, active="active" if running else "inactive")

    async def control(role, action, run_active):
        nonlocal running
        selected = files.active()[role].removesuffix(".gguf")
        running = None if action == "stop" else ("wrong" if refuse_new and selected == "second" else selected)

    async def status():
        return Status(url="http://localhost:1", ok=bool(running), state="ok" if running else "down", model=running)

    srv.control = control
    state.llm.embed_client.status = status
    body = {"role": "embed", "name": "second.gguf"}
    assert client.post("/api/models/activate", json=body).status_code == 409
    assert running == "first" and files.active()["embed"] == "first.gguf" and state.llm.embedder.model == "first"
    refuse_new = False
    assert client.post("/api/models/activate", json=body).json()["restarted"] is True
    assert running == "second" and state.llm.embedder.expected_file == "second.gguf"
