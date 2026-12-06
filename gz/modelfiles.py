"""Settings → Model's model files: the GGUF files in `models/`, which one each server loads, and downloads from Hugging
Face.

Each server loads the file its symlink names (`models/chat.gguf`, `models/embed.gguf`, from config/models.toml).
Choosing another chat model repoints that link; the chat server loads it on its next start or restart. The embedding
model is shown but not switched here: every stored article would need embedding again and the similarity threshold
tuning again. Only the files the final test covered count as tested (TESTED).

Who may do this is the app's usual rule (gz/auth.py): requests addressed to this machine, or with the access token.
Names are checked so nothing outside `models/` is read, written or removed.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import shutil
import struct
import time
from dataclasses import dataclass, field
from pathlib import Path

import httpx

from .config import ROOT, Config, bench_file

ROLES = ("chat", "embed")
# what the final test and the clustering thresholds were measured with (docs/research/GROUP_CHECK.md)
TESTED = {"chat": "Qwen3.5-4B-Q4_K_M.gguf", "embed": "multilingual-e5-small-spm-Q8_0.gguf"}
HF = "https://huggingface.co"
NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*\.gguf$")
REPO = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*$")
QUANT = re.compile(r"(?i)(?:^|[-_.])((?:UD-)?(?:I?Q\d(?:_[A-Z0-9]+)*|BF16|F16|F32))(?=\.gguf$|[-_.])")
SPARE = 2 * 1024**3  # a download must leave this much free
# architectures that embed rather than chat: offered for neither role's switch, and shown as such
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
        # the folder the chat model's link is in (models/ normally; a test's own folder in tests)
        self.links = {"chat": root / cfg.chat.model, "embed": root / cfg.embed.model}
        self.dir = self.links["chat"].parent
        self.downloads: dict[str, Download] = {}
        self._arch: dict[tuple[str, float], str] = {}

    # ── reading ──
    def active(self) -> dict[str, str | None]:
        out = {}
        for role, link in self.links.items():
            try:
                out[role] = link.resolve(strict=True).name if link.resolve(strict=True).parent == self.dir.resolve() else None
            except OSError:
                out[role] = None
        return out

    def bench(self) -> tuple[dict | None, dict[str, dict]]:
        """When the benchmark ran, and its CPU numbers per file; nothing unless it measured the prompt in use."""
        try:
            d = json.loads(bench_file().read_text())
        except (OSError, ValueError):
            return None, {}
        if d.get("prompt_version") != self.cfg.chat.prompt:
            return None, {}
        keep = ("sec_per_article", "verified_pct", "facts_per_article", "peak_rss_gb")
        rows = {}
        for r in d.get("rows", []):
            if r.get("file") and r.get("profile", "cpu") == "cpu":
                rows.setdefault(r["file"], {k: r.get(k) for k in keep})   # a file benched twice: its first row
        return {"when": d.get("when")}, rows

    def listing(self) -> dict:
        active, (benched, bench) = self.active(), self.bench()
        files = []
        if self.dir.is_dir():
            for p in sorted(self.dir.iterdir(), key=lambda p: p.name.lower()):
                if p.is_symlink() or not p.is_file() or p.suffix != ".gguf":
                    continue
                st = p.stat()
                arch = self._arch.get((p.name, st.st_mtime))
                if arch is None:
                    arch = self._arch[(p.name, st.st_mtime)] = architecture(p)
                files.append({"name": p.name, "size": st.st_size, "modified": st.st_mtime, "quant": quant(p.name),
                              "arch": arch, "embedder": bool(EMBEDDERS.search(arch)),
                              "roles": [r for r in ROLES if active.get(r) == p.name],
                              "tested": [r for r in ROLES if TESTED[r] == p.name], "bench": bench.get(p.name)})
        disk = shutil.disk_usage(self.dir if self.dir.is_dir() else ROOT)
        return {"files": files, "active": active, "tested": TESTED, "benchmark": benched,
                "disk": {"free": disk.free, "total": disk.total},
                "used": sum(f["size"] for f in files), "downloads": [d.as_dict() for d in self.downloads.values()]}

    def file(self, name: str) -> Path:
        if not NAME.match(name or ""):
            raise Refused(f"Not a model file name: {name!r}")
        p = self.dir / name
        if p.is_symlink() or not p.is_file():
            raise Refused(f"{name} isn't in models/")
        return p

    # ── changing ──
    def activate(self, role: str, name: str) -> str:
        """Point the role's link at `name`. Returns the file it pointed at before."""
        if role != "chat":
            raise Refused("The embedding model isn't switched here: every stored article would need embedding again, "
                          "and the similarity threshold tuning again.")
        if EMBEDDERS.search(architecture(self.file(name))):
            raise Refused(f"{name} is an embedding model: it can't answer as the chat model.")
        link, before = self.links[role], self.active()[role]
        tmp = link.with_name(f".{link.name}.new")
        tmp.unlink(missing_ok=True)
        tmp.symlink_to(name)          # relative, like the links scripts/ made
        os.replace(tmp, link)         # one step: the link always names a file
        return before or ""

    def delete(self, name: str) -> None:
        p = self.file(name)
        using = [r for r, n in self.active().items() if n == name]
        if using:
            raise Refused(f"{name} is the {' and '.join(using)} model. Choose another first.")
        if name in self.downloads and self.downloads[name].state in ("starting", "downloading", "verifying"):
            raise Refused(f"{name} is still downloading.")
        p.unlink()
        self.downloads.pop(name, None)

    # ── Hugging Face ──
    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=httpx.Timeout(30, read=120), follow_redirects=True, transport=self.transport,
                                 headers={"User-Agent": self.cfg.ingest.user_agent})

    async def hf_files(self, repo: str) -> list[dict]:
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
                            "quant": quant(name), "have": (self.dir / name).exists()})
        return sorted(out, key=lambda f: f["path"].lower())

    def download(self, repo: str, path: str) -> Download:
        if not REPO.match(repo or "") or not path or ".." in path.split("/") or path.startswith("/"):
            raise Refused("Give a repo (owner/name) and one of its .gguf files")
        name = Path(path).name
        if not NAME.match(name):
            raise Refused(f"Not a model file name: {name!r}")
        if (self.dir / name).exists():
            raise Refused(f"models/{name} is already there")
        if name in self.downloads and self.downloads[name].state in ("starting", "downloading", "verifying"):
            raise Refused(f"{name} is already downloading")
        d = Download(name, repo, path)
        self.downloads[name] = d
        d.task = asyncio.create_task(self._fetch(d))
        return d

    def cancel(self, name: str) -> None:
        d = self.downloads.get(name)
        if not d:
            raise Refused(f"No download of {name}")
        if d.task and not d.task.done():
            d.task.cancel()
        else:
            self.downloads.pop(name, None)   # a finished or failed one: forget it

    async def _fetch(self, d: Download) -> None:
        part = self.dir / f".{d.name}.part"
        try:
            self.dir.mkdir(exist_ok=True)
            async with self._client() as c, c.stream("GET", f"{HF}/{d.repo}/resolve/main/{d.path}") as r:
                if r.status_code != 200:
                    raise Refused(f"Hugging Face answered {r.status_code}")
                # for LFS files the hub names the file's SHA-256 in its ETag
                etag = (r.headers.get("x-linked-etag") or r.headers.get("etag") or "").strip('"').removeprefix("W/").strip('"')
                want = etag.lower() if re.fullmatch(r"[0-9a-fA-F]{64}", etag) else None
                d.total = int(r.headers.get("x-linked-size") or r.headers.get("content-length") or 0)
                free = shutil.disk_usage(self.dir).free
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
            os.replace(part, self.dir / d.name)
            d.state = "done"
        except asyncio.CancelledError:
            d.state = "cancelled"
            part.unlink(missing_ok=True)
            self.downloads.pop(d.name, None)
            raise
        except (Refused, httpx.HTTPError, OSError) as e:
            d.state, d.error = "failed", str(e) or type(e).__name__
            part.unlink(missing_ok=True)

    async def close(self) -> None:
        for d in self.downloads.values():
            if d.task and not d.task.done():
                d.task.cancel()
