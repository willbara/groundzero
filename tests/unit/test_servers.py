"""Settings → Model's server controls (gz/servers.py), against a stand-in systemctl."""
from __future__ import annotations

import asyncio
import subprocess

import pytest

from gz import servers
from gz.config import Config


def make(units=None, start_script=None, known=("gz-inbox", "gz-inbox-chat")):
    cfg = Config()
    cfg.server.units = units if units is not None else {"app": "gz-inbox", "chat": "gz-inbox-chat", "embed": "gz-inbox-embed"}
    cfg.server.start_script = start_script
    calls: list[list[str]] = []

    def run(cmd):
        calls.append(cmd)
        if cmd[:3] == ["systemctl", "--user", "show"]:
            name = cmd[3]
            if name not in known:
                return subprocess.CompletedProcess(cmd, 0, "LoadState=not-found\nActiveState=inactive\n", "")
            return subprocess.CompletedProcess(cmd, 0, "LoadState=loaded\nActiveState=active\nSubState=running\n"
                                               "MainPID=42\nMemoryCurrent=1048576\nNRestarts=0\n"
                                               "ActiveEnterTimestampMonotonic=1\n", "")
        return subprocess.CompletedProcess(cmd, 0, "", "")
    s = servers.Servers(cfg, run)
    s.managed = bool(cfg.server.units)
    return s, calls


def control(s, service, action, run_active=False):
    return asyncio.run(s.control(service, action, run_active))


def test_unit_state_is_read_from_systemd():
    s, _ = make()
    u = s.unit("chat")
    assert (u.loaded, u.active, u.pid, u.memory) == (True, "active", 42, 1048576)
    assert s.unit("embed").loaded is False


def test_a_known_unit_goes_through_systemctl():
    s, calls = make()
    assert control(s, "chat", "restart") == "restarting"
    assert ["systemctl", "--user", "restart", "gz-inbox-chat"] in [c[-4:] for c in calls]


def test_a_unit_systemd_forgot_is_started_by_the_start_script_at_the_apps_address():
    s, calls = make(start_script="scripts/inbox.sh")
    control(s, "embed", "start")
    cmd = calls[-1]
    assert cmd[0] == "env" and cmd[1] == f"GZ_SERVE_URL={s.cfg.embed.url}" and cmd[-2:] == ["serve", "embed"]


def test_without_a_start_script_a_forgotten_unit_is_refused():
    s, _ = make()
    with pytest.raises(servers.Refused, match="start script"):
        control(s, "embed", "start")


def test_the_app_can_only_be_restarted_and_that_by_a_unit_of_its_own():
    s, calls = make()
    with pytest.raises(servers.Refused):
        control(s, "app", "stop")
    control(s, "app", "restart")
    assert calls[-1][:2] == ["systemd-run", "--user"] and calls[-1][-4:] == ["systemctl", "--user", "restart", "gz-inbox"]


def test_nothing_is_stopped_or_restarted_during_a_run_but_a_start_is_fine():
    s, _ = make()
    for svc, act in (("chat", "stop"), ("chat", "restart"), ("app", "restart")):
        with pytest.raises(servers.Refused, match="run is in progress"):
            control(s, svc, act, run_active=True)
    control(s, "chat", "start", run_active=True)


def test_unmanaged_servers_are_shown_but_not_controlled():
    s, calls = make(units={})
    assert s.unit("chat") is None
    with pytest.raises(servers.Refused, match="not run by systemd"):
        control(s, "chat", "restart")
    assert calls == []


def test_a_failed_command_reports_its_last_line():
    s, _ = make()
    show = s.run
    s.run = lambda cmd: show(cmd) if cmd[2] == "show" else subprocess.CompletedProcess(
        cmd, 1, "", "warming up\nJob failed: unit masked\n")
    with pytest.raises(servers.Refused, match="unit masked"):
        control(s, "chat", "stop")


def test_cpu_or_gpu_is_the_pages_choice_then_the_units_then_config(tmp_path, monkeypatch):
    s, calls = make(known=("gz-inbox", "gz-inbox-chat", "gz-inbox-embed"))
    s.run_dir = tmp_path
    base = s.run

    def run(cmd):
        if cmd[-1] == "-pEnvironment":
            return subprocess.CompletedProcess(cmd, 0, "Environment=GZ_PROFILE=gpu GZ_CHAT_URL=x\n", "")
        return base(cmd)
    s.run = run
    s.cfg.runtime.profile = "cpu"
    assert s.profile("chat") == "gpu"                 # the unit's own
    s.cfg.server.units = {"chat": "gz-inbox-chat"}
    monkeypatch.setattr(s, "gpu_available", lambda: False)
    with pytest.raises(servers.Refused, match="GPU"):
        asyncio.run(s.set_profile("chat", "gpu", False))
    assert asyncio.run(s.set_profile("chat", "cpu", False)) == "restarting"
    assert (tmp_path / "chat.profile").read_text().strip() == "cpu" and s.profile("chat") == "cpu"
    assert ["systemctl", "--user", "restart", "gz-inbox-chat"] in [c[-4:] for c in calls]
    with pytest.raises(servers.Refused, match="run"):
        asyncio.run(s.set_profile("chat", "cpu", True))   # running, and a run is going


def test_reasoning_is_off_until_the_page_turns_it_on_for_any_model(tmp_path):
    s, calls = make()
    s.run_dir = tmp_path
    assert s.reasoning() == {"on": False} and servers.reasoning_on(tmp_path) is False
    s.cfg.server.units = {"chat": "gz-inbox-chat"}
    assert asyncio.run(s.set_reasoning(True, False)) == "restarting"
    assert (tmp_path / "chat.reasoning").read_text().strip() == "on"
    assert s.reasoning() == {"on": True} and servers.reasoning_on(tmp_path) is True
    assert ["systemctl", "--user", "restart", "gz-inbox-chat"] in [c[-4:] for c in calls]
    with pytest.raises(servers.Refused, match="run is in progress"):
        asyncio.run(s.set_reasoning(False, True))
    assert s.reasoning() == {"on": True}                        # a refused change leaves the file alone
    asyncio.run(s.set_reasoning(False, False))
    assert servers.reasoning_on(tmp_path) is False


def test_without_systemd_the_reasoning_choice_is_refused(tmp_path):
    s, _ = make(units={})
    s.run_dir = tmp_path
    with pytest.raises(servers.Refused, match="not run by systemd"):
        asyncio.run(s.set_reasoning(True, False))
    assert not (tmp_path / "chat.reasoning").exists()
