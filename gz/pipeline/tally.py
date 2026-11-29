"""Independent-source counting, ranking and tiering. No LLM.

Ported from demo/app.js (`tri`, `overlap`, `isCopy`, `sourcesOf`, `rankCmp`, `assignTiers`).
A syndicated copy counts once: a feed whose every article in the story is a near-verbatim copy of an
earlier article from another feed is recorded in `copy_of`. Wire services are the origin for any
feed that only ran wire copy, even if the wire's item arrived later.
"""
from __future__ import annotations

from collections import OrderedDict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from .text import overlap, tri


class Art(Protocol):
    id: int
    feed: str
    title: str
    text: str
    at: Any  # anything totally ordered: datetime or minutes


Grams = tuple[set[str], set[str]]  # word trigrams of the headline, and of headline plus text


def grams(a: Art) -> Grams:
    return tri(a.title), tri(f"{a.title} {a.text}")


def is_copy(a: Art, b: Art, of: Callable[[Art], Grams] = grams) -> bool:
    (ha, ta), (hb, tb) = of(a), of(b)
    h, t = overlap(ha, hb), overlap(ta, tb)
    return (h >= 0.9 and t >= 0.35) or t >= 0.6


def placement_order(arts: Iterable[Art]) -> list[Art]:
    """Order articles are placed into a story: by time, then id (the demo's stable sort over id order)."""
    return sorted(arts, key=lambda a: (a.at, a.id))


@dataclass
class Sources:
    copy_of: dict[str, str]
    indep: int
    order: list[str]


def sources_of(arts: Sequence[Art], feed_type: Mapping[str, str]) -> Sources:
    """Independent sources for one story, cached by the article text it was worked out from.

    Copy detection builds word trigrams for every article and compares every pair; on a page load the same
    stories are judged again and again. The cache key is the content itself, so a revised article misses."""
    order = placement_order(arts)
    if len({a.feed for a in order}) <= 1:
        return Sources(copy_of={}, indep=len({a.feed for a in order}), order=list(dict.fromkeys(a.feed for a in order)))
    key = (tuple((a.id, a.feed, hash(a.title), hash(a.text or ""), a.at) for a in order),
           tuple(sorted(feed_type.items())))
    hit = _SOURCES.get(key)
    if hit is not None:
        _SOURCES.move_to_end(key)
        return Sources(copy_of=dict(hit.copy_of), indep=hit.indep, order=list(hit.order))
    out = _sources_of(order, feed_type)
    _SOURCES[key] = out
    if len(_SOURCES) > 2048:
        _SOURCES.popitem(last=False)
    return Sources(copy_of=dict(out.copy_of), indep=out.indep, order=list(out.order))


_SOURCES: OrderedDict[tuple, Sources] = OrderedDict()


def _sources_of(arts: Sequence[Art], feed_type: Mapping[str, str]) -> Sources:
    arts = placement_order(arts)
    # an article is compared with many others: its trigrams are worked out once, and let go with the story
    seen: dict[int, Grams] = {}

    def of(a: Art) -> Grams:
        if (g := seen.get(a.id)) is None:
            g = seen[a.id] = grams(a)
        return g

    order: list[str] = list(dict.fromkeys(a.feed for a in arts))
    pos = {f: i for i, f in enumerate(order)}
    copy_of: dict[str, str] = {}
    for i, f in enumerate(order):
        earlier = [b for b in arts if pos[b.feed] < i and not copy_of.get(b.feed)]
        src = None
        every = True
        for a in (x for x in arts if x.feed == f):
            b = next((b for b in earlier if b.at <= a.at and is_copy(a, b, of)), None)
            if b is not None:
                src = b.feed
            else:
                every = False
                break
        if every and src:
            copy_of[f] = src
    for w in [f for f in order if feed_type.get(f) == "Wire"]:
        copy_of.pop(w, None)
        wa = [a for a in arts if a.feed == w]
        for f in order:
            if f == w or feed_type.get(f) == "Wire":
                continue
            if all(any(is_copy(a, b, of) for b in wa) for a in arts if a.feed == f):
                copy_of[f] = w
        for f in list(copy_of):
            if copy_of.get(copy_of[f]) == w:
                copy_of[f] = w
    return Sources(copy_of=copy_of, indep=len(order) - len(copy_of), order=order)


@dataclass
class Ranked:
    """What ranking and tiering need to know about a story."""
    id: str
    folder: str
    indep: int
    n_feeds: int
    first: Any
    has_facts: bool = False
    tier: str = "C"
    extra: dict = field(default_factory=dict)


def rank_key(s: Ranked):
    """demo rankCmp: more independent sources, then more feeds, then earlier first article."""
    return (-s.indep, -s.n_feeds, s.first)


def ranked(stories: Iterable[Ranked], folder: str | None = None) -> list[Ranked]:
    """demo multi(): stories with 2+ independent sources, best first."""
    return sorted((s for s in stories if s.indep >= 2 and (folder is None or s.folder == folder)), key=rank_key)


def assign_tiers(stories: Sequence[Ranked], cutoff_of: Callable[[str], int], cap: int, llm_on: bool = True) -> None:
    """A = 2+ independent sources (tally), C = single source, B = selected for fact extraction.

    B goes to the top `cap` stories (by rank) that have facts available and meet their folder's cutoff.
    `stories` must be in the demo's story order so ties break the same way.
    """
    for s in stories:
        s.tier = "A" if s.indep >= 2 else "C"
    if not llm_on:
        return
    used = 0
    for s in sorted((s for s in stories if s.has_facts and s.indep >= cutoff_of(s.folder)), key=rank_key):
        if used < cap:
            s.tier = "B"
            used += 1
