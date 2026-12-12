"""Whether two outlets' sentences are about a specific shared thing, not just the same story. Rules only.

Words that run all through a story ("Nvidia", "Huang") say nothing about whether two sentences make the same
point; words that few of its sentences use ("pardon", "refresh") do. The score is the cosine of the two sentences'
words, each weighted by how rare it is among all the sentences of the story's articles.

Chosen on 61 stories judged by hand (method: tests/golden/reviews/diff-FRESH-METHOD.md; the judged sheet quotes articles and is kept locally); it can only remove links.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from itertools import combinations

from .cluster import words
from .tally import Art

MIN_SHARED = 0.07
_SENTENCES = re.compile(r"(?<=[.!?])\s+|\n+")


def scorer(arts: Sequence[Art]) -> Callable[[str, str], float]:
    sentences = [set(words("", s)) for a in arts for s in [a.title, *_SENTENCES.split(a.text or "")] if s]
    seen = Counter(w for s in sentences for w in s)
    n = len(sentences)

    def weight(ws: set[str]) -> float:
        return sum(math.log((n + 1) / (seen.get(w, 0) + 1)) ** 2 for w in ws)

    def score(a: str, b: str) -> float:
        if a == b:
            return 1.0
        x, y = set(words("", a)), set(words("", b))
        norm = math.sqrt(weight(x) * weight(y))
        return weight(x & y) / norm if norm else 0.0

    return score


def split(lines: list[dict], score: Callable[[str, str], float]) -> tuple[list[dict], list[dict]]:
    """(the lines of a match that may be shown together, the lines taken out). Every pair left from two outlets
    reaches MIN_SHARED: the line with the most failing pairs goes first (a tie: the least related one)."""
    kept, out = list(lines), []
    while True:
        scores = {i: [score(x["t"], y["t"]) for j, y in enumerate(kept) if i != j and x["o"] != y["o"]]
                  for i, x in enumerate(kept)}
        failing = {i: sum(s < MIN_SHARED for s in v) for i, v in scores.items()}
        if not any(failing.values()):
            return kept, out
        worst = max(failing, key=lambda i: (failing[i], -sum(scores[i]), i))
        out.append(kept.pop(worst))


# A line that is little more than a price or a discount ("$59.99", "(save $100)", "Buy now for $24.99") says
# nothing on its own, so it can't show that two outlets make one point. As frozen in refinement round 1
# (data/choice-test/refine/variants.py, 2026-11-27): fewer than 3 words of two or more letters, leaving out these.
_FILL = frozenset("save buy rent off now only just on at the a for to of was with".split())
_WORD = re.compile(r"[A-Za-z][A-Za-z'’]+")


def names_nothing(text: str) -> bool:
    return sum(w.lower() not in _FILL for w in _WORD.findall(text)) < 3


def seen_as(line: dict) -> tuple[str, str]:
    """What the reader sees as one line: an outlet and its sentence."""
    return line["o"], line["t"]


def _links(lines: Iterable[dict]) -> set[frozenset]:
    """The pairs of two outlets' sentences that showing these lines together puts side by side."""
    return {frozenset((seen_as(x), seen_as(y))) for x, y in combinations(lines, 2) if x["o"] != y["o"]}


def holds(outer: dict, inner: dict) -> bool:
    """Whether one outlet's shown line is, or has inside it, another of its lines, so both would repeat words."""
    return outer["o"] == inner["o"] and inner["t"] in outer["t"]


def combine(rows: list[dict]) -> list[dict]:
    """Matched rows that show the same sentence become one, but only when that puts no two outlets' sentences
    side by side that no row already did, and each outlet is left with one line. The result takes the first
    row's place and shows each sentence once.

    One line per outlet, because a match means every line states one fact (rule 11, judged whole). Rows that
    share only one outlet's sentence (it states two facts, another outlet gives each in its own line) stay apart,
    and the repeat is marked: combined, no one fact was in all of their lines. On 377 judged matches, all 4 such
    combined rows were wrong, and no right match had an outlet with two lines."""
    shown = {link for r in rows for link in _links(r["lines"])}
    out = list(rows)
    while True:
        for i, j in combinations(range(len(out)), 2):
            a, b = out[i], out[j]
            both: dict[tuple[str, str], dict] = {}
            for x in (*a["lines"], *b["lines"]):
                both.setdefault(seen_as(x), x)
            if len(both) < len(a["lines"]) + len(b["lines"]) and _links(both.values()) <= shown:
                whole = [x for k, x in both.items() if not any(holds(y, x) for j, y in both.items() if j != k)]
                if len({x["o"] for x in whole}) < len(whole):
                    continue
                outlets = list(dict.fromkeys(x["o"] for x in both.values()))
                lines = sorted(whole, key=lambda x: (outlets.index(x["o"]), x["a"], x["f"] != "title", x["s"]))
                out[i] = {**a, "o": list(dict.fromkeys([*a["o"], *b["o"]])), "lines": lines}
                del out[j]
                break
        else:
            return out
