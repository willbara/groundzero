"""Recorded model outputs for extraction tests, built from the fixture's prepared facts.

For each fixture story with facts, every fact becomes what the model "said" about the article its quote
comes from, including the deliberately wrong outputs the demo shows as dropped. A FakeLlama router
answers each chat call by looking up the article from the prompt's headline.
"""
from __future__ import annotations

import json

from gz import fixture

FX = fixture.load()
FEED_BY_NAME = {f.name: f.id for f in FX.feeds}
# (headline, outlet) — headlines alone collide: syndicated copies repeat them word for word
BY_TITLE = {(a.title, a.feed): a for a in FX.articles}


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


OUTPUTS = fixture_outputs()


def article_of(body: dict):
    lines = body["messages"][-1]["content"].split("\n", 2)
    outlet = lines[0].removeprefix("Outlet: ").strip()
    title = lines[1].removeprefix("Headline: ").strip()
    return BY_TITLE.get((title, FEED_BY_NAME.get(outlet)))


# The pipeline sends one article per outlet, so the recorded answer is per (story, outlet).
BY_OUTLET: dict[tuple[str, str], list[dict]] = {}
for _aid, _items in OUTPUTS.items():
    _a = next(x for x in FX.articles if x.id == _aid)
    BY_OUTLET.setdefault((_a.story, _a.feed), []).extend(_items)


def router(overrides: dict[int, list[dict]] | None = None):
    """Chat reply for a request: the recorded facts for the outlet whose article is in the prompt."""
    over = overrides or {}

    def reply(body: dict) -> str:
        a = article_of(body)
        if a is None:
            items = []
        elif a.id in over:
            items = over[a.id]
        else:
            items = BY_OUTLET.get((a.story, a.feed), [])
        return json.dumps({"facts": items[:5]})
    return reply
