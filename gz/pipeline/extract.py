"""Fact extraction for Tier B stories with the chat model.

Selection: stories with at least the folder's `cutoff` independent sources, best ranked first, up to
`cap` stories per local day (on-demand "extract now" does not count). A story is (re-)extracted only
when its article set changed since the last extraction.

Per story, one article per independent outlet (at most 6), best text first; paywalled and video feeds
are coverage-only and never sent. Each article is cut to `trunc` tokens (and further if the prompt
would not fit the slot's context, which is logged as a warning), then extracted in one call.
Calls run at the chat server's slot count; timings go to llm_calls.
"""
from __future__ import annotations

import asyncio
import hashlib
import sqlite3
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime

from .. import repo
from ..llm import prompts, schema
from ..llm.client import LlamaClient, LLMError
from ..models import Article, Feed
from .digest import Derived, DigestResult

MAX_ARTICLES = 6
QUALITY_RANK = {"F": 0, "P": 1, "T": 2}


def coverage_only(f: Feed, paywall_hint: set[str]) -> bool:
    return f.video or f.cfg.paywall == "yes" or (f.cfg.paywall == "auto" and f.id in paywall_hint)


def pick_articles(d: Derived, feeds: dict[str, Feed], paywall_hint: set[str]) -> tuple[list[Article], list[str]]:
    """One article per independent outlet, best text first. Returns (picks, coverage-only feed ids)."""
    picks, skipped = [], []
    for fid in d.feeds:
        if d.copy_of.get(fid):
            continue
        f = feeds.get(fid)
        if f is None:
            continue
        if coverage_only(f, paywall_hint):
            skipped.append(fid)
            continue
        arts = [a for a in d.arts if a.feed == fid]
        picks.append(min(arts, key=lambda a: (QUALITY_RANK.get(a.quality, 3), -a.at.timestamp())))
    picks.sort(key=lambda a: (QUALITY_RANK.get(a.quality, 3), a.at))
    return picks[:MAX_ARTICLES], skipped


def signature(picks: Sequence[Article]) -> str:
    """What the model would be sent. Saved with the facts, so it must be the same in every process
    (never Python's salted hash())."""
    h = hashlib.sha1()
    for a in sorted(picks, key=lambda a: a.id):
        h.update(f"{a.id}:{len(a.title)}:{len(a.text)}:{a.title}{a.text}|".encode())
    return h.hexdigest()[:16]


def extracted_today(c: sqlite3.Connection, day_start: datetime) -> set[str]:
    return {r[0] for r in c.execute("SELECT story_id FROM story_facts WHERE on_demand=0 AND created_at >= ?",
                                    (day_start.strftime("%Y-%m-%dT%H:%M:%SZ"),))}


def select(result: DigestResult, cutoff_of: Callable[[str], int], cap: int, today: set[str]) -> list[Derived]:
    """Tier B for today: the top-ranked eligible stories, counting those already extracted today."""
    eligible = sorted((d for d in result.stories.values() if d.indep >= cutoff_of(d.folder)),
                      key=lambda d: (-d.indep, -len(d.feeds), d.first))  # same order as tally.rank_key
    chosen, used = [], len(today)
    for d in eligible:
        if d.id in today:
            chosen.append(d)
        elif used < cap:
            chosen.append(d)
            used += 1
    return chosen


@dataclass
class ArticleResult:
    article: Article
    items: list[dict] = field(default_factory=list)
    error: str | None = None
    truncated: bool = False
    ctx_cut: bool = False
    cut_off: bool = False        # output hit max_tokens; only the complete facts before the cut were kept
    tokens_in: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    prompt_ms: float = 0
    gen_ms: float = 0


@dataclass
class StoryResult:
    story: Derived
    picks: list[Article]
    skipped: list[str]
    articles: list[ArticleResult] = field(default_factory=list)

    @property
    def failed(self) -> bool:
        return bool(self.articles) and all(a.error for a in self.articles)

    @property
    def seconds(self) -> float:
        return sum(a.prompt_ms + a.gen_ms for a in self.articles) / 1000

    def rows(self) -> list[dict]:
        """Per-article model output as proposal rows (one quote each)."""
        out = []
        for ar in self.articles:
            fid = ar.article.feed
            for it in ar.items:
                q = {"o": fid, "t": it["quote"]}
                if it["kind"] == "claim":
                    out.append({"kind": "claim", "t": it["text"], "o": [fid], "q": q, "who": it["who"],
                                "claim_kind": "attributed", "article": ar.article.id})
                elif it["kind"] == "figure":
                    out.append({"kind": "figure", "t": it["value"], "label": it["label"], "o": [fid], "q": q,
                                "text": it["text"], "article": ar.article.id})
                else:
                    out.append({"kind": "unique", "t": it["text"], "o": [fid], "q": q, "article": ar.article.id})
        return out


@dataclass
class ExtractOptions:
    model: str
    trunc: int = 1000
    max_tokens: int = 640
    temperature: float = 0.1
    seed: int = 42
    no_think: bool = True
    slot_ctx: int = 4096
    parallel: int = 1
    api_model: str | None = None   # provider=api: model name; llama-only fields are left out


async def extract_story(chat: LlamaClient, d: Derived, picks: Sequence[Article], feed_names: dict[str, str],
                        opt: ExtractOptions, system_tokens: int, sem: asyncio.Semaphore) -> list[ArticleResult]:
    pv = prompts.active()

    async def one(a: Article) -> ArticleResult:
        ar = ArticleResult(article=a)
        async with sem:
            try:
                body = f"{a.title}\n\n{a.text}"
                cut, n, ar.truncated = await chat.truncate(body, opt.trunc)
                ar.tokens_in = n
                # the whole prompt must fit the slot: system + article + output, with a little headroom
                room = opt.slot_ctx - system_tokens - opt.max_tokens - 64
                if room < min(opt.trunc, n):
                    ar.ctx_cut = True
                    if room < 50:
                        raise LLMError(f"context {opt.slot_ctx} too small for the prompt and {opt.max_tokens} output tokens")
                    cut, _, _ = await chat.truncate(cut, room)
                title, _, text = cut.partition("\n\n")
                extra = None if opt.api_model is None else {}
                res = await chat.chat(pv.messages(feed_names.get(a.feed, a.feed), title, text), schema=schema.facts_schema(pv.FIELDS, pv.MAX_FACTS),
                                      max_tokens=opt.max_tokens, temperature=opt.temperature, seed=opt.seed,
                                      no_think=opt.no_think and opt.api_model is None, model=opt.api_model, extra=extra)
                ar.items = schema.clean_items(res.data, pv.MAX_FACTS, pv.MAX_QUOTE_CHARS, pv.MAX_TEXT_CHARS)
                ar.cut_off = res.salvaged
                t = res.timings
                ar.prompt_ms, ar.gen_ms = t.prompt_ms or t.wall_ms, t.gen_ms
                ar.prompt_tokens, ar.completion_tokens = t.prompt_tokens, t.completion_tokens
            except LLMError as e:
                ar.error = str(e)
        return ar

    return list(await asyncio.gather(*(one(a) for a in picks)))


def record_call(c: sqlite3.Connection, run_id: int | None, story_id: str, ar: ArticleResult, model: str) -> None:
    repo.llm_call(c, run_id=run_id, story_id=story_id, article_id=ar.article.id, kind="extract", model=model,
                  prompt_tokens=ar.prompt_tokens, completion_tokens=ar.completion_tokens, prompt_ms=round(ar.prompt_ms, 1),
                  gen_ms=round(ar.gen_ms, 1), ok=0 if ar.error else 1, error=ar.error)
