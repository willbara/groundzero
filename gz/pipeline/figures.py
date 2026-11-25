"""Which figure rows measure the same thing. Rules decide; label embeddings only set a floor and an order.

Why rules: embedding similarity can't tell quantities apart. In one story "barrels of solvent" and
"pounds of solvent" score higher (0.97) than two labels for the same count (0.86 to 0.90).

The two mistakes are not equal, so the two links are not equally strict. A false "outlets disagree" is the
worst thing this product can show.
  same value     same unit and number, no opposite direction, and a shared label word or a number of 100+
  values differ  same unit, the same label words (so the same direction), within 10x of each other, one value
                 per outlet, and neither outlet gives a second value under those words
Missing a disagreement because two outlets word a label differently is the accepted failure.
"""
from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import combinations

import numpy as np

from .verify import _COMPOUND, _NUMW_RX, _TENS, _THOUSANDS, _UNITS

DISTINCT = 100    # an equal number this large is unlikely to be a coincidence
MAX_RATIO = 10.0  # values further apart than this are taken to be different quantities

_NUM = re.compile(r"\d+(?:\.\d+)?")
_MONTH = (r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|"
          r"oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)")
_NOT_A_QUANTITY = re.compile(
    r"\d+\.\d+\.\d+"                                          # IP address, version
    r"|\d{1,2}:\d{2}"                                         # time of day
    r"|\d{4}-\d\d-\d\d|\d{1,2}/\d{1,2}/\d{2,4}"               # numeric date
    rf"|\b{_MONTH}\b\.?\s*\d|\d(?:st|nd|rd|th)?\s+{_MONTH}\b"  # written date
    r"|[a-z]-?\d")                                            # identifier: CVE-2026, AXT1800, H100
_VAGUE = re.compile(r"\b(?:dozens?|half|quarter|third|doubled?|tripled?|twice|hundreds?|thousands?|millions?|"
                    r"billions?|trillions?)\b")
_MAG = {"thousand": 1e3, "million": 1e6, "billion": 1e9, "trillion": 1e12,
        "k": 1e3, "m": 1e6, "mn": 1e6, "b": 1e9, "bn": 1e9, "tn": 1e12}
_MAG_RX = r"(?:\s?(?:thousand|million|billion|trillion|bn|mn|tn)\b|[kmb]\b)?"
_MEASURES = {
    "pound": "pounds?|lbs?", "ton": "tons?", "tonne": "tonnes?", "kg": "kg|kilograms?", "mile": "miles?",
    "km": "km|kilomet(?:er|re)s?", "metre": "met(?:er|re)s?", "foot": "feet|foot|ft", "second": "seconds?",
    "minute": "minutes?", "hour": "hours?", "day": "days?", "week": "weeks?", "month": "months?",
    "year": "years?", "page": "pages?", "degree": "degrees?", "gigabyte": "gb|gigabytes?",
    "terabyte": "tb|terabytes?", "watt": "(?:mega|giga|kilo)?watts?",
}
# what may follow a number, tried in this order. shortcut: no unit conversion (lb and kg are never compared)
_SUFFIX = [("percent", r"%|per ?cent\b|percentage\b"), ("times", r"times\b|-?fold\b|x\b"),
           ("money:$", r"(?:us )?dollars?\b|usd\b"),
           *((unit, rf"(?:metric )?(?:{rx})\b") for unit, rx in _MEASURES.items())]

_STOP = {"a", "an", "and", "at", "by", "for", "from", "in", "of", "on", "the", "to", "with",
         "number", "count", "total", "toll", "figure", "amount", "reported", "people"}
_SAME_WORD = {**dict.fromkeys(["dead", "died", "killed", "fatality", "fatalitie"], "death"),
              **dict.fromkeys(["injured", "injurie", "wounded"], "injury"),
              **dict.fromkeys(["increase", "rise", "surge", "jump", "gain", "growth", "climb"], "up"),
              **dict.fromkeys(["decrease", "decline", "drop", "fall", "slump", "plunge"], "down")}


@dataclass(frozen=True)
class Quantity:
    number: float | None  # None: a real quantity with no single number ("more than doubled", a range)
    unit: str = ""        # percent | times | money:<sign> | a measure | count


def _digits(s: str) -> str:
    """Lower case, thousands commas removed, number words written as digits."""
    s = _THOUSANDS.sub(r"\1\2", s.lower())
    s = _COMPOUND.sub(lambda m: str(_TENS[m[1]] + _UNITS[m[2]]), s)
    for rx, v in _NUMW_RX:
        s = rx.sub(v, s)
    return s


def parse(label: str, value: str, quote: str = "", sentence: str = "") -> Quantity | None:
    """The figure as a number and a unit, or None if it is not a quantity at all (date, address, identifier,
    name). The unit often isn't in the value ("68"), so the quote and then the fact sentence are searched."""
    raw = _THOUSANDS.sub(r"\1\2", value.lower())
    if _NOT_A_QUANTITY.search(raw):
        return None
    if re.fullmatch(r"(?:19|20)\d\d", raw.strip()) and re.search(r"date|year|deadline", label.lower()):
        return None
    v = _digits(value)
    nums = _NUM.findall(v)
    if _VAGUE.search(raw) and (not nums or nums == ["100"]):  # "a dozen", "half a year", "hundreds"
        return Quantity(None)
    if not nums:
        return None
    if len(set(nums)) > 1:
        return Quantity(None)
    here = re.compile(rf"(?:([$£€¥₹])\s?)?(?<![\d.]){re.escape(nums[0])}(?!\d|\.\d)({_MAG_RX})[\s-]*")
    scale, unit = 1.0, ""
    for text in (v, _digits(quote), _digits(sentence)):
        for m in here.finditer(text):
            if scale == 1.0 and m[2]:
                scale = _MAG[m[2].strip()]
            rest = text[m.end():]
            unit = f"money:{m[1]}" if m[1] else next((u for u, rx in _SUFFIX if re.match(rx, rest)), "")
            if unit:
                break
        if unit:
            break
    return Quantity(round(float(nums[0]) * scale, 6), unit or "count")


def label_words(label: str) -> frozenset[str]:
    """What a label is about, with plurals, direction words and casualty words made comparable."""
    out = set()
    for w in re.findall(r"[a-z0-9]+", label.lower().replace("’", "'").replace("'s", "")):
        if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]
        w = _SAME_WORD.get(w, w)
        if w not in _STOP:
            out.add(w)
    return frozenset(out)


def _opposed(a: frozenset[str], b: frozenset[str]) -> bool:
    return ("up" in a and "down" in b) or ("down" in a and "up" in b)


def group(quantities: Sequence[Quantity], labels: Sequence[str], outlets: Sequence[str],
          label_vecs: np.ndarray | None, floor: float) -> list[list[int]]:
    """Indexes of figure rows that report the same measure. Without vectors, nothing is grouped.

    Not union-find over similar pairs: that chains, and one loose link puts unrelated numbers on one card."""
    n = len(quantities)
    clusters = {i: [i] for i in range(n)}
    if label_vecs is None or n < 2:
        return list(clusters.values())
    words = [label_words(x) for x in labels]
    sims = label_vecs @ label_vecs.T
    number = [q.number for q in quantities]

    def comparable(i: int, j: int) -> bool:
        return (number[i] is not None and number[j] is not None and quantities[i].unit == quantities[j].unit
                and not _opposed(words[i], words[j]))

    ambiguous = {k for i, j in combinations(range(n), 2) for k in (i, j)
                 if outlets[i] == outlets[j] and comparable(i, j) and words[i] == words[j] and number[i] != number[j]}

    def same(i: int, j: int) -> bool:
        return number[i] == number[j] and bool(words[i] & words[j] or abs(number[i]) >= DISTINCT)

    def differ(i: int, j: int) -> bool:
        lo, hi = sorted((abs(number[i]), abs(number[j])))
        return (number[i] != number[j] and bool(words[i]) and words[i] == words[j] and hi <= lo * MAX_RATIO
                and i not in ambiguous and j not in ambiguous)

    where = list(range(n))  # row -> its cluster's key
    pairs = sorted(((i, j) for i, j in combinations(range(n), 2)
                    if outlets[i] != outlets[j] and comparable(i, j) and sims[i, j] >= floor),
                   key=lambda p: -float(sims[p]))
    for link, values_must_match in ((same, True), (differ, False)):  # agreements first, then disagreements
        for i, j in pairs:
            a, b = where[i], where[j]
            if a == b or not link(i, j):
                continue
            merged = clusters[a] + clusters[b]
            # every pair must be comparable, and no outlet may end up with two values
            if not all(comparable(x, y) and (number[x] == number[y] or (not values_must_match and outlets[x] != outlets[y]))
                       for x in clusters[a] for y in clusters[b]):
                continue
            clusters[a] = merged
            for k in clusters.pop(b):
                where[k] = a
    return sorted((sorted(c) for c in clusters.values()), key=lambda c: c[0])
