"""Settings → Model's model files: the GGUF files in `models/chat/` and `models/embedding/`, which one each server
loads, and downloads from Hugging Face.

Each server loads the file its symlink names (`models/chat.gguf`, `models/embed.gguf`, from config/models.toml); each
link points into its own folder. Choosing another file repoints that link and the server loads it on its next start.
A new embedding model gets its own vector cache (its name in `[embed_models]`), so the articles in the window are
embedded again on the next run; the grouping threshold was tuned on the tested model. Only the files the final test
covered count as tested (TESTED). Files that sit loose in `models/` (the layout before the two folders) are moved
into their folder when the app starts.

Who may do this is the app's usual rule (gz/auth.py): requests addressed to this machine, or with the access token.
Names are checked so nothing outside `models/` is read, written or removed.
"""
from __future__ import annotations

import asyncio
import hashlib
import os
import re
import shutil
import struct
import time
from dataclasses import dataclass, field
from pathlib import Path

import httpx

from .config import ROOT, Config

ROLES = ("chat", "embed")
FOLDERS = {"chat": "chat", "embed": "embedding"}
# what the final test and the clustering thresholds were measured with (docs/research/GROUP_CHECK.md)
TESTED = {"chat": "Qwen3.5-4B-Q4_K_M.gguf", "embed": "multilingual-e5-small-spm-Q8_0.gguf"}
HF = "https://huggingface.co"
NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*\.gguf$")
REPO = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*$")
QUANT = re.compile(r"(?i)(?:^|[-_.])((?:UD-)?(?:I?Q\d(?:_[A-Z0-9]+)*|BF16|F16|F32))(?=\.gguf$|[-_.])")
RUNNING = ("starting", "downloading", "verifying")
SPARE = 2 * 1024**3  # a download must leave this much free
# architectures that embed rather than chat: never offered as the chat model, and filed under embedding when found loose
EMBEDDERS = re.compile(r"bert|t5encoder|embedding")


class Refused(Exception):
    """Not allowed, or not possible now (HTTP 409)."""


def quant(name: str) -> str:
    m = QUANT.search(name)
    return m.group(1).upper() if m else ""


def architecture(path: Path) -> str:
    """general.architecture from the GGUF header (llama.cpp writes it first), or "" if it can't be read."""
    try:
        with path.open("rb") as f:
            head = f.read(1 << 16)
    except OSError:
        return ""
    key = b"general.architecture"
    i = head.find(key)
    if not head.startswith(b"GGUF") or i < 0:
        return ""
    try:
        kind, n = struct.unpack_from("<IQ", head, i + len(key))
        return head[i + len(key) + 12:i + len(key) + 12 + n].decode() if kind == 8 and n < 64 else ""
    except (struct.error, UnicodeDecodeError):
        return ""


@dataclass
class Download:
    role: str
    name: str
    repo: str
    path: str
    total: int = 0
    done: int = 0
    state: str = "starting"   # starting | downloading | verifying | done | failed | cancelled
    error: str = ""
    started: float = field(default_factory=time.time)
    task: asyncio.Task | None = None

    def as_dict(self) -> dict:
        return {k: v for k, v in self.__dict__.items() if k != "task"}


class ModelFiles:
    def __init__(self, cfg: Config, transport: httpx.AsyncBaseTransport | None = None, root: Path = ROOT):
        self.cfg, self.transport = cfg, transport
        # models/ normally (a test's own folder in tests): the links are in it, the files in a folder per role
        self.links = {"chat": root / cfg.chat.model, "embed": root / cfg.embed.model}
        self.dir = self.links["chat"].parent
        self.dirs = {r: self.dir / f for r, f in FOLDERS.items()}
        self.downloads: dict[str, Download] = {}
        self._arch: dict[tuple[str, float], str] = {}
        self.tidy()

    def _key(self, role: str, name: str) -> str:
        return f"{role}/{name}"

    def _role(self, role: str) -> Path:
        if role not in ROLES:
            raise Refused(f"Not a model role: {role!r}")
        return self.dirs[role]

    # ── layout ──
    def tidy(self) -> list[str]:
        """Move model files that sit loose in models/ into their folder and point the links at the new place. A file
        a link names goes to that link's folder; any other goes by its architecture. Returns what moved."""
        if not self.dir.is_dir():
            return []
        want: dict[str, str] = {}
        for role, link in self.links.items():
            if link.is_symlink() and not Path(os.readlink(link)).parent.name == FOLDERS[role]:
                want[Path(os.readlink(link)).name] = role
        moved = []
        for p in sorted(self.dir.iterdir()):
            if p.is_symlink() or not p.is_file() or p.suffix != ".gguf" or not NAME.match(p.name):
                continue
            role = want.get(p.name) or ("embed" if EMBEDDERS.search(architecture(p)) else "chat")
            dest = self.dirs[role] / p.name
            if dest.exists():
                continue
            dest.parent.mkdir(exist_ok=True)
            os.replace(p, dest)
            moved.append(f"{p.name} → {FOLDERS[role]}/")
        for role, link in self.links.items():
            if link.is_symlink() and Path(os.readlink(link)).parent.name != FOLDERS[role]:
                name = Path(os.readlink(link)).name
                if (self.dirs[role] / name).is_file():
                    self._point(role, name)
        return moved

    def _point(self, role: str, name: str) -> None:
        self.set_link(role, Path(FOLDERS[role]) / name)

    def set_link(self, role: str, target: Path | None) -> None:
        link = self.links[role]
        if target is None:
            link.unlink(missing_ok=True)
            return
        tmp = link.with_name(f".{link.name}.new")
        tmp.unlink(missing_ok=True)
        tmp.symlink_to(target)
        os.replace(tmp, link)                       # one step: the link always names a file

    # ── reading ──
    def active(self) -> dict[str, str | None]:
        out = {}
        for role, link in self.links.items():
            try:
                real = link.resolve(strict=True)
                out[role] = real.name if real.parent == self.dirs[role].resolve() else None
            except OSError:
                out[role] = None
        return out

    def listing(self, perf: dict[tuple[str, str], dict] | None = None) -> dict:
        """Every model file by role, what each server loads, and each file's measured performance (`perf`, from
        gz/perf.py, keyed by role and file name)."""
        active, perf = self.active(), perf or {}
        roles, total = {}, 0
        for role in ROLES:
            d, files = self.dirs[role], []
            if d.is_dir():
                for p in sorted(d.iterdir(), key=lambda p: p.name.lower()):
                    if p.is_symlink() or not p.is_file() or p.suffix != ".gguf":
                        continue
                    st = p.stat()
                    arch = self._arch.get((p.name, st.st_mtime))
                    if arch is None:
                        arch = self._arch[(p.name, st.st_mtime)] = architecture(p)
                    files.append({"name": p.name, "size": st.st_size, "modified": st.st_mtime, "quant": quant(p.name),
                                  "arch": arch, "active": active.get(role) == p.name, "tested": TESTED[role] == p.name,
                                  "perf": perf.get((role, p.name))})
            used = sum(f["size"] for f in files)
            total += used
            roles[role] = {"folder": f"models/{FOLDERS[role]}", "files": files, "active": active.get(role),
                           "tested": TESTED[role], "used": used}
        disk = shutil.disk_usage(self.dir if self.dir.is_dir() else ROOT)
        return {"roles": roles, "disk": {"free": disk.free, "total": disk.total}, "used": total,
                "downloads": [d.as_dict() for d in self.downloads.values()]}

    def file(self, role: str, name: str) -> Path:
        d = self._role(role)
        if not NAME.match(name or ""):
            raise Refused(f"Not a model file name: {name!r}")
        p = d / name
        if p.is_symlink() or not p.is_file():
            raise Refused(f"{name} isn't in models/{FOLDERS[role]}/")
        return p

    # ── changing ──
    def check_selection(self, role: str, name: str) -> None:
        p = self.file(role, name)
        if role == "chat" and EMBEDDERS.search(architecture(p)):
            raise Refused(f"{name} is an embedding model: it can't answer as the chat model.")
        if self.links[role].exists() and not self.links[role].is_symlink():
            raise Refused(f"{self.links[role].name} must be a symlink before it can be switched.")

    def activate(self, role: str, name: str, *, configure: bool = True) -> str:
        """Point the role's link at `name`. Returns the file it pointed at before."""
        self.check_selection(role, name)
        before = self.active()[role]
        self._point(role, name)
        if role == "embed" and configure:
            self.cfg.use_embed_file(name)   # the embedder reads this: its name, prefixes and batch size
        return before or ""

    def delete(self, role: str, name: str) -> None:
        p = self.file(role, name)
        if self.active()[role] == name:
            raise Refused(f"{name} is the {role} model. Choose another first.")
        if self.downloads.get(self._key(role, name)) and self.downloads[self._key(role, name)].state in RUNNING:
            raise Refused(f"{name} is still downloading.")
        p.unlink()
        self.downloads.pop(self._key(role, name), None)

    # ── Hugging Face ──
    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=httpx.Timeout(30, read=120), follow_redirects=True, transport=self.transport,
                                 headers={"User-Agent": self.cfg.ingest.user_agent})

    async def hf_files(self, repo: str, role: str = "chat") -> list[dict]:
        """The repo's GGUF files with their sizes, biggest-first within each folder."""
        if not REPO.match(repo or ""):
            raise Refused("A Hugging Face repo looks like owner/name, e.g. unsloth/Qwen3.5-4B-GGUF")
        async with self._client() as c:
            r = await c.get(f"{HF}/api/models/{repo}/tree/main", params={"recursive": "true"})
        if r.status_code == 404:
            raise Refused(f"No public repo {repo} on Hugging Face")
        if r.status_code != 200:
            raise Refused(f"Hugging Face answered {r.status_code}")
        out = []
        for e in r.json():
            path = e.get("path", "")
            if e.get("type") == "file" and path.endswith(".gguf") and "mmproj" not in path.lower():
                name = Path(path).name
                out.append({"path": path, "name": name, "size": (e.get("lfs") or {}).get("size") or e.get("size") or 0,
                            "quant": quant(name), "have": (self._role(role) / name).exists()})
        return sorted(out, key=lambda f: f["path"].lower())

    def download(self, repo: str, path: str, role: str = "chat") -> Download:
        folder = self._role(role)
        if not REPO.match(repo or "") or not path or ".." in path.split("/") or path.startswith("/"):
            raise Refused("Give a repo (owner/name) and one of its .gguf files")
        name = Path(path).name
        if not NAME.match(name):
            raise Refused(f"Not a model file name: {name!r}")
        if (folder / name).exists():
            raise Refused(f"models/{FOLDERS[role]}/{name} is already there")
        key = self._key(role, name)
        if key in self.downloads and self.downloads[key].state in RUNNING:
            raise Refused(f"{name} is already downloading")
        d = Download(role, name, repo, path)
        d.task = asyncio.create_task(self._fetch(d))
        self.downloads[key] = d
        return d

    async def cancel(self, role: str, name: str) -> None:
        key = self._key(role, name)
        d = self.downloads.get(key)
        if not d:
            raise Refused(f"No download of {name}")
        if d.task and not d.task.done():
            d.task.cancel()
            await asyncio.gather(d.task, return_exceptions=True)
        if self.downloads.get(key) is d:
            self.downloads.pop(key)

    async def _fetch(self, d: Download) -> None:
        folder = self._role(d.role)
        part = folder / f".{d.name}.part"
        try:
            folder.mkdir(parents=True, exist_ok=True)
            async with self._client() as c, c.stream("GET", f"{HF}/{d.repo}/resolve/main/{d.path}") as r:
                if r.status_code != 200:
                    raise Refused(f"Hugging Face answered {r.status_code}")
                # for LFS files the hub names the file's SHA-256 in its ETag
                etag = (r.headers.get("x-linked-etag") or r.headers.get("etag") or "").strip('"').removeprefix("W/").strip('"')
                want = etag.lower() if re.fullmatch(r"[0-9a-fA-F]{64}", etag) else None
                d.total = int(r.headers.get("x-linked-size") or r.headers.get("content-length") or 0)
                free = shutil.disk_usage(folder).free
                if d.total and free - d.total < SPARE:
                    raise Refused(f"Not enough disk: {d.total / 1e9:.1f} GB needed, {free / 1e9:.1f} GB free")
                d.state, h = "downloading", hashlib.sha256()
                with part.open("wb") as f:
                    async for chunk in r.aiter_bytes(1 << 20):
                        f.write(chunk)
                        h.update(chunk)
                        d.done += len(chunk)
            d.state = "verifying"
            if d.total and d.done != d.total:
                raise Refused(f"Download stopped at {d.done} of {d.total} bytes")
            if want and h.hexdigest() != want:
                raise Refused("The file's checksum doesn't match Hugging Face's")
            with part.open("rb") as f:
                if f.read(4) != b"GGUF":
                    raise Refused("Not a GGUF file")
            os.replace(part, folder / d.name)
            d.state = "done"
        except asyncio.CancelledError:
            d.state = "cancelled"
            part.unlink(missing_ok=True)
            self.downloads.pop(self._key(d.role, d.name), None)
            raise
        except (Refused, httpx.HTTPError, OSError, ValueError) as e:
            d.state, d.error = "failed", str(e) or type(e).__name__
            part.unlink(missing_ok=True)

    async def close(self) -> None:
        tasks = [d.task for d in self.downloads.values() if d.task and not d.task.done()]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
