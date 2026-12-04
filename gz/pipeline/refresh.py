""""Has this story moved?" (the reader's refresh button): download a story's articles again, then read it afresh if
anything changed.

A run downloads an article's page once, the first time; later changes to it (an updated story, a correction, added
paragraphs) and first attempts that failed are never picked up. This fetches each readable article's page again. A
page that gives full text replaces the stored text when it differs; one that fails never replaces full text already
stored. Changed articles lose their vectors, which the caller has made again before the story is read.

The story is then followed (repo.follow): from now on it is read from its newest development
(extract.pick_articles with `latest`), so a story whose news moved on is summarised from the new articles, not the
day most outlets wrote about it.
"""
from __future__ import annotations

import asyncio
from collections.abc import Callable
from contextlib import nullcontext
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

from .. import repo
from ..config import Config
from ..db import Database
from ..ingest import fetch as ingest_fetch
from ..ingest import fulltext
from ..ingest.ssrf import Guard
from ..models import Article, Feed
from ..settings import ingest_cfg
from ..time import utc_now
from .extract import coverage_only

MAX_PAGES = 30  # the newest of a story's articles to download again; a long story's oldest change nothing now


@dataclass
class Downloaded:
    tried: int = 0
    changed: list[int] = field(default_factory=list)   # articles whose stored text is now different
    failed: int = 0                                     # pages that gave no full text this time
    retried: int = 0                                    # of `tried`, how many had no full text before


def readable(arts: list[Article], feeds: dict[str, Feed], settings: dict, hint: set[str],
             *, all_articles: bool = False) -> list[Article]:
    """The story's articles whose pages a run would fetch, newest first."""
    if settings.get("fulltext") == "feed":
        return []
    ok = [a for a in arts if (f := feeds.get(a.feed)) and not coverage_only(f, hint) and f.cfg.ft != "feed"]
    return sorted(ok, key=lambda a: a.at, reverse=True)[:None if all_articles else MAX_PAGES]


async def download_again(db: Database, cfg: Config, settings: dict, guard: Guard, arts: list[Article],
                         feeds: dict[str, Feed], progress: Callable[[int, int], None] = lambda done, total: None,
                         *, all_articles: bool = False,
                         ) -> Downloaded:
    ic = ingest_cfg(cfg.ingest, settings)
    limiter = fulltext.HostRateLimit(ic.fulltext_rate_per_host_s)
    slots = asyncio.Semaphore(max(1, ic.total_concurrency)) if all_articles else nullcontext()
    out = Downloaded(tried=len(arts))
    done = 0
    progress(0, len(arts))

    async def one(client, a: Article):
        nonlocal done
        f = feeds[a.feed]
        async with slots:
            res = await fulltext.fetch_fulltext(client, limiter, a.url,
                                                "selector" if f.cfg.ft == "selector" else "reader",
                                                f.cfg.sel, ingest_fetch.user_agent(f, ic.user_agent), ic.timeout_s)
        done += 1
        progress(done, len(arts))
        return a, res

    async with guard.client() as client:
        results = await asyncio.gather(*(one(client, a) for a in arts))
    now = utc_now()
    with db.tx() as t:
        for a, res in results:
            current = repo.get_article(t, a.id)
            if current is None or current.url != a.url or current.text != a.text:
                continue  # another fetch or edit has already changed this snapshot
            had_full = current.quality == "F"
            out.retried += not had_full
            cols: dict[str, Any] = {"fulltext_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "fulltext_note": res.note}
            if res.quality == "F":
                if res.text != a.text:
                    cols.update(text=res.text, text_quality="F")
                    repo.forget_vectors(t, a.id)
                    out.changed.append(a.id)
            else:
                out.failed += 1
                if had_full:  # a page that failed this time never takes away the text it gave before
                    continue
            repo.update_article(t, a.id, **cols)
        furniture = set(repo.drop_page_furniture(t, since=now - timedelta(days=int(settings.get("furnitureDays", 14))),
                                                 also=out.changed))
    out.changed = [i for i in out.changed if i not in furniture]
    return out
