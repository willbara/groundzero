"""ntfy notifications: one POST to <ntfy_base>/<topic> when a run finishes.

"Only changes": notify only if, since the last digest, a story appeared, a story grew (a new article
joined), or an article was edited. The base URL is configurable (notify.ntfy_base), e.g. a LAN ntfy.
"""
from __future__ import annotations

import base64
import sqlite3
from dataclasses import dataclass

import httpx

from . import repo
from .time import to_iso, utc_now

LAST_KEY = "ntfy_last_at"


@dataclass
class Changes:
    new: int
    grew: int
    edits: int

    @property
    def any(self) -> bool:
        return bool(self.new or self.grew or self.edits)

    def text(self) -> str:
        return f"{self.new} new · {self.grew} grew · {self.edits} {'edit' if self.edits == 1 else 'edits'}"


def changes_since(c: sqlite3.Connection, since: str, listed: set[str]) -> Changes:
    """`listed`: the stories the app shows, so that smaller groups don't send pings."""
    new = {r[0] for r in c.execute("SELECT id FROM stories WHERE created_at > ?", (since,))}
    grew = {r[0] for r in c.execute("SELECT DISTINCT sa.story_id FROM story_articles sa JOIN stories s "
                                    "ON s.id=sa.story_id WHERE sa.joined_at > ? AND s.created_at <= ?", (since, since))}
    edits = c.execute("SELECT COUNT(*) FROM article_revisions WHERE seen_at > ?", (since,)).fetchone()[0]
    return Changes(len(new & listed), len(grew & listed), edits)


async def send(base: str, topic: str, title: str, message: str, timeout_s: float = 10,
               transport: httpx.AsyncBaseTransport | None = None) -> int:
    url = f"{base.rstrip('/')}/{topic.strip('/')}"
    # HTTP headers are ASCII: non-ASCII titles use RFC 2047 encoding, which ntfy decodes.
    safe_title = title if title.isascii() else "=?UTF-8?B?" + base64.b64encode(title.encode()).decode() + "?="
    async with httpx.AsyncClient(timeout=timeout_s, transport=transport) as h:
        r = await h.post(url, content=message.encode(), headers={"Title": safe_title, "Tags": "newspaper"})
        r.raise_for_status()
        return r.status_code


async def after_run(c: sqlite3.Connection, base: str, settings: dict, run_id: int,
                    transport: httpx.AsyncBaseTransport | None = None) -> str:
    """Send the digest ping if warranted. Returns what happened, for the run log."""
    topic = (settings.get("ntfy") or "").strip()
    if not topic:
        return "ntfy: no topic set · skipped"
    since = repo.meta_get(c, LAST_KEY) or "1970-01-01T00:00:00Z"
    from .api.state import snapshot  # local import: api depends on this module's siblings
    ch = changes_since(c, since, {d.id for d in snapshot(c).result.ranked()})
    if settings.get("ntfyChanges", True) and not ch.any:
        return f"ntfy → {topic} · nothing changed since the last digest · skipped"
    await send(base, topic, f"Digest ready · run #{run_id}", ch.text(), transport=transport)
    repo.meta_set(c, LAST_KEY, to_iso(utc_now()))
    return f"ntfy → {topic} · “Digest ready” · {ch.text()}"
