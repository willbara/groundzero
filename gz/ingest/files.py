"""A folder of fetched pictures, each named from its content, so two users of one picture share one file."""
from __future__ import annotations

import hashlib
import os
import re
import secrets
from collections.abc import Iterable
from pathlib import Path


def name_pattern(ext: str) -> re.Pattern[str]:
    return re.compile(rf"[0-9a-f]{{32}}\.{ext}")


def store(folder: Path, data: bytes, ext: str) -> str:
    folder.mkdir(parents=True, exist_ok=True)
    name = f"{hashlib.sha256(data).hexdigest()[:32]}.{ext}"
    if not (folder / name).exists():
        part = folder / f"{name}.{secrets.token_hex(4)}.part"  # its own: the same picture may be arriving twice
        part.write_bytes(data)
        os.replace(part, folder / name)
    return name


def stored(folder: Path, ext: str) -> set[str]:
    """The finished files that are on disk."""
    ours = name_pattern(ext)
    return {p.name for p in folder.iterdir() if ours.fullmatch(p.name)} if folder.is_dir() else set()


def sweep(folder: Path, keep: Iterable[str], ext: str) -> int:
    """Delete stored files that nothing uses any more, and half-written ones. Nothing else is touched."""
    if not folder.is_dir():
        return 0
    keep, gone = set(keep), 0
    ours = re.compile(rf"[0-9a-f]{{32}}\.{ext}(\.[0-9a-f]{{8}}\.part)?")
    for p in folder.iterdir():
        if p.name not in keep and ours.fullmatch(p.name) and p.is_file():
            p.unlink(missing_ok=True)
            gone += 1
    return gone
