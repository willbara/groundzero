"""Settings → Model's llama.cpp build (gz/llamabuilds.py, /api/llama): listing, installing from a made-up GitHub, choosing and
removing a build. No network: GitHub is an httpx mock, and the "llama-server" in the archives is a shell script."""
from __future__ import annotations

import json
import time

import pytest
from llamafix import archive, github

from gz.llamabuilds import LlamaBuilds, Refused


@pytest.fixture
def llama(client, tmp_path):
    def make(transport=None):
        client.app.state.llama = LlamaBuilds(client.app.state.cfg, transport=transport, root=tmp_path)
        return client.app.state.llama
    return make


def wait(client, tag, profile="cpu", states=("done", "failed")):
    for _ in range(200):
        d = next((x for x in client.get("/api/llama").json()["downloads"] if x["id"] == f"{tag}-{profile}"), None)
        if d and d["state"] in states:
            return d
        time.sleep(0.05)
    raise AssertionError("the install never finished")


def test_nothing_installed_and_no_default_binary_in_a_bare_folder(client, llama):
    llama()
    d = client.get("/api/llama").json()
    assert d["installed"] == [] and d["downloads"] == []
    assert d["profiles"]["cpu"]["default"]["present"] is False and d["profiles"]["cpu"]["using"]["build"] is None
    assert d["profiles"]["cpu"]["selected"] is None


def test_releases_say_what_each_side_would_download(client, llama):
    llama(github({13559: archive(13559), 13558: archive(13558)}))
    rel = client.get("/api/llama/releases").json()["releases"]
    assert [r["tag"] for r in rel] == ["b13559", "b13558"]
    # the CUDA side needs the runtime libraries too, so it is the bigger download
    assert rel[0]["size"]["gpu"] > rel[0]["size"]["cpu"] > 0


def test_a_release_is_downloaded_checked_unpacked_and_listed(client, llama, tmp_path):
    llama(github({13559: archive(13559)}))
    assert client.post("/api/llama/install", json={"tag": "b13559", "profile": "cpu"}).status_code == 200
    assert wait(client, "b13559")["state"] == "done"
    d = client.get("/api/llama").json()
    [b] = d["installed"]
    assert (b["id"], b["tag"], b["profile"], b["build"], b["commit"], b["active"]) == ("b13559-cpu", "b13559", "cpu", 13559, "abcdef123", False)
    # flattened: the program sits beside its libraries, and the archive itself is gone
    folder = tmp_path / ".local" / "llama-builds" / "b13559-cpu"
    assert (folder / "llama-server").is_file() and (folder / "libggml.so").is_file()
    assert not list(folder.glob("*.tar.gz")) and not list((tmp_path / ".local" / "llama-builds").glob(".*.part"))
    assert client.post("/api/llama/install", json={"tag": "b13559", "profile": "cpu"}).status_code == 409   # already there


def test_vulkan_and_cuda_coexist_and_only_the_gpu_can_select_them(client, llama, tmp_path, monkeypatch):
    builds = llama(github({13559: archive(13559)}))
    monkeypatch.setattr("gz.llamabuilds.ROOT", tmp_path)
    sizes = client.get("/api/llama/releases").json()["releases"][0]["size"]
    assert 0 < sizes["gpu-vulkan"] < sizes["gpu"]
    assert client.post("/api/llama/install", json={"tag": "b13559", "profile": "cpu", "vulkan": True}).status_code == 409
    for vulkan, variant in ((True, "gpu-vulkan"), (False, "gpu")):
        assert client.post("/api/llama/install", json={"tag": "b13559", "profile": "gpu", "vulkan": vulkan}).is_success
        assert wait(client, "b13559", variant)["state"] == "done"
    name = "b13559-gpu-vulkan"
    assert not (builds.dir / name / "libcudart.so").exists()
    assert client.put("/api/llama/cpu", json={"build": name}).status_code == 409
    assert client.put("/api/llama/gpu", json={"build": name}).is_success
    assert builds.binary("gpu") == builds.dir / name / "llama-server"
    assert client.app.state.servers.gpu_available()
    assert builds.listing()["profiles"]["gpu"]["flavor"] == "ubuntu-vulkan-x64"
    assert client.delete(f"/api/llama/builds/{name}").status_code == 409
    builds.cfg.runtime.llama_server_gpu = str(builds.dir / "b13559-gpu" / "llama-server")
    assert builds.listing()["profiles"]["gpu"]["defaultId"] == "b13559-gpu"
    assert client.delete("/api/llama/builds/b13559-gpu").status_code == 409


def test_the_gpu_build_brings_its_runtime_libraries(client, llama, tmp_path):
    llama(github({13559: archive(13559)}))
    client.post("/api/llama/install", json={"tag": "b13559", "profile": "gpu"})
    assert wait(client, "b13559", "gpu")["state"] == "done"
    folder = tmp_path / ".local" / "llama-builds" / "b13559-gpu"
    assert (folder / "llama-server").is_file() and (folder / "libcudart.so").is_file()


def test_a_wrong_checksum_keeps_nothing(client, llama, tmp_path):
    llama(github({13559: archive(13559)}, wrong_digest=True))
    client.post("/api/llama/install", json={"tag": "b13559", "profile": "cpu"})
    d = wait(client, "b13559")
    assert d["state"] == "failed" and "checksum" in d["error"]
    assert client.get("/api/llama").json()["installed"] == []
    assert not list((tmp_path / ".local" / "llama-builds").iterdir())


def test_a_program_that_is_not_the_build_it_was_published_as_is_refused(client, llama):
    llama(github({13559: archive(13559)}, claim={13559: 12000}))
    client.post("/api/llama/install", json={"tag": "b13559", "profile": "cpu"})
    d = wait(client, "b13559")
    assert d["state"] == "failed" and "12000" in d["error"]
    assert client.get("/api/llama").json()["installed"] == []


def test_an_archive_cannot_write_outside_its_folder(client, llama, tmp_path):
    llama(github({13559: archive(13559, evil=True)}))
    client.post("/api/llama/install", json={"tag": "b13559", "profile": "cpu"})
    assert wait(client, "b13559")["state"] == "failed"
    assert not list(tmp_path.rglob("escaped.txt")) and client.get("/api/llama").json()["installed"] == []


def test_an_unknown_release_or_a_bad_name_is_refused(client, llama):
    llama(github({13559: archive(13559)}))
    for body in ({"tag": "../etc", "profile": "cpu"}, {"tag": "b1", "profile": "tpu"}, {"tag": "latest", "profile": "cpu"}):
        assert client.post("/api/llama/install", json=body).status_code == 409
    client.post("/api/llama/install", json={"tag": "b9", "profile": "cpu"})
    assert "no release" in wait(client, "b9")["error"]


def test_choosing_and_removing_a_build(client, llama, tmp_path):
    llama(github({13559: archive(13559)}))
    client.post("/api/llama/install", json={"tag": "b13559", "profile": "cpu"})
    wait(client, "b13559")
    # a build belongs to one side
    assert client.put("/api/llama/gpu", json={"build": "b13559-cpu"}).status_code == 409
    assert client.put("/api/llama/cpu", json={"build": "b1-cpu"}).status_code == 409
    assert client.put("/api/llama/tpu", json={"build": None}).status_code == 404
    r = client.put("/api/llama/cpu", json={"build": "b13559-cpu"})
    assert r.status_code == 200 and r.json()["restarted"] == []   # nothing running to restart here
    assert (tmp_path / "data" / "run" / "llama.cpu").read_text().strip() == "b13559-cpu"
    d = client.get("/api/llama").json()
    assert d["profiles"]["cpu"]["selected"] == "b13559-cpu" and d["profiles"]["cpu"]["using"]["build"] == 13559
    assert d["installed"][0]["active"] is True
    assert client.delete("/api/llama/builds/b13559-cpu").status_code == 409   # in use
    assert client.put("/api/llama/cpu", json={"build": None}).status_code == 200
    assert not (tmp_path / "data" / "run" / "llama.cpu").exists()
    assert client.delete("/api/llama/builds/b13559-cpu").status_code == 200
    assert client.get("/api/llama").json()["installed"] == []
    for bad in ("..", "../..", "b1-cpu/../../x", "nope"):
        with pytest.raises(Refused):
            client.app.state.llama.remove(bad)


def test_a_switch_that_cannot_restart_the_server_puts_the_old_choice_back(client, llama, tmp_path, monkeypatch):
    """A running unit whose model never answers on the new build: the choice is undone and the servers restarted."""
    import subprocess

    from gz.servers import Servers

    lb = llama(github({13559: archive(13559)}))
    client.post("/api/llama/install", json={"tag": "b13559", "profile": "cpu"})
    wait(client, "b13559")
    cfg = client.app.state.cfg
    cfg.server.units = {"app": "gz-app", "chat": "gz-chat", "embed": "gz-embed"}
    calls = []

    def run(cmd):
        calls.append(cmd)
        out = "LoadState=loaded\nActiveState=active\n" if cmd[:3] == ["systemctl", "--user", "show"] else ""
        return subprocess.CompletedProcess(cmd, 0, out, "")
    srv = Servers(cfg, run)
    srv.managed, srv.run_dir = True, tmp_path / "data" / "run"
    client.app.state.servers = srv

    async def never(client_, seconds=90):
        return False
    import gz.api.routes_llama as routes
    monkeypatch.setattr(routes, "_up", never)
    r = client.put("/api/llama/cpu", json={"build": "b13559-cpu"})
    assert r.status_code == 409 and "didn't start" in r.json()["detail"]
    assert lb.selected("cpu") is None
    restarts = [c for c in calls if "restart" in c and "systemctl" in c]
    assert len(restarts) == 2   # onto the new build, then back
    assert json.dumps(client.get("/api/llama").json()["profiles"]["cpu"]["selected"]) == "null"
