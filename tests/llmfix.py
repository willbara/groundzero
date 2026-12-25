"""Recorded model outputs for extraction tests, built from the fixture's prepared facts.

For each fixture story with facts, every fact becomes what the model "said" about the article its quote
comes from, including the deliberately wrong outputs that show as dropped. A FakeLlama router
answers each chat call by looking up the article from the prompt's headline.
"""
from __future__ import annotations

import functools
import json

from feedfix import FX

from gz.pipeline import groupcheck, summary


@functools.cache
def _recorded():
    """What the model is recorded as saying, worked out on first use: importing this module reads nothing."""
    feed_by_name = {f.name: f.id for f in FX.feeds}
    # (headline, outlet): headlines alone collide, since syndicated copies repeat them word for word
    by_title = {(a.title, a.feed): a for a in FX.articles}
    # The pipeline sends one article per outlet, so the recorded answer is per (story, outlet).
    by_outlet: dict[tuple[str, str], list[dict]] = {}
    for aid, items in fixture_outputs().items():
        a = next(x for x in FX.articles if x.id == aid)
        by_outlet.setdefault((a.story, a.feed), []).extend(items)
    return feed_by_name, by_title, by_outlet


def _article_for(story_id: str, feed: str, quote: str):
    arts = sorted((a for a in FX.articles if a.story == story_id and a.feed == feed), key=lambda a: (a.at, a.id))
    for a in arts:
        if quote.lower() in f"{a.title}\n\n{a.text}".lower():
            return a
    return arts[0] if arts else None


def fixture_outputs() -> dict[int, list[dict]]:
    out: dict[int, list[dict]] = {}

    def add(story, feed, item):
        a = _article_for(story, feed, item["quote"])
        if a is not None:
            out.setdefault(a.id, []).append(item)

    for s in FX.stories:
        f = s.facts
        if not f:
            continue
        for r in f["shared"] + f["unique"]:
            add(s.id, r["q"]["o"], {"kind": "fact", "text": r["t"], "quote": r["q"]["t"], "who": "", "label": "", "value": ""})
        for r in f["claims"]:
            add(s.id, r["q"]["o"], {"kind": "claim", "text": r["t"], "quote": r["q"]["t"], "who": r["who"], "label": "", "value": ""})
        for g in f["numbers"]:
            for v in g["vals"]:
                add(s.id, v["q"]["o"], {"kind": "figure", "text": f"{g['label']}: {v['v']}", "quote": v["q"]["t"],
                                        "who": "", "label": g["label"], "value": v["v"]})
        for d in f["dropped"]:
            add(s.id, d["q"]["o"], {"kind": "fact", "text": d["t"], "quote": d["q"]["t"], "who": "", "label": "", "value": ""})
    return out


def article_of(body: dict):
    lines = body["messages"][-1]["content"].split("\n", 2)
    outlet = lines[0].removeprefix("Outlet: ").strip()
    title = lines[1].removeprefix("Headline: ").strip()
    feed_by_name, by_title, _ = _recorded()
    return by_title.get((title, feed_by_name.get(outlet)))


def router(overrides: dict[int, list[dict]] | None = None):
    """Chat reply for a request: the recorded facts for the outlet whose article is in the prompt."""
    over = overrides or {}
    by_outlet = _recorded()[2]

    def reply(body: dict) -> str:
        if body["messages"][0]["content"] == groupcheck.PROMPT:  # the group check: every line states the fact
            n = len(body["messages"][-1]["content"].splitlines())
            return json.dumps({"fact": "(test)", "state_it": list(range(1, n + 1))})
        if body["messages"][0]["content"] == summary.PROMPT:  # the summary: the first two lines, word for word
            rows = [ln for ln in body["messages"][-1]["content"].splitlines()[1:] if " — " in ln][:2]
            return json.dumps({"summary": [{"fact": f"fact {i}", "lines": [i], "text": ln.split(" — ", 1)[1]}
                                           for i, ln in enumerate(rows, 1)]})
        if body["messages"][0]["content"] == summary.NEWS_PROMPT:  # its repeat check: two different pieces of news
            return json.dumps({"first": "(test)", "second": "(test)", "same": False})
        a = article_of(body)
        if a is None:
            items = []
        elif a.id in over:
            items = over[a.id]
        else:
            items = by_outlet.get((a.story, a.feed), [])
        return json.dumps({"facts": items[:5]})
    return reply
