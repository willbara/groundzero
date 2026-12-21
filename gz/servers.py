"""The app's own servers, as Settings → Model shows and controls them: this app, the chat model and the embedding
model. Each runs as a systemd --user unit. Their names are `server.units` (the homelab's installed units by default;
scripts/inbox.sh passes the live inbox's). State comes from systemd and from each server's own health check.

Start, stop and restart go through `systemctl --user`. A unit that systemd no longer knows (the inbox's are transient
and vanish once stopped) is started by `server.start_script SERVICE`, which defines it (scripts/inbox.sh serve).
Without systemd (a container, tests) the servers are only shown, never controlled.

Each model server runs on the CPU or the GPU build of llama-server. The page's choice is a file, data/run/<name>.profile,
which scripts/llama.sh reads when a unit starts it (`run`); hand-started servers (`start`: tests, benchmarks) ignore it.
So is the chat model's reasoning choice (data/run/chat.reasoning).

Nothing is stopped or restarted while a run is active, so a click can't break one. Stopping or restarting the app
itself is handed to a short-lived unit of its own, so it outlives this process. A stopped app can't be started from
its own page, so the page says which command does it (`app_start`).
"""
from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .config import ROOT, Config

SERVICES = ("app", "chat", "embed")
PROFILES = ("cpu", "gpu")
ACTIONS = ("start", "stop", "restart")
# the units the start scripts make, which systemd forgets once they stop; an installed unit is started by its name
APP_START = {"gz-serve": "scripts/serve.sh", "gz-inbox": "scripts/inbox.sh start"}
PROPS = ("LoadState", "ActiveState", "SubState", "MainPID", "MemoryCurrent", "NRestarts", "ActiveEnterTimestampMonotonic")

Runner = Callable[[list[str]], "subprocess.CompletedProcess[str]"]
REASONING_FILE = "chat.reasoning"   # "on" or "off"; scripts/llama.sh run turns it into --reasoning on|off


def reasoning_on(run_dir: Path = ROOT / "data" / "run") -> bool:
    """The page's reasoning choice for the chat model. Off unless the file says on."""
    try:
        return (run_dir / REASONING_FILE).read_text().strip() == "on"
    except OSError:
        return False


def _run(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=120, cwd=ROOT, check=False)


class Refused(Exception):
    """The action is not allowed now (HTTP 409)."""


@dataclass
class Unit:
    name: str
    loaded: bool
    active: str           # active | activating | deactivating | inactive | failed | unknown
    pid: int | None
    memory: int | None    # bytes
    restarts: int | None
    since_s: float | None  # seconds in its current active state


class Servers:
    def __init__(self, cfg: Config, run: Runner = _run):
        self.cfg, self.run = cfg, run
        self.model_lock = asyncio.Lock()
        self.managed = shutil.which("systemctl") is not None and bool(cfg.server.units)
        self.run_dir = ROOT / "data" / "run"   # where the CPU/GPU choice is kept (scripts/llama.sh reads it)
        self.log_file = ROOT / "data" / "logs" / "gz.log"

    def unit_name(self, service: str) -> str | None:
        return self.cfg.server.units.get(service)

    def unit(self, service: str) -> Unit | None:
        name = self.unit_name(service)
        if not self.managed or not name:
            return None
        out = self.run(["systemctl", "--user", "show", name, *(f"-p{p}" for p in PROPS)])
        if out.returncode != 0:
            return Unit(name, False, "unknown", None, None, None, None)
        p = dict(line.split("=", 1) for line in out.stdout.splitlines() if "=" in line)
        num = lambda k: int(p[k]) if p.get(k, "").isdigit() else None  # noqa: E731  ("[not set]" for memory)
        since = None
        if (t := num("ActiveEnterTimestampMonotonic")) and p.get("ActiveState") == "active":
            since = max(0.0, time.clock_gettime(time.CLOCK_MONOTONIC) - t / 1e6)
        return Unit(name, p.get("LoadState") == "loaded", p.get("ActiveState") or "unknown", num("MainPID") or None,
                    num("MemoryCurrent"), num("NRestarts"), since)

    def app_start(self) -> str:
        """The command that starts the app again once it's stopped, from the app's folder."""
        name = self.unit_name("app") or ""
        return APP_START.get(name, f"systemctl --user start {name}")

    # ── CPU or GPU ──
    def gpu_available(self) -> bool:
        b = Path(self.cfg.runtime.llama_server_gpu)
        b = b if b.is_absolute() else ROOT / b
        return b.is_file() and os.access(b, os.X_OK)

    def profile_file(self, service: str) -> Path:
        return self.run_dir / f"{service}.profile"

    def profile(self, service: str) -> str:
        """What the server starts with: the page's choice, else the unit's GZ_PROFILE, else config's runtime.profile."""
        try:
            chosen = self.profile_file(service).read_text().strip()
            if chosen in PROFILES:
                return chosen
        except OSError:
            pass
        name = self.unit_name(service)
        if self.managed and name:
            out = self.run(["systemctl", "--user", "show", name, "-pEnvironment"])
            for part in out.stdout.removeprefix("Environment=").split():
                if part.startswith("GZ_PROFILE=") and part.split("=", 1)[1] in PROFILES:
                    return part.split("=", 1)[1]
        return self.cfg.runtime.profile

    async def set_profile(self, service: str, profile: str, run_active: bool) -> str:
        """Save the choice and restart the server on it if it's running."""
        if service not in ("chat", "embed") or profile not in PROFILES:
            raise ValueError(f"unknown {service} {profile}")
        if profile == "gpu" and not self.gpu_available():
            raise Refused("There's no GPU build of llama-server here (runtime.llama_server_gpu).")
        if not self.managed or not self.unit_name(service):
            raise Refused("This server is not run by systemd here, so it can't be controlled from the page.")
        u = await asyncio.to_thread(self.unit, service)
        running = bool(u and u.loaded and u.active in ("active", "activating"))
        if running and run_active:
            raise Refused("A run is in progress. Wait for it to finish.")
        f = self.profile_file(service)
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(profile + "\n")
        if running:
            await self.control(service, "restart", run_active)
            return "restarting"
        return "saved"

    def reasoning(self) -> dict:
        """Whether the chat model thinks before it answers: the page's choice, off until it says otherwise."""
        return {"on": reasoning_on(self.run_dir)}

    async def set_reasoning(self, on: bool, run_active: bool) -> str:
        """Save the choice and restart the chat server on it if it's running."""
        if not self.managed or not self.unit_name("chat"):
            raise Refused("This server is not run by systemd here, so it can't be controlled from the page.")
        u = await asyncio.to_thread(self.unit, "chat")
        running = bool(u and u.loaded and u.active in ("active", "activating"))
        if running and run_active:
            raise Refused("A run is in progress. Wait for it to finish.")
        f = self.run_dir / REASONING_FILE
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("on\n" if on else "off\n")
        if running:
            await self.control("chat", "restart", run_active)
            return "restarting"
        return "saved"

    def app_log(self, lines: int) -> list[str]:
        """The app's own log file (data/logs/gz.log), last lines, oldest first, as plain text. The journal only
        has them when systemd runs the app; scripts/dev.sh doesn't. Each request the page makes and each health check is left out."""
        f = self.log_file
        try:
            with f.open("rb") as fh:
                fh.seek(0, os.SEEK_END)
                fh.seek(max(0, fh.tell() - 400_000))
                tail = fh.read().decode("utf-8", "replace").splitlines()
        except OSError:
            return []
        out: list[str] = []
        for raw in tail:
            try:
                d = json.loads(raw)
            except ValueError:
                continue
            if not isinstance(d, dict) or d.get("logger") in ("uvicorn.access", "httpx"):
                continue
            ts = str(d.get("ts", ""))
            try:
                ts = datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone().strftime("%I:%M:%S %p").lstrip("0")
            except ValueError:
                pass
            lvl = str(d.get("level", "info"))
            out.append(f"{ts}  {'' if lvl == 'info' else lvl.upper() + '  '}{d.get('msg', '')}" + (f"\n{d['exc']}" if d.get("exc") else ""))
        return "\n".join(out).splitlines()[-lines:]

    def log(self, service: str, lines: int = 40) -> list[str]:
        """The unit's last lines in the journal, oldest first. The app's come from its own log file when it has one."""
        if service == "app" and (own := self.app_log(lines)):
            return own
        name = self.unit_name(service)
        if not self.managed or not name:
            raise Refused("This server is not run by systemd here.")
        out = self.run(["journalctl", "--user", "-u", name, "-n", str(lines), "-o", "cat", "--no-pager"])
        return out.stdout.splitlines()[-lines:]

    def app_process(self) -> dict:
        """This process, as the app row shows it even without systemd."""
        rss = None
        try:
            for line in Path("/proc/self/status").read_text().splitlines():
                if line.startswith("VmRSS:"):
                    rss = int(line.split()[1]) * 1024
        except OSError:
            pass
        return {"pid": os.getpid(), "memory": rss}

    async def control(self, service: str, action: str, run_active: bool) -> str:
        """Do it, or raise Refused. Returns what was done, for the page's message."""
        if service not in SERVICES or action not in ACTIONS:
            raise ValueError(f"unknown {service} {action}")
        if not self.managed or not (name := self.unit_name(service)):
            raise Refused("This server is not run by systemd here, so it can't be controlled from the page.")
        if service == "app" and action == "start":
            raise Refused("The app is already running.")
        if action != "start" and run_active:
            raise Refused("A run is in progress. Wait for it to finish.")
        u = await asyncio.to_thread(self.unit, service)
        if service == "app":
            if not (u and u.loaded):
                raise Refused(f"systemd doesn't know {name}. Stop or restart the app where you started it.")
            # a unit of its own, a second from now: systemctl run from inside this unit would be stopped with it
            cmd = ["systemd-run", "--user", "--collect", "--quiet", "--on-active=1", "systemctl", "--user", action, name]
        elif u and u.loaded:
            cmd = ["systemctl", "--user", action, name]
        elif action == "stop":
            return f"{name} is not running"
        elif self.cfg.server.start_script:
            cmd = [str(ROOT / self.cfg.server.start_script), "serve", service]
        else:
            raise Refused(f"systemd doesn't know {name}, and no start script is set (server.start_script).")
        env_url = {"chat": self.cfg.chat.url, "embed": self.cfg.embed.url}.get(service)
        out = await asyncio.to_thread(self.run, cmd if not env_url else ["env", f"GZ_SERVE_URL={env_url}", *cmd])
        if out.returncode != 0:
            raise Refused((out.stderr or out.stdout).strip().splitlines()[-1] if (out.stderr or out.stdout).strip()
                          else f"{' '.join(cmd[:3])} failed ({out.returncode})")
        return {"start": "started", "stop": "stopped", "restart": "restarting"}[action]
