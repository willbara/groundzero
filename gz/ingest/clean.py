"""Sanitize feed-derived strings on ingest: HTML to plain text, no control characters, bounded length.
The UI still escapes everything on output; this keeps stored text clean and the gate's input honest."""
from __future__ import annotations

import html
import re
import unicodedata
from urllib.parse import urlsplit, urlunsplit

from lxml import html as lhtml

_WS = re.compile(r"[ \t\r\f\v ]+")
_TAGS = re.compile(r"<[^>]+>")


def strip_controls(s: str) -> str:
    return "".join(ch for ch in s if ch in "\n\t" or unicodedata.category(ch)[0] != "C")


def html_to_text(s: str | None, limit: int = 20000) -> str:
    """Feed HTML (summaries, content:encoded) → readable text with paragraph breaks."""
    if not s:
        return ""
    s = s.strip()
    if "<" in s and ">" in s:
        try:
            doc = lhtml.fromstring(f"<div>{s}</div>")
            for bad in doc.xpath("//script|//style|//noscript|//iframe"):
                bad.drop_tree()
            # inside a paragraph a newline in the HTML source is only wrapping, as a browser shows it
            for p in doc.iter("p"):
                for el in p.iter():
                    if el.text:
                        el.text = el.text.replace("\n", " ")
                    if el is not p and el.tail:
                        el.tail = el.tail.replace("\n", " ")
            for br in doc.xpath("//br"):
                br.tail = "\n" + (br.tail or "")
            for blk in doc.xpath("//p|//div|//li|//h1|//h2|//h3|//h4|//blockquote"):
                blk.tail = "\n" + (blk.tail or "")
            s = doc.text_content()
        except Exception:  # lxml raises on odd fragments; fall back to a regex strip
            s = _TAGS.sub(" ", s)
    s = html.unescape(s)
    s = strip_controls(s)
    lines = (_WS.sub(" ", ln).strip() for ln in s.split("\n"))
    return "\n".join(ln for ln in lines if ln)[:limit]


_BOILER = [re.compile(p, re.I) for p in (
    r"^the post .{1,300} appeared first on .{1,120}$",            # WordPress feed footer
    r"^(subscribe|read more|follow us|connect with|download|watch more|listen|sign up)\b[^\n]{0,80}https?://\S+$",
    r"^https?://\S+$",                                            # a bare link on its own line
    r"^#\w+(\s+#\w+)*$",                                         # a line of hashtags (YouTube)
)]


def strip_boilerplate(text: str) -> str:
    """Drop feed boilerplate lines (CMS footers, subscribe/follow links) that are not article text."""
    return "\n".join(ln for ln in text.split("\n") if not any(rx.match(ln.strip()) for rx in _BOILER)).strip()


def one_line(s: str | None, limit: int = 500) -> str:
    return _WS.sub(" ", html_to_text(s, limit * 2).replace("\n", " ")).strip()[:limit]


def safe_url(u: str | None) -> str | None:
    """http(s) URLs only, without fragments; anything else is dropped."""
    if not u:
        return None
    u = u.strip()
    try:
        p = urlsplit(u)
    except ValueError:
        return None
    if p.scheme.lower() not in ("http", "https") or not p.netloc:
        return None
    return urlunsplit((p.scheme.lower(), p.netloc, p.path, p.query, ""))


_TRACKING = re.compile(r"^(utm_[a-z]+|fbclid|gclid|mc_cid|mc_eid|cmpid|ocid)$", re.I)


def canonical_url(u: str) -> str:
    """Drop tracking parameters so the same story URL dedupes across fetches."""
    p = urlsplit(u)
    if not p.query:
        return u
    q = "&".join(kv for kv in p.query.split("&") if not _TRACKING.match(kv.split("=", 1)[0]))
    return urlunsplit((p.scheme, p.netloc, p.path, q, ""))
