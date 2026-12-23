"""Fact extraction for Tier B stories with the chat model.

Selection: stories with at least the folder's `cutoff` independent sources, best ranked first, up to
`cap` stories per local day (on-demand "extract now" does not count). A story is (re-)extracted only
when its article set changed since the last extraction.

Per story, one article per independent outlet (at most 6), all from the 24 hours in which the most outlets
published: a long story's earlier stages, or another event grouped with it, are not compared with its main one.
Best text comes first, then the articles closest to what that stretch is about, so side pieces wait their turn.
Roundups and briefings are not read. Paywalled and video feeds are coverage-only and never sent. Each article
is cut to `trunc` tokens (and further if the prompt would not fit the slot's context, which is logged as a
warning), then extracted in one call.
Calls run at the chat server's slot count; timings go to llm_calls. An article whose request is exactly one
already answered is not sent again: the saved answer is used, so unchanged text gives unchanged facts.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import re
import sqlite3
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import timedelta

import numpy as np

from .. import repo
from ..llm import prompts, schema
from ..llm.client import LlamaClient, LLMError
from ..llm.embed import normalize
from ..models import Article, Feed
from .cluster import ROUNDUP
from .digest import Derived, DigestResult
from .figures import is_date
from .verify import nums_in

MAX_ARTICLES = 6
SPAN = timedelta(hours=24)  # how far apart the articles read for one story may be
QUALITY_RANK = {"F": 0, "P": 1, "T": 2}
# Briefings that run through several stories but that the grouping rule lets in. Not read: their items would show
# other stories' news as facts about this one. Live pages ("as it happened") are not matched by wording: 3 of 13
# checked covered one story only (docs/research/TRIAL.md).
_BRIEFING = re.compile(r"\|\s*first thing\s*$|^daily on [a-z]+:", re.I)
_NO_AMOUNT = re.compile(r"(?:0|zero|no|none)(?: [a-z]+)?", re.I)
_SAYS_NONE = re.compile(r"\b(?:no|none|zero|nobody)\b", re.I)


def _not_a_count(item: dict) -> bool:
    """A "figure" whose quote gives no number for it: none, from words like "no reports of injuries" ("none
    reported" is not a count of 0), or 1, from "a stockpile". Such a row is checked and shown as the model's
    sentence instead."""
    value, quoted = item["value"].strip().lower(), nums_in(item["quote"])
    if value in ("1", "one"):
        absent = "1" not in quoted
    else:
        absent = bool(_NO_AMOUNT.fullmatch(value) and _SAYS_NONE.search(item["quote"])) and "0" not in quoted
    return absent and bool(item["text"].strip())


def _said_elsewhere(item: dict, items: list[dict]) -> bool:
    """A date figure's date is already in another of the article's sentences, or its own sentence is only the date."""
    date = item["value"].strip().rstrip(".").lower()
    return is_date(item["text"]) or any(o["kind"] != "figure" and date in o["text"].lower() for o in items)


def coverage_only(f: Feed, paywall_hint: set[str]) -> bool:
    return f.video or f.cfg.paywall == "yes" or (f.cfg.paywall == "auto" and f.id in paywall_hint)


def _one_development(arts: Sequence[Article], publishers: Mapping[str, str] | None = None) -> list[Article]:
    """The articles of the 24 hours in which the most outlets published; the latest such stretch on a tie."""
    publishers = publishers or {}
    best: list[Article] = []
    most = 0
    for end in sorted({a.at for a in arts}):
        inside = [a for a in arts if end - SPAN <= a.at <= end]
        n = len({publishers.get(a.feed, a.feed) for a in inside})
        if n >= most:
            best, most = inside, n
    return best


MIN_FOLLOW = 2  # independent outlets a later development needs before a followed story is read from it


def _latest_development(arts: Sequence[Article], publishers: Mapping[str, str]) -> list[Article] | None:
    """The articles of the 24 hours up to the newest one, if 2+ outlets published in them (so their facts can be
    matched); else None. A story the user asked to follow is read from here: what it is about now."""
    if not arts:
        return None
    end = max(a.at for a in arts)
    inside = [a for a in arts if end - SPAN <= a.at <= end]
    return inside if len({publishers[a.feed] for a in inside}) >= MIN_FOLLOW else None


def is_roundup(title: str) -> bool:
    """A page about no single story: a roundup headline grouping keeps apart (older ones are still inside stories),
    or a briefing."""
    return bool(ROUNDUP.search(title) or _BRIEFING.search(title))


def _closeness(arts: Sequence[Article], vecs: Mapping[int, np.ndarray]) -> dict[int, float]:
    """How close each article's embedding is to the average of them all: a report of the story's main event sits
    nearer than an analysis, a profile or a follow-up on one side of it. Articles with no vector are left out."""
    have = [a.id for a in arts if a.id in vecs]
    if not have:
        return {}
    centre = normalize(np.mean([vecs[i] for i in have], axis=0))
    return {i: float(centre @ vecs[i]) for i in have}


def pick_articles(d: Derived, feeds: dict[str, Feed], paywall_hint: set[str],
                  vecs: Mapping[int, np.ndarray] | None = None, latest: bool = False) -> tuple[list[Article], list[str]]:
    """One article per independent outlet from one stretch of the story, roundups left out: best text first, then
    closest to what the stretch's articles are about (`vecs`, their saved embeddings), then newest. An article with
    no vector comes after those with one. The stretch is the day most outlets published in, or with `latest` (a
    story the user follows) its newest day when 2+ outlets are in it. Returns (picks, coverage-only feed ids)."""
    readable, skipped = [], []
    publishers = {fid: feeds[fid].publisher for fid in d.feeds if fid in feeds}
    for fid in d.feeds:
        if d.copy_of.get(fid):
            continue
        f = feeds.get(fid)
        if f is None:
            continue
        if coverage_only(f, paywall_hint):
            skipped.append(fid)
            continue
        readable += [a for a in d.arts if a.feed == fid and not is_roundup(a.title)]
    best: dict[str, Article] = {}
    stretch = (_latest_development(readable, publishers) if latest else None) or _one_development(readable, publishers)
    near = _closeness(stretch, vecs or {})

    def order(a: Article) -> tuple[int, float, float]:
        return QUALITY_RANK.get(a.quality, 3), -near.get(a.id, -2.0), -a.at.timestamp()

    for a in sorted(stretch, key=order):
        best.setdefault(publishers[a.feed], a)
    return list(best.values())[:MAX_ARTICLES], skipped


def signature(picks: Sequence[Article]) -> str:
    """What the model would be sent. Saved with the facts, so it must be the same in every process
    (never Python's salted hash())."""
    h = hashlib.sha1()
    for a in sorted(picks, key=lambda a: a.id):
        h.update(f"{a.id}:{len(a.title)}:{len(a.text)}:{a.title}{a.text}|".encode())
    return h.hexdigest()[:16]


def select(result: DigestResult, cutoff_of: Callable[[str], int]) -> list[Derived]:
    """The stories that meet their folder's cutoff, best first. A run extracts the first `cap` of them whose article
    set is new or changed (runner._extract_plan); unchanged ones keep their facts and don't count."""
    return sorted((d for d in result.stories.values() if d.indep >= cutoff_of(d.folder)),
                  key=lambda d: (-d.indep, -len(d.feeds), d.first))  # same order as tally.rank_key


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
    key: str = ""                # hash of the request sent
    data: dict | None = None     # the model's JSON before cleaning
    reused: bool = False         # `data` is a saved answer to the same request: no call was made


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
            items = ar.items
            # With no body, what follows the headline's own statement is the model padding it out or making it up.
            if ar.article.text.strip() in ("", ar.article.title.strip()):
                items = items[:1]
            for it in items:
                dated = it["kind"] == "figure" and is_date(it["value"], it["label"])
                if dated and _said_elsewhere(it, items):
                    continue
                q = {"o": fid, "t": it["quote"]}
                if it["kind"] == "claim":
                    out.append({"kind": "claim", "t": it["text"], "o": [fid], "q": q, "who": it["who"],
                                "claim_kind": "attributed", "article": ar.article.id})
                elif it["kind"] == "figure" and not dated and not _not_a_count(it):
                    out.append({"kind": "figure", "t": it["value"], "label": it["label"], "o": [fid], "q": q,
                                "text": it["text"], "article": ar.article.id})
                else:
                    out.append({"kind": "unique", "t": it["text"], "o": [fid], "q": q, "article": ar.article.id})
        return out


@dataclass
class ExtractOptions:
    model: str
    trunc: int = 1500  # tokens of each article read (1000 before 2026-12-02)
    max_tokens: int = 640
    temperature: float = 0.1
    seed: int = 42
    no_think: bool = True
    slot_ctx: int = 4096
    parallel: int = 1
    embed_model: str = ""        # whose saved article vectors choose what is read; "" reads newest first
    served: dict = field(default_factory=dict)  # the file, CPU or GPU and reasoning, as recorded with each call (gz/perf.py)
    memory: Callable[[], dict | None] | None = None  # the chat server's memory, read when the work is done


def request_key(opt: ExtractOptions, messages: list[dict], facts_schema: dict) -> str:
    sent = [opt.model, messages, facts_schema, opt.max_tokens, opt.temperature, opt.seed, opt.no_think]
    return hashlib.sha256(json.dumps(sent, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


async def extract_story(chat: LlamaClient, d: Derived, picks: Sequence[Article], feed_names: dict[str, str],
                        opt: ExtractOptions, system_tokens: int, sem: asyncio.Semaphore,
                        saved: Callable[[str], dict | None] = lambda key: None,
                        on_done: Callable[[], None] = lambda: None) -> list[ArticleResult]:
    """One result per picked article. `saved` returns the earlier answer to a request key, or None; `on_done` is
    called as each article finishes."""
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
                messages = pv.messages(feed_names.get(a.feed, a.feed), title, text)
                facts_schema = schema.facts_schema(pv.FIELDS, pv.MAX_FACTS)
                ar.key = request_key(opt, messages, facts_schema)
                if before := saved(ar.key):
                    ar.data, ar.cut_off, ar.reused = before["data"], before["cut_off"], True
                else:
                    res = await chat.chat(messages, schema=facts_schema, max_tokens=opt.max_tokens,
                                          temperature=opt.temperature, seed=opt.seed, no_think=opt.no_think)
                    ar.data, ar.cut_off = res.data, res.salvaged
                    t = res.timings
                    ar.prompt_ms, ar.gen_ms = t.prompt_ms or t.wall_ms, t.gen_ms
                    ar.prompt_tokens, ar.completion_tokens = t.prompt_tokens, t.completion_tokens
                ar.items = schema.clean_items(ar.data, pv.MAX_FACTS, pv.MAX_QUOTE_CHARS, pv.MAX_TEXT_CHARS)
            except LLMError as e:
                ar.error = str(e)
        on_done()
        return ar

    return list(await asyncio.gather(*(one(a) for a in picks)))


def record_call(c: sqlite3.Connection, run_id: int | None, story_id: str, ar: ArticleResult, model: str,
                served: dict | None = None) -> None:
    served = served or {}
    repo.llm_call(c, run_id=run_id, story_id=story_id, article_id=ar.article.id, kind="extract", model=model,
                  file=served.get("file"), profile=served.get("profile"),
                  reasoning=None if "reasoning" not in served else int(served["reasoning"]), items=1, ctx=served.get("ctx"),
                  prompt_tokens=ar.prompt_tokens, completion_tokens=ar.completion_tokens, prompt_ms=round(ar.prompt_ms, 1),
                  gen_ms=round(ar.gen_ms, 1), ok=0 if ar.error else 1, error=ar.error)
