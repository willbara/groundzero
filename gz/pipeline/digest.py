"""Derive everything the UI shows about stories from stored articles and facts.

This is the server's single implementation of the digest rules:
lead headline, independent sources (copy detection), tiers, the support check and totals.
"""
from __future__ import annotations

import copy
import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from ..models import Article, Feed, Story
from . import summary
from .cache import BoundedCache, content_key
from .display import tidy
from .tally import Ranked, assign_tiers, placement_order, sources_of
from .text import lead_order
from .verify import annotate_ok, check_lines, fact_stats, support_check


@dataclass
class Settings:
    cutoff: int = 3  # a rule; the app passes the user's setting (default 5)
    cap: int = 10
    provider: str = "local"  # local | api_server | off
    gate: str = "normalized"
    folder_rules: Mapping[str, Mapping[str, Any]] = field(default_factory=dict)
    min_sources: int = 2  # a rule; the app passes the user's setting (default 5)

    @property
    def llm_on(self) -> bool:
        return self.provider != "off"

    def cutoff_of(self, folder: str) -> int:
        try:
            v = int(self.folder_rules.get(folder, {}).get("cutoff") or 0)
        except (TypeError, ValueError):
            v = 0
        return v or self.cutoff

    @classmethod
    def from_dict(cls, s: Mapping[str, Any]) -> Settings:
        return cls(cutoff=int(s.get("cutoff", 3)), cap=int(s.get("cap", 10)), provider=s.get("provider", "local"),
                   gate=s.get("gate", "normalized"), folder_rules=s.get("folderRules", {}) or {},
                   min_sources=int(s.get("minSources", 2)))


@dataclass
class Derived:
    id: str
    folder: str
    arts: list[Article]
    indep: int
    copy_of: dict[str, str]
    feeds: list[str]
    first: datetime
    last: datetime
    lead: Article
    tier: str = "C"
    facts: dict | None = None
    extracted: bool = False
    order: tuple[int, ...] = ()  # lead_order of the articles, computed once by derive()

    @property
    def title(self) -> str:
        return self.lead.title

    @property
    def pictured(self) -> list[Article]:
        """The articles with a stored picture, in the order that picks the title: the story shows the first, which
        is the title's own article where that has one, else the next in line for the title that does."""
        order = self.order or lead_order([a.title for a in self.arts])
        return [self.arts[i] for i in order if self.arts[i].image]

    @property
    def show_facts(self) -> bool:
        return bool(self.facts) and (self.tier == "B" or self.extracted)


@dataclass
class DigestResult:
    stories: dict[str, Derived]          # live stories only, in story order
    order: list[str]
    totals: dict[str, int]
    min_sources: int = 2

    def ranked(self, folder: str | None = None) -> list[Derived]:
        """The groups listed as stories: enough independent sources, best first."""
        return sorted((s for s in self.stories.values()
                       if s.indep >= self.min_sources and (folder is None or s.folder == folder)),
                      key=lambda s: (-s.indep, -len(s.feeds), s.first))


_FACTS_CACHE = BoundedCache(max_entries=512)


def _checked_facts(facts: dict, arts: Sequence[Article], gate: str, checked: bool) -> dict:
    """Run the gate, source-line check and `ok` marks once per (facts, article text, gate).

    The result is keyed by the content it was computed from, so a revised article or new facts miss the cache.
    A page load re-checks the same stories; this makes the second and later loads skip the work."""
    key = (json.dumps(facts, ensure_ascii=False), gate, checked,
           tuple((a.id, a.feed, content_key(a.title, a.text or "")) for a in placement_order(arts)))
    hit = _FACTS_CACHE.get(key)
    if hit is not None:
        return copy.deepcopy(hit)
    facts = copy.deepcopy(facts)
    support_check(facts, arts)
    if checked:  # a pipeline result: its source lines must still match the articles
        check_lines(facts, arts, require_check=True, verify_rows=False)
        summary.recheck(facts)  # the summary keeps only lines the Facts card still shows
    else:
        facts.pop("summary", None)
    annotate_ok(facts, arts, gate)
    if checked:
        tidy(facts)
    _FACTS_CACHE.put(key, copy.deepcopy(facts))
    return facts


def derive(stories: Sequence[Story], articles: Iterable[Article], feeds: Sequence[Feed], settings: Settings,
           extracted: set[str] | frozenset[str] = frozenset(), edits_count: int = 0,
           check_facts: bool = True) -> DigestResult:
    """`stories` in creation order. Facts are deep-copied before the gate runs, so inputs are untouched."""
    feed_type = {f.id: f.type for f in feeds}
    publishers = {f.id: f.publisher for f in feeds}
    by_story: dict[str, list[Article]] = {}
    for a in placement_order(articles):
        if a.story:
            by_story.setdefault(a.story, []).append(a)

    out: dict[str, Derived] = {}
    ranked: list[Ranked] = []
    for s in stories:
        arts = by_story.get(s.id)
        if not arts:
            continue
        src = sources_of(arts, feed_type)
        independent = {publishers.get(fid, f"feed:{fid}") for fid in src.order if fid not in src.copy_of}
        order = lead_order([a.title for a in arts])
        d = Derived(id=s.id, folder=s.folder, arts=arts, indep=len(independent), copy_of=src.copy_of, feeds=src.order,
                    first=arts[0].at, last=max(a.at for a in arts), lead=arts[order[0]],
                    facts=(s.checked or s.facts) or None,
                    extracted=s.id in extracted, order=tuple(order))
        out[s.id] = d
        ranked.append(Ranked(id=s.id, folder=s.folder, indep=d.indep, n_feeds=len(d.feeds), first=d.first,
                             has_facts=bool(s.facts or s.checked)))

    assign_tiers(ranked, settings.cutoff_of, settings.llm_on)
    for r in ranked:
        out[r.id].tier = r.tier

    by_id = {s.id: s for s in stories}
    tot = {"ok": 0, "bad": 0, "moved": 0}
    for d in out.values():
        if d.facts:
            d.facts = (_checked_facts(d.facts, d.arts, settings.gate, bool(by_id[d.id].checked))
                       if check_facts else copy.deepcopy(d.facts))
        st = fact_stats(d.facts, d.arts, d.show_facts, settings.gate,
                        prechecked=bool(d.facts and check_facts))
        for k in tot:
            tot[k] += st[k]
    healthy = sum(1 for f in feeds if f.health == "ok")
    totals = {
        "arts": sum(len(d.arts) for d in out.values()),
        "stories": len(out),
        **tot,
        "copies": sum(len(d.copy_of) for d in out.values()),
        "edits": edits_count,
        "healthy": healthy,
        "tierB": sum(1 for d in out.values() if d.tier == "B"),
        "matched": sum(len(d.facts["shared"]) for d in out.values() if d.show_facts),
    }
    return DigestResult(stories=out, order=list(out), totals=totals, min_sources=settings.min_sources)
