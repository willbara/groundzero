"""An icon for each source that doesn't come with one: the site's own favicon, and failing that whatever public icon
its feed's details name. Fetched during runs and served by the app, so the page asks no publisher for anything.

A feed's address is not always its site's (a feed service, a feed subdomain, a renamed site), so the sites tried
are, in order: where most of the source's articles are, then its stored domain and the feed's own host. A shared
platform's icon says nothing about the source, so those are never used.

As with headline images, every request goes through the network guard and what comes back is decoded by Pillow
(listed formats only; no SVG) and saved again as a new small PNG.
"""
from __future__ import annotations

import asyncio
import collections
import io
import json
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import feedparser
import httpx
from lxml import html as lhtml
from PIL import Image

from . import clean, files
from .fulltext import HostRateLimit

FORMATS = ("PNG", "ICO", "JPEG", "GIF", "WEBP")
SIZE = 64                      # kept at most this large: the page shows them at 16 to 28 px
MIN_SIDE, MAX_SIDE = 16, 4096
SQUARE = (0.8, 1.25)           # width / height; a wide logo is not an icon
MAX_ICON_BYTES = 2_000_000
MAX_PAGE_BYTES = 1_500_000     # icons are named in a page's head, so reading may stop here
MAX_FEED_BYTES = 5_000_000
PER_SITE = 6                   # declared icons tried on one page before moving on
AT_ONCE = 6                    # sources looked up at once
RETRY_HOURS = 24               # before looking again for a source where nothing was found
REFRESH_DAYS = 30              # before looking again where something was: sites change icons, some only for a while
NAME = files.name_pattern("png")
SHARED = ("feedburner.com", "feedproxy.google.com", "news.google.com", "youtube.com", "youtu.be", "reddit.com")


@dataclass
class Source:
    """What a lookup needs to know about a feed."""
    feed_id: str
    domain: str
    feed_url: str
    article_urls: list[str]
    user_agent: str


@dataclass
class Result:
    name: str | None = None  # the stored file
    note: str = ""           # where it came from, or why there is none


def directory(db_path: Path) -> Path:
    return db_path.with_name(f"{db_path.stem}-icons")


def bundled(web_dir: Path, domain: str) -> str | None:
    """The icon that ships with the app for this domain, if there is one, as the path the page loads."""
    ok = domain and "/" not in domain and "\\" not in domain and (web_dir / "icons" / f"{domain}.png").is_file()
    return f"icons/{domain}.png" if ok else None


def shared(host: str) -> bool:
    return any(host == s or host.endswith("." + s) for s in SHARED)


def sites(src: Source) -> list[str]:
    """Hosts to ask, best first."""
    hosts = collections.Counter(h for u in src.article_urls if (h := urlsplit(u).hostname))
    # only a host most of the articles are on: a feed that links all over has no site among its links
    main = [h for h, n in hosts.most_common(1) if 2 * n > sum(hosts.values())]
    out: list[str] = []
    for h in [*main, src.domain, urlsplit(src.feed_url).hostname or ""]:
        bare = h.removeprefix("www.")
        if h and not shared(h) and bare not in (o.removeprefix("www.") for o in out):
            out.append(h)
    return out


def _size(link) -> int:
    """The largest size a <link> says it has; where it says nothing, what its kind usually is."""
    found = [int(n) for n in re.findall(r"(\d+)[xX]\d+", link.get("sizes") or "")]
    return max(found) if found else 180 if "apple" in (link.get("rel") or "").lower() else 32


def declared(page: str, base: str) -> tuple[list[str], str | None]:
    """The icons a page names (best first) and its app manifest, if any."""
    try:
        doc = lhtml.fromstring(page.encode("utf-8", "replace"))
    except (ValueError, lhtml.etree.ParserError):
        return [], None
    base = urljoin(base, next(iter(doc.xpath("//base/@href")), ""))
    icons, manifest = [], None
    for link in doc.xpath("//link[@href]"):
        rel = (link.get("rel") or "").lower().split()
        href = urljoin(base, link.get("href").strip())
        if "manifest" in rel:
            manifest = manifest or href
        elif {"icon", "apple-touch-icon", "apple-touch-icon-precomposed"} & set(rel):
            if "svg" not in (link.get("type") or "") and not urlsplit(href).path.lower().endswith(".svg"):
                icons.append((_size(link), href))
    # big enough to stay sharp comes first; among those, the larger
    icons.sort(key=lambda i: (i[0] >= 48, min(i[0], 512)), reverse=True)
    return list(dict.fromkeys(h for _, h in icons))[:PER_SITE], manifest


def manifest_icons(body: str, base: str) -> list[str]:
    try:
        listed = json.loads(body)["icons"]
        sized = [(max((int(n) for n in re.findall(r"(\d+)x", str(i.get("sizes", "")))), default=0),
                  urljoin(base, str(i["src"]))) for i in listed if not str(i.get("src", "")).lower().endswith(".svg")]
    except (ValueError, KeyError, TypeError, AttributeError):
        return []
    return [u for _, u in sorted(sized, reverse=True)][:PER_SITE]


def feed_details(body: bytes, base: str) -> tuple[str | None, list[str]]:
    """The website a feed names, and the pictures it offers as its own icon or logo."""
    d = feedparser.parse(body, response_headers={"content-location": base}).feed
    image = d.get("image") or {}
    named = [d.get("webfeeds_icon"), d.get("icon"), image.get("href") or image.get("url"), d.get("logo")]
    return clean.safe_url(d.get("link")), [u for n in dict.fromkeys(named) if n and (u := clean.safe_url(n))]


def shrink(body: bytes) -> bytes:
    """A new small PNG made from a downloaded icon. Raises ValueError for anything that won't do."""
    try:
        with Image.open(io.BytesIO(body), formats=FORMATS) as im:  # for an .ico this opens its largest picture
            w, h = im.size
            if max(w, h) > MAX_SIDE or min(w, h) < MIN_SIDE or not SQUARE[0] <= w / h <= SQUARE[1]:
                raise ValueError(f"not an icon's size or shape ({w}x{h})")
            pic = im.convert("RGBA")
            if pic.getchannel("A").getextrema()[1] == 0 or all(lo == hi for lo, hi in pic.getextrema()):
                raise ValueError("blank")
            pic.thumbnail((SIZE, SIZE), Image.Resampling.LANCZOS)
            out = io.BytesIO()
            pic.save(out, "PNG", optimize=True)
            return out.getvalue()
    except ValueError:
        raise
    except Exception as e:  # damaged or hostile files fail in many ways
        raise ValueError(f"not a readable icon ({type(e).__name__})") from e


class Finder:
    def __init__(self, client: httpx.AsyncClient, limiter: HostRateLimit, folder: Path, timeout_s: float = 20):
        self.client, self.limiter, self.folder, self.timeout = client, limiter, folder, timeout_s
        self.slots = asyncio.Semaphore(AT_ONCE)

    async def find(self, src: Source) -> Result:
        async with self.slots:
            try:
                async for url in self._candidates(src):
                    if got := await self._try(url, src.user_agent):
                        return Result(name=got, note=url[:300])
                return Result(note="no usable icon found")
            except Exception as e:  # one source's icon must never end a run
                return Result(note=f"{type(e).__name__}: {e}"[:200])

    async def _candidates(self, src: Source):
        """Addresses that may hold this source's icon, best first, each looked up only when it is needed."""
        asked = sites(src)
        for host in asked:
            async for url in self._on_site(f"https://{host}/", src.user_agent):
                yield url
        if not (got := await self._read(src.feed_url, src.user_agent, MAX_FEED_BYTES)):
            return
        home, pictures = feed_details(got[0], got[1])
        if home and (host := urlsplit(home).hostname) and not shared(host):
            if host.removeprefix("www.") not in (a.removeprefix("www.") for a in asked):
                async for url in self._on_site(f"https://{host}/", src.user_agent):
                    yield url
        for url in pictures:
            yield url

    async def _on_site(self, root: str, ua: str):
        manifest, base = None, root
        if got := await self._read(root, ua, MAX_PAGE_BYTES, accept="text/html,*/*;q=0.5", cut=True):
            base = got[1]
            if shared(urlsplit(base).hostname or ""):  # the site sends visitors to a platform
                return
            icons, manifest = declared(got[0].decode("utf-8", "replace"), base)
            for url in icons:
                yield url
        # where browsers look when a page names none (and still worth asking if the page refused us)
        for path in ("/favicon.ico", "/apple-touch-icon.png"):
            yield urljoin(base, path)
        if manifest and (got := await self._read(manifest, ua, MAX_ICON_BYTES)):
            for url in manifest_icons(got[0].decode("utf-8", "replace"), got[1]):
                yield url

    async def _try(self, url: str, ua: str) -> str | None:
        if url.startswith("data:") or not (got := await self._read(url, ua, MAX_ICON_BYTES, accept="image/*")):
            return None
        try:
            data = await asyncio.to_thread(shrink, got[0])
        except ValueError:
            return None
        return await asyncio.to_thread(files.store, self.folder, data, "png")

    async def _read(self, url: str, ua: str, limit: int, accept: str = "*/*", cut: bool = False) -> tuple[bytes, str] | None:
        """(body, final address), or None if it couldn't be had. `cut`: keep the first `limit` bytes of a longer one."""
        async def read():
            headers = {"User-Agent": ua, "Accept": accept}
            async with self.client.stream("GET", url, headers=headers, timeout=self.timeout, follow_redirects=True) as r:
                if r.status_code >= 400:
                    return None
                body = bytearray()
                async for chunk in r.aiter_bytes():
                    body += chunk
                    if len(body) > limit:
                        return (bytes(body[:limit]), str(r.url)) if cut else None
                return bytes(body), str(r.url)

        try:
            await self.limiter.wait(url)
            return await asyncio.wait_for(read(), 3 * self.timeout)
        except Exception:  # unreachable, refused by the guard, an address that can't be parsed
            return None
