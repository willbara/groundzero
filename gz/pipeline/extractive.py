"""Demo stand-in for "extract now" when no model is available (demo `extractive`).

Sentences are lifted verbatim from the feed summaries; sentences that share half their content words
across outlets become "shared". The result carries `demo: true` and the UI labels it as such.
Phase 6 replaces this with real extraction; it stays only as the fallback when the LLM is off.
"""
from __future__ import annotations

import re
from collections.abc import Mapping, Sequence

from .tally import Art, placement_order
from .text import JS_S, js_trim, words

_SPLIT = re.compile(rf"(?<=[.!?]){JS_S}+|\n+")
_SKIP = re.compile(r"\?$|^(continue reading|read more)", re.I | re.ASCII)


def extractive(arts: Sequence[Art], copy_of: Mapping[str, str]) -> dict:
    arts = placement_order(arts)
    feeds = [f for f in dict.fromkeys(a.feed for a in arts) if not copy_of.get(f)]
    sents = []
    for f in feeds:
        for a in (x for x in arts if x.feed == f):
            for t in _SPLIT.split(a.text):
                t = js_trim(t)
                if 40 <= len(t) <= 260 and not _SKIP.search(t):
                    sents.append({"f": f, "t": t, "w": words(t)})

    def ov(x: set, y: set) -> float:
        return len(x & y) / max(1, min(len(x), len(y)))

    used: set[int] = set()
    shared, unique = [], []
    for i, a in enumerate(sents):
        if i in used:
            continue
        grp = [(j, b) for j, b in enumerate(sents) if j != i and j not in used and b["f"] != a["f"] and ov(a["w"], b["w"]) >= 0.5]
        if grp:
            used.add(i)
            used.update(j for j, _ in grp)
            shared.append({"t": a["t"], "o": [a["f"], *dict.fromkeys(b["f"] for _, b in grp)], "q": {"o": a["f"], "t": a["t"]}})
    for f in feeds:
        x = next((i for i, a in enumerate(sents) if a["f"] == f and i not in used), -1)
        if x >= 0:
            used.add(x)
            unique.append({"t": sents[x]["t"], "o": [f], "q": {"o": f, "t": sents[x]["t"]}})
    return {"shared": shared, "numbers": [], "unique": unique[:5], "claims": [], "dropped": [], "demo": True}
