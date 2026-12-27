"""Settings → Model's llama.cpp build: which llama-server the model servers run, and getting newer ones.

Each model server runs one llama-server, the CPU or the GPU build (gz/servers.py). The builds config/models.toml names
(`[runtime] llama_server_cpu` / `llama_server_gpu`) are the defaults. This module adds release builds from GitHub:

* `releases()` lists the newest ones, with the size of the file this machine would need (`FLAVORS`).
* `install()` downloads one into `.local/llama-builds/<tag>-<cpu|gpu|gpu-vulkan>/`, checks each archive against the sha256 GitHub
  records for it, unpacks it beside its libraries, and runs `llama-server --version` before keeping it.
* `select()` writes the page's choice to `data/run/llama.<cpu|gpu>`; scripts/llama.sh `run` reads it when a unit starts
  (hand-started servers, tests and benchmarks ignore it, like the CPU/GPU choice). No file means the config's build.

The build config/models.toml names as `llama_build` / `llama_commit` is the one the benchmarks were measured on; scores
compare only within one build.

Names are checked so nothing outside `.local/llama-builds/` is read, written or removed.
"""
from __future__ import annotations

import asyncio
import hashlib
import os
import re
import shutil
import subprocess
import tarfile
import time
from dataclasses import dataclass, field
from pathlib import Path

import httpx

from .config import ROOT, Config

PROFILES = ("cpu", "gpu")
# the GitHub release asset flavour for each profile: the plain Linux x64 build (it picks the best CPU code at run time),
# CUDA 13.5 with its runtime libraries in a second archive, or Vulkan
FLAVORS = {"cpu": "ubuntu-x64", "gpu": "ubuntu-cuda-13.5-x64", "gpu-vulkan": "ubuntu-vulkan-x64"}
API = "https://api.github.com/repos/ggml-org/llama.cpp"
DOWNLOAD = "https://github.com/ggml-org/llama.cpp/releases/download"
TAG = re.compile(r"^b\d{1,7}$")
ID = re.compile(r"^(b\d{1,7})-(cpu|gpu)(?:(?<=gpu)-vulkan)?$")
VERSION = re.compile(r"build (\d+), commit ([0-9a-f]{7,40})")
RUNNING = ("starting", "downloading", "verifying", "unpacking")
SPARE = 2 * 1024**3
CACHE_S = 600


class Refused(Exception):
    """Not allowed, or not possible now (HTTP 409)."""


@dataclass
class Install:
    id: str
    tag: str
    profile: str
    variant: str
    total: int = 0
    done: int = 0
    state: str = "starting"   # starting | downloading | verifying | unpacking | done | failed | cancelled
    error: str = ""
    started: float = field(default_factory=time.time)
    task: asyncio.Task | None = None

    def as_dict(self) -> dict:
        return {k: v for k, v in self.__dict__.items() if k != "task"}


def build_id(tag: str, profile: str) -> str:
    return f"{tag}-{profile}"


def read_version(binary: Path) -> dict | None:
    """{build, commit} from `llama-server --version`, or None if it won't run. The libraries sit beside the binary."""
    env = {**os.environ, "LD_LIBRARY_PATH": f"{binary.parent}{os.pathsep}{os.environ.get('LD_LIBRARY_PATH', '')}".rstrip(os.pathsep)}
    try:
        out = subprocess.run([str(binary), "--version"], capture_output=True, text=True, timeout=15, env=env, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    m = VERSION.search(out.stdout + out.stderr)
    return {"build": int(m.group(1)), "commit": m.group(2)} if m else None


class LlamaBuilds:
    def __init__(self, cfg: Config, transport: httpx.AsyncBaseTransport | None = None, root: Path | None = None):
        root = root or ROOT
        self.cfg, self.transport, self.root = cfg, transport, root
        self.dir = root / ".local" / "llama-builds"
        self.run_dir = root / "data" / "run"
        self.installs: dict[str, Install] = {}
        self._versions: dict[tuple[str, float], dict | None] = {}
        self._releases: tuple[float, list[dict]] | None = None

    # ── what the servers run ──
    def _path(self, p: str) -> Path:
        q = Path(os.path.expanduser(p))
        return q if q.is_absolute() else self.root / q

    def default_binary(self, profile: str) -> Path:
        return self._path(self.cfg.runtime.llama_server_gpu if profile == "gpu" else self.cfg.runtime.llama_server_cpu)

    def selected(self, profile: str) -> str | None:
        """The installed build the page chose for this side, or None for the config's."""
        try:
            name = (self.run_dir / f"llama.{profile}").read_text().strip()
        except OSError:
            return None
        m = ID.match(name)
        return name if m and m.group(2) == profile and (self.dir / name / "llama-server").is_file() else None

    def binary(self, profile: str) -> Path:
        s = self.selected(profile)
        return self.dir / s / "llama-server" if s else self.default_binary(profile)

    def version(self, binary: Path) -> dict | None:
        try:
            key = (str(binary), binary.stat().st_mtime)
        except OSError:
            return None
        if key not in self._versions:
            self._versions[key] = read_version(binary)
        return self._versions[key]

    def _size(self, folder: Path) -> int:
        return sum(f.stat().st_size for f in folder.rglob("*") if f.is_file())

    def _named(self, v: dict) -> bool:
        cfg = self.cfg.runtime
        return bool(TAG.match(cfg.llama_build) and cfg.llama_commit and v["commit"].startswith(cfg.llama_commit[:7]) and v["build"] != int(cfg.llama_build[1:]))

    def listing(self) -> dict:
        """Every installed build, what each side runs now, and the installs in progress (blocking: runs the binaries)."""
        chosen = {p: self.selected(p) for p in PROFILES}
        installed = []
        if self.dir.is_dir():
            for d in sorted(self.dir.iterdir(), key=lambda x: x.name, reverse=True):
                m = ID.match(d.name)
                if not (m and (d / "llama-server").is_file()):
                    continue
                if (d / "llama-server").resolve() == self.default_binary(m.group(2)).resolve():
                    continue   # the config's own build: listed as the built-in one
                v = self.version(d / "llama-server")
                installed.append({"id": d.name, "tag": m.group(1), "profile": m.group(2), "build": v and v["build"], "commit": v and v["commit"],
                                  "size": self._size(d), "active": chosen[m.group(2)] == d.name})
        installed.sort(key=lambda b: (b["profile"], -(b["build"] or 0)))
        profiles = {}
        for p in PROFILES:
            b = self.default_binary(p)
            v = self.version(b) if b.is_file() else None
            if v and self._named(v):   # a source build reports "build 1": the config knows which release it was cut from
                v = {**v, "build": int(self.cfg.runtime.llama_build[1:])}
            using = self.version(self.binary(p)) if chosen[p] else v
            default_id = b.parent.name if b.parent.parent == self.dir and ID.fullmatch(b.parent.name) else None
            active_id = chosen[p] or default_id or ""
            variant = "gpu-vulkan" if active_id.endswith("-vulkan") else p
            profiles[p] = {
                "flavor": FLAVORS[variant], "selected": chosen[p], "defaultId": default_id,
                "default": {"present": b.is_file(), "build": v and v["build"], "commit": v and v["commit"]},
                "using": {"build": using and using["build"], "commit": using and using["commit"]},
            }
        return {"profiles": profiles, "installed": installed, "downloads": [i.as_dict() for i in self.installs.values()]}

    def select(self, profile: str, build: str | None) -> None:
        """Choose an installed build for a side, or None for the config's. Doesn't restart anything."""
        if profile not in PROFILES:
            raise ValueError(f"unknown profile {profile}")
        f = self.run_dir / f"llama.{profile}"
        if build is None:
            f.unlink(missing_ok=True)
            return
        m = ID.match(build or "")
        if not m or m.group(2) != profile or not (self.dir / build / "llama-server").is_file():
            raise Refused(f"{build} isn't installed for the {profile.upper()} side")
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(build + "\n")

    def remove(self, build: str) -> None:
        m = ID.match(build or "")
        if not m or not (self.dir / build).is_dir():
            raise Refused(f"{build} isn't installed")
        if (self.dir / build / "llama-server").resolve() == self.default_binary(m.group(2)).resolve():
            raise Refused("The configured default build cannot be removed.")
        if any(self.selected(p) == build for p in PROFILES):
            raise Refused(f"{build} is in use. Choose another build first.")
        if (i := self.installs.get(build)) and i.state in RUNNING:
            raise Refused(f"{build} is still installing")
        shutil.rmtree(self.dir / build)
        self.installs.pop(build, None)

    # ── GitHub ──
    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=httpx.Timeout(30, read=120), follow_redirects=True, transport=self.transport,
                                 headers={"User-Agent": self.cfg.ingest.user_agent, "Accept": "application/vnd.github+json"})

    @staticmethod
    def _assets(release: dict, profile: str) -> list[dict]:
        """The archives a build for this side needs: the program, and for CUDA its runtime libraries too."""
        tag, flavor = release["tag_name"], FLAVORS[profile]
        want = [f"llama-{tag}-bin-{flavor}.tar.gz"] + ([f"cudart-llama-{tag}-bin-{flavor}.tar.gz"] if profile == "gpu" else [])
        by = {a["name"]: a for a in release.get("assets", [])}
        return [by[n] for n in want if n in by] if all(n in by for n in want[:1]) else []

    async def releases(self, refresh: bool = False) -> list[dict]:
        """The newest releases with the download size each side needs. Kept ten minutes, so the page can ask freely."""
        if self._releases and not refresh and time.time() - self._releases[0] < CACHE_S:
            return self._releases[1]
        try:
            async with self._client() as c:
                r = await c.get(f"{API}/releases", params={"per_page": 20})
        except httpx.HTTPError as e:
            raise Refused(f"Couldn't reach GitHub: {type(e).__name__}") from e
        if r.status_code != 200:
            raise Refused(f"GitHub answered {r.status_code}" + (" (too many requests; try again later)" if r.status_code in (403, 429) else ""))
        out = []
        for rel in r.json():
            if not TAG.match(rel.get("tag_name", "")):
                continue
            sizes = {p: sum(a["size"] for a in self._assets(rel, p)) or None for p in FLAVORS}
            out.append({"tag": rel["tag_name"], "published": rel.get("published_at"), "size": sizes})
        self._releases = (time.time(), out)
        return out

    # ── installing ──
    def install(self, tag: str, profile: str, *, vulkan: bool = False) -> Install:
        if not TAG.match(tag or "") or profile not in PROFILES:
            raise Refused("Give a build number such as b13559, for the CPU or the GPU side")
        if vulkan and profile != "gpu":
            raise Refused("Vulkan requires the GPU profile")
        variant = "gpu-vulkan" if vulkan else profile
        key = build_id(tag, variant)
        if (self.dir / key / "llama-server").exists():
            raise Refused(f"{key} is already installed")
        if key in self.installs and self.installs[key].state in RUNNING:
            raise Refused(f"{key} is already installing")
        i = Install(key, tag, profile, variant)
        i.task = asyncio.create_task(self._fetch(i))
        self.installs[key] = i
        return i

    async def cancel(self, build: str) -> None:
        i = self.installs.get(build)
        if not i:
            raise Refused(f"No install of {build}")
        if i.task and not i.task.done():
            i.task.cancel()
            await asyncio.gather(i.task, return_exceptions=True)
        self.installs.pop(build, None)

    async def _fetch(self, i: Install) -> None:
        part = self.dir / f".{i.id}.part"
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
            shutil.rmtree(part, ignore_errors=True)
            part.mkdir()
            async with self._client() as c:
                r = await c.get(f"{API}/releases/tags/{i.tag}")
                if r.status_code == 404:
                    raise Refused(f"GitHub has no release {i.tag}")
                if r.status_code != 200:
                    raise Refused(f"GitHub answered {r.status_code}")
                assets = self._assets(r.json(), i.variant)
                if not assets:
                    raise Refused(f"{i.tag} has no {FLAVORS[i.variant]} build")
                if any(not str(a.get("digest", "")).startswith("sha256:") for a in assets):
                    raise Refused("GitHub gives no checksum for this release, so it can't be checked")
                i.total = sum(a["size"] for a in assets)
                free = shutil.disk_usage(self.dir).free
                if free - i.total * 2 < SPARE:
                    raise Refused(f"Not enough disk: about {i.total * 2 / 1e9:.1f} GB needed while unpacking, {free / 1e9:.1f} GB free")
                i.state = "downloading"
                files = []
                for a in assets:
                    dest, h = part / a["name"], hashlib.sha256()
                    async with c.stream("GET", f"{DOWNLOAD}/{i.tag}/{a['name']}") as s:
                        if s.status_code != 200:
                            raise Refused(f"GitHub answered {s.status_code} for {a['name']}")
                        with dest.open("wb") as f:
                            async for chunk in s.aiter_bytes(1 << 20):
                                f.write(chunk)
                                h.update(chunk)
                                i.done += len(chunk)
                    i.state = "verifying" if a is assets[-1] else i.state
                    if "sha256:" + h.hexdigest() != a["digest"]:
                        raise Refused(f"The checksum of {a['name']} doesn't match GitHub's")
                    files.append(dest)
            i.state = "unpacking"
            out = part / "unpacked"
            await asyncio.to_thread(self._unpack, files, out)
            binary = out / "llama-server"
            v = await asyncio.to_thread(read_version, binary) if binary.is_file() else None
            if not v:
                raise Refused("The build was unpacked but llama-server won't run on this computer")
            if f"b{v['build']}" != i.tag:
                raise Refused(f"The program says it is build {v['build']}, not {i.tag}")
            os.replace(out, self.dir / i.id)
            shutil.rmtree(part, ignore_errors=True)
            i.state = "done"
        except asyncio.CancelledError:
            i.state = "cancelled"
            shutil.rmtree(part, ignore_errors=True)
            self.installs.pop(i.id, None)
            raise
        except (Refused, httpx.HTTPError, OSError, tarfile.TarError, ValueError) as e:
            i.state, i.error = "failed", str(e) or type(e).__name__
            shutil.rmtree(part, ignore_errors=True)

    @staticmethod
    def _unpack(archives: list[Path], dest: Path) -> None:
        """Each archive has one top folder: flatten it so llama-server sits beside its libraries. Nothing may land
        outside `dest` (tarfile's "data" filter refuses links and paths that leave it)."""
        dest.mkdir()
        for a in archives:
            with tarfile.open(a, "r:gz") as t:
                for m in t.getmembers():
                    parts = Path(m.name).parts[1:]
                    if not parts:
                        continue
                    m.name = str(Path(*parts))
                    t.extract(m, dest, filter="data")
            a.unlink()

    async def close(self) -> None:
        tasks = [i.task for i in self.installs.values() if i.task and not i.task.done()]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
