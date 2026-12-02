"""Full-text extraction for article pages, per feed method (`cfg.ft`):

  feed      use the feed's own content (content:encoded); no page fetch
  reader    fetch the page and extract the main text with trafilatura (readability-style)
  selector  fetch the page and take the text under a CSS selector (`cfg.sel`)

Requests are rate-limited per host and go through the SSRF guard. A page that stops at a subscribe
wall is reported as paywalled, so its items stay teasers without counting as low-quality text.
Paywalled and video feeds are coverage-only: they are never sent to fact extraction.
"""
from __future__ import annotations

import asyncio
import re
import time
import warnings
from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx

with warnings.catch_warnings():  # trafilatura's urllib3 import warns about optional SOCKS support
    warnings.simplefilter("ignore")
    import trafilatura
from lxml import etree
from lxml import html as lhtml

from . import clean, quality
from .ssrf import UnsafeURL

PAYWALL_MARKERS = re.compile(
    r'"isAccessibleForFree"\s*:\s*"?false|class="[^"]*(paywall|subscriber-only|meteredContent|regwall)'
    r"|subscribe to (continue|read)|already a subscriber|this article is for subscribers|to continue reading,",
    re.I)
MAX_PAGE = 5 * 1024 * 1024


@dataclass
class FullText:
    text: str = ""
    chars: int = 0
    quality: str = "T"
    paywall: bool = False
    method: str = ""
    note: str = ""
    status: int | None = None
    ms: float = 0


class HostRateLimit:
    """At most one request per `interval_s` to each host."""

    def __init__(self, interval_s: float):
        self.interval = interval_s
        self.next_at: dict[str, float] = {}
        self.locks: dict[str, asyncio.Lock] = {}

    async def wait(self, url: str) -> None:
        host = urlsplit(url).hostname or ""
        async with self.locks.setdefault(host, asyncio.Lock()):
            now = time.monotonic()
            delay = self.next_at.get(host, 0) - now
            if delay > 0:
                await asyncio.sleep(delay)
            self.next_at[host] = max(now, self.next_at.get(host, 0)) + self.interval


_CSS_PART = re.compile(r"^([a-zA-Z][\w-]*)?((?:[.#][\w-]+)*)$")


def css_to_xpath(sel: str) -> str:
    """A small CSS subset: tag, .class, #id, tag.class#id, descendant combinators, comma lists."""
    alts = []
    for alt in sel.split(","):
        steps = []
        for part in alt.split():
            m = _CSS_PART.match(part)
            if not m:
                raise ValueError(f"unsupported selector part: {part!r}")
            tag, rest = m.group(1) or "*", m.group(2)
            conds = []
            for kind, name in re.findall(r"([.#])([\w-]+)", rest):
                conds.append(f"@id='{name}'" if kind == "#" else
                             f"contains(concat(' ', normalize-space(@class), ' '), ' {name} ')")
            steps.append(tag + "".join(f"[{c}]" for c in conds))
        if not steps:
            raise ValueError("empty selector")
        alts.append("//" + "//".join(steps))
    return " | ".join(alts)


# A photo credit run into the paragraph after it ("—Jane Doe—Getty ImagesChina warned"). Only with no space after
# the agency, which no sentence is written with.
_CREDIT = re.compile(r"—[^—\n]{2,60}—(?:(?:[A-Z][\w&.]* via )?Getty Images(?: Plus)?|AP Photo)(?=[A-Z\"“])")
# A caption's credit run on after its last word ("in 2017.Jim Bennett/Getty Images", "on Nov. 27.Joseph Prezioso / AFP
# via GettyThe association…"). Only straight after a sentence's end with no space, and only ending in a picture agency
# followed by a capital or the line's end. Business Insider and NBC News do this; 320 cases in the inbox, all credits.
_AGENCY = r"(?:Getty(?: Images)?(?: Plus)?|AFP|Reuters|AP|Shutterstock|Bloomberg|NurPhoto|SOPA Images|Anadolu|EPA|Alamy)"
_CAPTION_CREDIT = re.compile(r"(?<=[a-z0-9][.!?)”\"])[A-Z][\w'’.\- ]{1,40}(?: ?/ ?[\w'’.&\- ]{1,40})?(?: ?/| via) ?"
                             + _AGENCY + r"(?=[A-Z\"“]|[ \t]*(?:\n|$))", re.M)


def extract_text(page: str, url: str, method: str, sel: str = "") -> str:
    return _CAPTION_CREDIT.sub("\n", _CREDIT.sub("\n", _page_text(page, url, method, sel)))


def _page_text(page: str, url: str, method: str, sel: str) -> str:
    if method == "selector":
        doc = lhtml.fromstring(page)
        nodes = doc.xpath(css_to_xpath(sel))
        return "\n".join(clean.html_to_text(lhtml.tostring(n, encoding="unicode")) for n in nodes)
    # deduplicate=False: trafilatura's dedup cache spans documents and would strip paragraphs it has seen
    # in *other* articles, gutting syndicated wire copy (the copies we need to compare).
    out = trafilatura.extract(_unwrap_inline_links(page), url=url, include_comments=False, include_tables=False,
                              favor_precision=True, deduplicate=False)
    return clean.html_to_text(out or "", 60000)


# CBS wraps each in-text link in <span class="link">. Precision mode drops any element so classed, words and all
# ("The Justice Department has , and ..."), which can turn a sentence around.
_INLINE_LINK = "//p//span[contains(concat(' ', normalize-space(@class), ' '), ' link ')]"


def _unwrap_inline_links(page: str) -> str:
    """Remove that wrapper inside paragraphs, keeping its words. Any other page is returned as it came."""
    if "link" not in page:
        return page
    try:
        doc = lhtml.fromstring(page.encode("utf-8", "replace"), parser=lhtml.HTMLParser(encoding="utf-8"))
    except (ValueError, etree.ParserError):
        return page
    spans = doc.xpath(_INLINE_LINK)
    for el in spans:
        el.drop_tag()
    return lhtml.tostring(doc, encoding="unicode") if spans else page


async def fetch_fulltext(client: httpx.AsyncClient, limiter: HostRateLimit, url: str, method: str, sel: str,
                         user_agent: str, timeout_s: float = 20) -> FullText:
    res = FullText(method=method)
    await limiter.wait(url)
    t0 = time.perf_counter()
    try:
        r = await client.get(url, headers={"User-Agent": user_agent, "Accept": "text/html,*/*;q=0.5"},
                             timeout=timeout_s, follow_redirects=True)
    except UnsafeURL as e:
        res.note = f"refused: {e}"
        return res
    except httpx.HTTPError as e:
        res.note = f"{type(e).__name__}"
        return res
    finally:
        res.ms = (time.perf_counter() - t0) * 1000
    res.status = r.status_code
    if r.status_code >= 400:
        res.note = f"HTTP {r.status_code}"
        res.paywall = r.status_code in (401, 402)
        return res
    page = r.text[:MAX_PAGE]
    try:
        text = await asyncio.to_thread(extract_text, page, str(r.url), method, sel)
    except ValueError as e:
        res.note = str(e)
        return res
    res.text, res.chars = text, len(text)
    res.quality = quality.classify(text, True)
    if res.quality != "F" and PAYWALL_MARKERS.search(page):
        res.paywall = True
        res.note = "subscribe wall"
    elif res.quality != "F":
        res.note = f"only {res.chars} characters extracted"
    return res
