"""One headline image per article, fetched by the app so a reader's browser never contacts the publisher, and
reading never shows the publisher anything: pictures are fetched during runs, not when a page asks.

Only the picture the feed gives for the article. Article pages are not searched for one (their pictures missed the
bar set for that; ), so an article without a usable one shows a placeholder.

Every request goes through the network guard. What comes back is decoded by Pillow (listed formats only), shrunk
and saved again as a new JPEG, so nothing a publisher sent is ever served as it came.
"""
from __future__ import annotations

import asyncio
import hashlib
import io
import os
import re
import secrets
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import httpx
from PIL import Image, ImageOps

from .fulltext import HostRateLimit
from .ssrf import UnsafeURL

FORMATS = ("JPEG", "PNG", "WEBP", "GIF", "AVIF")
MAX_BYTES = 10_000_000
MAX_PIXELS = 40_000_000
MIN_WIDTH, MIN_HEIGHT = 120, 68  # smaller than this: tracking pixels and icons
SHAPE = (0.4, 4.0)               # width / height; outside: strips and banners
BOX = (960, 720)                 # the largest size kept, enough for the widest place a picture is shown
TRIES = 3                        # for failures that may pass: timeouts, a busy or broken server
AT_ONCE = 6                      # downloads in flight
DECODING = 2                     # pictures decoded at once (each can take well over 100 MB while open)
# Decoding stays on these threads: the C allocator keeps freed memory per thread, and spread over the default
# pool's many threads a first pass over the window left the app holding over 1 GB.
_DECODERS = ThreadPoolExecutor(max_workers=DECODING, thread_name_prefix="gz-image")
NAME = re.compile(r"[0-9a-f]{32}\.jpg")
OURS = re.compile(r"[0-9a-f]{32}\.jpg(\.[0-9a-f]{8}\.part)?")  # a stored picture, or one being written


class Unusable(ValueError):
    """This picture will never do: don't ask for it again."""


@dataclass
class Result:
    name: str | None = None  # the stored file
    note: str = ""
    final: bool = False      # no point trying again


def directory(db_path: Path) -> Path:
    """Beside the database, and named for it: data/inbox.db keeps its pictures in data/inbox-images/."""
    return db_path.with_name(f"{db_path.stem}-images")


def shrink(body: bytes) -> bytes:
    """A new JPEG made from a downloaded picture."""
    try:
        with Image.open(io.BytesIO(body), formats=FORMATS) as im:
            w, h = im.size  # from the header: nothing is decoded yet
            if w * h > MAX_PIXELS:
                raise Unusable(f"too many pixels ({w}x{h})")
            if w < MIN_WIDTH or h < MIN_HEIGHT:
                raise Unusable(f"too small ({w}x{h})")
            if not SHAPE[0] <= w / h <= SHAPE[1]:
                raise Unusable(f"odd shape ({w}x{h})")
            im.draft("RGB", BOX)  # lets a large JPEG be decoded at a fraction of its size
            pic = ImageOps.exif_transpose(im)
            if pic.mode in ("RGBA", "LA") or "transparency" in pic.info:
                pic = pic.convert("RGBA")
                pic = Image.alpha_composite(Image.new("RGBA", pic.size, (40, 40, 40, 255)), pic)
            pic = pic.convert("RGB")
            pic.thumbnail(BOX)
            out = io.BytesIO()
            pic.save(out, "JPEG", quality=82, optimize=True, progressive=True)  # carries no metadata over
            return out.getvalue()
    except Unusable:
        raise
    except Exception as e:  # damaged or hostile files fail in many ways
        raise Unusable(f"not a readable picture ({type(e).__name__})") from e


def store(folder: Path, data: bytes) -> str:
    """Save under a name made from the content: two articles with one picture share one file."""
    folder.mkdir(parents=True, exist_ok=True)
    name = hashlib.sha256(data).hexdigest()[:32] + ".jpg"
    if not (folder / name).exists():
        part = folder / f"{name}.{secrets.token_hex(4)}.part"  # its own: the same picture may be arriving twice
        part.write_bytes(data)
        os.replace(part, folder / name)
    return name


def stored(folder: Path) -> set[str]:
    """The pictures that are on disk."""
    return {p.name for p in folder.iterdir() if NAME.fullmatch(p.name)} if folder.is_dir() else set()


def sweep(folder: Path, keep: set[str]) -> int:
    """Delete stored pictures that no article uses any more, and half-written files. Nothing else is touched."""
    if not folder.is_dir():
        return 0
    gone = 0
    for p in folder.iterdir():
        if p.name not in keep and OURS.fullmatch(p.name) and p.is_file():
            p.unlink(missing_ok=True)
            gone += 1
    return gone


def _keep(folder: Path, body: bytes) -> str:
    return store(folder, shrink(body))


async def _download(client: httpx.AsyncClient, url: str, user_agent: str, timeout_s: float) -> bytes:
    headers = {"User-Agent": user_agent, "Accept": "image/*", "Accept-Encoding": "identity"}
    async with client.stream("GET", url, headers=headers, timeout=timeout_s, follow_redirects=True) as r:
        if r.status_code >= 400:
            # "not found" or "not for you" stays so; "busy", "timed out" and server errors may pass
            kind = Unusable if r.status_code < 500 and r.status_code not in (408, 425, 429) else httpx.HTTPError
            raise kind(f"HTTP {r.status_code}")
        body = bytearray()
        async for chunk in r.aiter_bytes():
            body += chunk
            if len(body) > MAX_BYTES:
                raise Unusable("over 10 MB")
        return bytes(body)


class Fetcher:
    """Fetches and stores pictures, a few at a time."""

    def __init__(self, client: httpx.AsyncClient, limiter: HostRateLimit, folder: Path, timeout_s: float = 20):
        self.client, self.limiter, self.folder, self.timeout = client, limiter, folder, timeout_s
        self.downloads = asyncio.Semaphore(AT_ONCE)

    async def get(self, url: str, user_agent: str) -> Result:
        try:
            await self.limiter.wait(url)
            async with self.downloads:
                # the outer limit catches a server that sends a little at a time for ever
                body = await asyncio.wait_for(_download(self.client, url, user_agent, self.timeout), 3 * self.timeout)
            name = await asyncio.get_running_loop().run_in_executor(_DECODERS, _keep, self.folder, body)
            return Result(name=name, final=True)
        except UnsafeURL as e:
            return Result(note=f"refused: {e}", final=True)
        except (Unusable, httpx.InvalidURL, ValueError) as e:  # ValueError: an address that can't be parsed
            return Result(note=str(e)[:200], final=True)
        except Exception as e:  # timeouts, dropped connections, a full disk: one picture must never end a run
            return Result(note=str(e)[:200] or type(e).__name__)
