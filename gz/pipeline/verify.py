"""The support check (verification gate). Rules only, no model.

Ported from demo/app.js (`norm`, `storedText`, `verify`, `numsIn`, `around`, `speaker`, `supportCheck`).
Every fact the model proposes must:
  1. quote text that exists in the stored article text   → else dropped, why="missing"
     (one exception: a split quotation `“A,” X said, “b` copied as one → kept, attributed, shown whole)
  2. carry no number its quote doesn't carry              → else dropped, why="numbers"
  3. keep attribution: a fact stated flatly whose quote sits next to "said"/"according to"
     is moved to attributed claims with the speaker found by a regex → moved

Facts are demo-shaped dicts (see gz/models.py `StoryFacts`): rows {t, o, q:{o,t}, who?, kind?}, figure
groups {label, vals:[{v, o, q}]}, dropped rows {t, o, q, why, ...}. The check mutates and returns them.
"""
from __future__ import annotations

import re
from array import array
from bisect import bisect_left, bisect_right
from collections.abc import Callable, Sequence
from functools import lru_cache
from typing import Any

from . import groupcheck, related
from .cache import BoundedCache
from .tally import Art, placement_order
from .text import JS_S, js_lower, js_trim

GATE_MODES = ("normalized", "strict")


# Typography only: the same words, spelled with different punctuation. Models write a straight ' for a
# source's ’ and ... for …, almost every time, so a gate that ignores this punishes the model for nothing.
# (The demo's displayed check folded curly quotes but its drop decision, `around`, did not; its
# hand-written fixture never showed the difference, real model output does.)
_FOLD = {"…": "...", "–": "-", "—": "-"}
# Quote marks of every shape. Models also swap a source's inner “double” quotes for 'single' ones (or drop them),
# so a quote mark that is not an apostrophe inside a word is ignored; the words are what the gate compares.
_QUOTES = "'\"‘’“”"


def norm(t: str, gate: str = "normalized") -> str:
    return t if gate == "strict" else _fold(t)[0]


_EDGE = " .,;:!?\"'"


def _core(folded: str) -> str:
    """A folded quote without the punctuation at its edges. A model that copies a clause from the middle of a
    sentence often ends it with a full stop, or wraps it in quote marks, where the source continues with
    `,"` or `."`. The words are what the gate checks; sentence punctuation at the ends carries no claim."""
    return folded.strip(_EDGE)


_SENT_MAX = 400  # longest sentence a short quote may be widened to
_GAP = 200      # most characters an elision "..." may skip
_MIN_PIECE = 8  # shortest piece of an elided quote; a lone "the" proves nothing


def _locate(Tf: str, qf: str) -> tuple[int, int] | None:
    """Where a folded quote sits in folded text, as (start, end), or None. A quote with an elision
    (`a ... b`, `a [...] b`) is found when each piece is verbatim, in order, within `_GAP` characters of
    the last: the usual way to quote around a clause. Pieces from far apart are a splice, and fail. The first
    piece is tried wherever it appears ("the suspects" opens many sentences), and the tightest fit is taken."""
    pieces = [p for p in (_core(x.strip(" []")) for x in qf.split("...")) if p]
    if not pieces or (len(pieces) > 1 and min(map(len, pieces)) < _MIN_PIECE):
        return None
    best = None
    first = Tf.find(pieces[0])
    while first >= 0:
        end = first + len(pieces[0])
        for p in pieces[1:]:
            k = Tf.find(p, end)
            if k < 0 or k - end > _GAP:
                break
            end = k + len(p)
        else:
            if best is None or end - first < best[1] - best[0]:
                best = first, end
        first = Tf.find(pieces[0], first + 1) if len(pieces) > 1 else -1
    return best


# Everything `_fold` treats one character at a time: whitespace, quote marks, and the typography `_FOLD` rewrites.
# Matching only these lets whole runs of ordinary text be lowercased in one C call instead of per character.
_SPECIAL = re.compile(f"(?:{JS_S}|[{re.escape(_QUOTES)}…–—])")


# Folded text is cached by the text itself: a story's article text is folded once per request for every quote it
# carries, and again on the next request. The index map costs 4 bytes a character in an array, so the budget is in
# characters (about 4 M, roughly 20 MB with the folded strings); a text longer than that is folded each time.
_FOLD_CACHE = BoundedCache(max_entries=4096, max_weight=4_000_000)


def _fold(s: str) -> tuple[str, array]:
    hit = _FOLD_CACHE.get(s)
    if hit is None:
        hit = _fold_uncached(s)
        _FOLD_CACHE.put(s, hit, weight=len(s))
    return hit  # shared: callers only read it


def _fold_uncached(s: str) -> tuple[str, array]:
    """`norm`, plus the index in `s` each folded character came from (for mapping a match back)."""
    out: list[str] = []
    idx: list[int] = []
    prev_space = False
    n = len(s)
    pos = 0
    for m in _SPECIAL.finditer(s):
        i = m.start()
        if i > pos:
            run = s[pos:i]
            low = js_lower(run)
            out.append(low)
            if len(low) == len(run):
                idx.extend(range(pos, i))
            else:  # a character whose lower case is longer, such as İ
                for k, ch in enumerate(run):
                    idx.extend([pos + k] * len(js_lower(ch)))
            prev_space = False
        ch = m.group()
        if ch in _QUOTES:
            if 0 < i < n - 1 and s[i - 1].isalnum() and s[i + 1].isalnum():
                out.append("'")  # an apostrophe: don't, Newsom's
                idx.append(i)
        elif ch in _FOLD:
            low = js_lower(_FOLD[ch])
            out.append(low)
            idx.extend([i] * len(low))
            prev_space = False
        else:  # whitespace: one space, however it was written or repeated
            if not prev_space:
                out.append(" ")
                idx.append(i)
            prev_space = True
        pos = m.end()
    if pos < n:
        run = s[pos:]
        low = js_lower(run)
        out.append(low)
        if len(low) == len(run):
            idx.extend(range(pos, n))
        else:
            for k, ch in enumerate(run):
                idx.extend([pos + k] * len(js_lower(ch)))
    return "".join(out), array("I", idx)


def stored_text(arts: Sequence[Art], feed: str, article: int | None = None) -> str:
    """An outlet's headlines and bodies, optionally scoped to the article the model read."""
    return "\n\n".join(f"{a.title}\n\n{a.text}" for a in arts if a.feed == feed and (article is None or a.id == article))


def _quote_texts(arts: Sequence[Art], q: dict) -> tuple[str, ...]:
    if (article := q.get("a")) is None:
        return (stored_text(arts, q["o"]),)
    for a in arts:
        if a.id == article and a.feed == q["o"]:
            return a.title or "", a.text or ""
    return ()


def verify_quote(arts: Sequence[Art], q: dict, gate: str = "normalized") -> bool:
    texts = _quote_texts(arts, q)
    if gate == "strict":
        return any(t and q["t"] in t for t in texts)
    quote = norm(q["t"], gate)
    return any(t and _locate(norm(t, gate), quote) is not None for t in texts)


NUMW = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
        "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
        "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
        "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90, "hundred": 100}
_NUMW_RX = [(re.compile(rf"\b{w}\b", re.ASCII), str(v)) for w, v in NUMW.items()]
_TENS = {w: v for w, v in NUMW.items() if v in range(20, 100)}
_UNITS = {w: v for w, v in NUMW.items() if v in range(1, 10)}
# "twenty-nine" is 29, not 20 and 9: read the compound before the single words
_COMPOUND = re.compile(rf"\b({'|'.join(_TENS)})[- ]({'|'.join(_UNITS)})\b", re.ASCII)
_THOUSANDS = re.compile(r"(\d),(\d)", re.ASCII)
_NUM = re.compile(r"\d+(?:\.\d+)?", re.ASCII)
_A_AN = re.compile(r"\b(a|an)\b", re.ASCII)
# "no one", "one another", "one's" and the pronoun ending "not a close one" are not the number 1
_NOT_ONE = re.compile(r"\b(?:no|any|every) one\b|\bone another\b|\bone's\b"
                      r"|\b(?:a|an) [a-z]+ one(?=\s*(?:[.,;:!?)\"'”’]|$))", re.ASCII)
_ONE = re.compile(r"\b(?:1|one)\b(?![.,]\d)(?: ([a-z]+))?", re.ASCII)
_DAY = re.compile(r"\b(mon|tues|wednes|thurs|fri|satur|sun)day\b", re.I | re.ASCII)
_MAG = {"k": 1e3, "thousand": 1e3, "m": 1e6, "mn": 1e6, "mln": 1e6, "million": 1e6, "b": 1e9, "bn": 1e9,
        "bln": 1e9, "billion": 1e9, "tn": 1e12, "trillion": 1e12}
# A lone letter after one digit that follows a letter is part of a name ("B2B"), not a size.
# shortcut: other spellings ("5 mil", "$5 M" with a space) aren't read as sizes, so a fact spelling one out is
# dropped; add them here if real rows show them.
_MAG_RX = re.compile(r"(\d+(?:\.\d+)?)(?:[\s-]?(thousand|million|billion|trillion|bn|mn|bln|mln|tn)|(?<![a-z]\d)(k|m|b))\b",
                     re.ASCII)
# The first number of a range shares the second one's size: "$3 to $5 billion", "between 3 and 5 million".
_RANGE_FIRST = re.compile(r"(?:\bbetween (?:us)?[$£€¥₹]?(\d+(?:\.\d+)?) and|(?<![\d.])(\d+(?:\.\d+)?) ?(?:to|or|-|–|—))"
                          r" ?(?:us)?[$£€¥₹]? ?$")
# A capitalised word with digits, like "Xiaomi 18", "Microsoft 365", "Platform9": a name, not a quantity.
# Months and weekdays are left out on purpose: "November 12" is a date a quote must carry.
# A hyphen counts only after capitals alone ("MD-11", "F-35"): "Under-18" and "Mid-2026" hold real numbers.
_NAME_NUM = re.compile(r"\b(?!(?i:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec|mon|tue|wed|thu|fri|sat|sun)[a-z]*\b)"
                       r"(?:[A-Z][A-Za-z]*\s?|[A-Z]{1,5}-)\d+(?:\.\d+)?\b")


# A name that starts with digits: "1Password", "3DMark", "8BitDo", "23andMe", "7-Eleven". Narrow on purpose, as
# most digits run into letters are quantities ("16GB", "10Gbps", "5kWh", "65-Inch", "100th"): at most two digits,
# then a capitalised word of four letters or more, or two capitalised parts, or "andMe". "3M" is left a number,
# as it usually means three million.
_DIGIT_NAME = re.compile(r"\b(?:7-Eleven|\d{1,2}(?![A-Za-z]*(?:bps|Bytes?)\b)"
                         r"(?:[A-Z]*[A-Z][a-z]{3,}|[A-Z][a-z]+[A-Z][a-z]*|[a-z]{2,}[A-Z][a-z]+)[A-Za-z]*)\b",
                         re.ASCII)


def as_digits(t: str) -> str:
    """Lower case, thousands commas removed, number words written as digits."""
    t = _THOUSANDS.sub(r"\1\2", js_lower(str(t)))
    t = _COMPOUND.sub(lambda m: str(_TENS[m[1]] + _UNITS[m[2]]), t)
    for rx, v in _NUMW_RX:
        t = rx.sub(v, t)
    return t


def nums_in(t: str, a_is_one: bool = False) -> list[str]:
    """Numbers in a text, digits and number words, in first-seen order (a JS Set). Digits that start a name
    aren't numbers."""
    t = _THOUSANDS.sub(r"\1\2", js_lower(_DIGIT_NAME.sub(" ", str(t))))
    t = _COMPOUND.sub(lambda m: str(_TENS[m[1]] + _UNITS[m[2]]), t)
    t = _NOT_ONE.sub(" ", t)
    out = dict.fromkeys(_NUM.findall(t))
    for rx, v in _NUMW_RX:
        if rx.search(t):
            out.setdefault(v)
    if a_is_one and _A_AN.search(t):
        out.setdefault("1")
    return list(out)


@lru_cache(maxsize=512)
def _a_thing_rx(t: str) -> re.Pattern:
    return re.compile(rf"\b(?:a|an) {re.escape(t)}\b")


def _one_is_a(text: str, quote: str) -> bool:
    """Every 1 in the text counts a thing the quote counts with "a": "1 clock" beside "a clock"."""
    things = [m[1] for m in _ONE.finditer(js_lower(str(text)))]
    q = js_lower(quote)
    return bool(things) and all(t and _a_thing_rx(t).search(q) for t in things)


# A clipped decade ("'60s", including the typographic apostrophes ’ and ‘) names the 1960s. The gate
# compares both the quote and the model's wording through expanded(), so this accepts either spelling
# without changing what the page shows. Unclipped decades ("1960s") already read as 1960.
_DECADE = re.compile(r"['’‘](\d{2})s\b", re.ASCII)
# '00s, '10s and '20s can mean either century: "'20s" is the 1920s or the 2020s. Both readings are kept so a
# modern story is not dropped for writing 2020s; a later decade ('30s and up) is past-century only.
_AMBIGUOUS_DECADES = frozenset({"00", "10", "20"})


def _full(number: str, size: str) -> str:
    return str(round(float(number) * _MAG[size]))


def _sizes(low: str) -> list[tuple[str, str, re.Match]]:
    """Each figure written with a size, as (digits, spelled out in full, match). `low` is from as_digits."""
    return [(m[1], _full(m[1], m[2] or m[3]), m) for m in _MAG_RX.finditer(low)]


def expanded(t: str) -> dict[str, list[set[str]]]:
    """A figure written with a magnitude or a clipped decade, spelled out in full: "1.5 million" ->
    {"1.5": [{"1500000"}]}, "$5m" -> {"5": [{"5000000"}]}, "'60s" -> {"60": [{"1960"}]}. A model often writes
    5,000,000 where the source says $5m; both are the same number. The digits can mean more than one thing
    in one text ("the '60s ... 60 million"), so each key holds one set per mention: the ways to read it."""
    out: dict[str, list[set[str]]] = {}
    low = as_digits(t)
    for digits, full, _ in _sizes(low):
        out.setdefault(digits, []).append({full})
    for m in _DECADE.finditer(low):
        readings = {"19" + m[1]}
        if m[1] in _AMBIGUOUS_DECADES:
            readings.add("20" + m[1])
        out.setdefault(m[1], []).append(readings)
    return out


def _lacking(text: str, evidence: str, fig: bool) -> list[str]:
    """The numbers in `text` that `evidence` doesn't support. Matching digits are not enough where the text
    gives a size: "5 billion" needs the evidence to say that figure, not "5 million" or a bare 5."""
    have = set(nums_in(evidence, fig)).union(*(m for mentions in expanded(evidence).values() for m in mentions))
    low = as_digits(evidence)
    for _, _, m in _sizes(low):
        first = _RANGE_FIRST.search(low, max(0, m.start() - 40), m.start())
        if first and float(first[1] or first[2]) < float(m[1]):
            have.add(_full(first[1] or first[2], m[2] or m[3]))
    spelled = expanded(text)
    sized: dict[str, set[str]] = {}
    for digits, full, _ in _sizes(as_digits(text)):
        sized.setdefault(digits, set()).add(full)
    # a number passes as written (with every size the text gives it), or with every mention of it spelled out
    return [n for n in nums_in(text, fig)
            if not (n in have and sized.get(n, set()) <= have)
            and not (n in spelled and all(m & have for m in spelled[n]))]


# Digits with letters on both sides are spelling, not a quantity: the group "n0n". Magnitude endings are left
# out so that money run into its currency ("US5m", "A2bn") still has to be in the quote.
_IN_WORD = re.compile(r"\b[A-Za-z]+\d+(?!(?:k|m|b|mn|bn|tn)\b)[A-Za-z]+\b", re.ASCII)


def name_numbers(text: str, article: str) -> set[str]:
    """Digits that are part of a name ("Xiaomi 18 Pro Max", "n0n") which the article itself spells that way."""
    return {n for rx in (_NAME_NUM, _IN_WORD) for m in rx.finditer(text) if m[0] in article for n in nums_in(m[0])}


CUE_NEAR = re.compile(r"\b(said|says|say|claim(?:ed|ing|s)?|told|alleg(?:ed|es))\b", re.I | re.ASCII)
CUE_SENT = re.compile(r"\baccording to\b", re.I | re.ASCII)

# Where a sentence may end: a line break, or end marks (with any closing quotes or brackets, which stay with
# the sentence) followed by space or the end. So "$1.5", "nvidia.com" and the first dot of "U.S." never do.
_END = re.compile(r"\n|[.!?]+[\"'”’)\]]*(?!\S)")
_NEXT = re.compile(r"[^\S\n]*[\"'“‘(\[]*([\w'’-]*)")  # the next word on the same line, past opening marks
_BEFORE = re.compile(r"(?<![\w.])(?:[A-Za-z]{1,2}\.)*[A-Za-z]+$")  # the word a full stop is attached to
# Never the end of a sentence: what follows is the name or thing they introduce. Single capitals are initials.
_TITLES = frozenset("Mr Mrs Ms Mx Dr Prof Sen Sens Rep Reps Gov Govs Lt Col Sgt Capt Cpl Pvt Maj Gen Adm Cmdr Rev "
                    "Fr Pres Supt Det Insp Atty Hon Amb Sec Mt Ft vs e.g i.e".split())
# May or may not end one ("in the U.S. The talks" / "the U.S. Senate"), as may any dotted run like "U.S" or
# "p.m": an end only before a word that commonly opens a sentence. When unsure the text stays together, which
# shows more of the source rather than a fragment of it.
_ABBR = frozenset("Inc Corp Co Ltd Bhd Sdn Pte Jr Sr St Ave Blvd Rd No Jan Feb Mar Apr Jun Jul Aug Sep Sept Oct "
                  "Nov Dec Ala Ariz Ark Calif Colo Conn Del Fla Ga Ill Ind Kan Ky La Md Mich Minn Mo Mont Neb Nev "
                  "Okla Pa Tenn Va Wis etc approx Reg".split())  # "(Reg. $99)" in price lists
_DOTTED = re.compile(r"(?:[A-Za-z]{1,2}\.)+[A-Za-z]{1,2}")
_OPENERS = frozenset("A After Also An And As At Before Both But By Each Earlier For From He Her Here His How However "
                     "I If In It Its Last Later Many Meanwhile Most My No Not Now On One Or Our She Since So Some "
                     "Still That The Their Then There These They This Those Today Two We What When Where While Who "
                     "Why With Yesterday Yet You".split())


def _ends_sentence(T: str, m: re.Match) -> bool:
    if m[0] == "\n":
        return True
    nxt = _NEXT.match(T, m.end())[1]
    if nxt and nxt == nxt.lower() and nxt[0].isalpha():
        return False  # "...in... and then", "“Is it safe?” he asked"; "iPhone" has a capital and can open one
    if T[T.find(".", m.start()):m.end()] != ".":
        return True  # not a bare full stop: "?", "!", "...", or a stop inside closing marks
    word = _BEFORE.search(T, max(0, m.start() - 20), m.start())
    w = word[0] if word else ""
    initial = len(w) == 1 and w.isupper() and T[max(0, word.start() - 1):word.start()] not in ("-", "/")
    if w in _TITLES or initial:  # "Chick-fil-A." and "CP/M." end like any word
        return False
    if w in _ABBR or _DOTTED.fullmatch(w):
        after = T[m.end():].lstrip(" \t")
        return not after or after[0] == "\n" or nxt in _OPENERS
    return True


_SENTENCE_ENDS = BoundedCache(max_entries=512, max_weight=2_000_000)


def _sentence_span(T: str, i: int, j: int) -> tuple[int, int]:
    """Start and end of the sentence (or sentences) holding T[i:j]."""
    ends = _SENTENCE_ENDS.get(T)
    if ends is None:
        ends = array("I", (m.end() for m in _END.finditer(T) if _ends_sentence(T, m)))
        _SENTENCE_ENDS.put(T, ends, weight=len(T) + ends.itemsize * len(ends))
    before = bisect_right(ends, i)
    after = bisect_left(ends, j, lo=before)
    return (ends[before - 1] if before else 0, ends[after] if after < len(ends) else len(T))


_QUOTE_MAX = 600  # longest shown line a quotation may be widened to


def _open_quotes(s: str) -> int:
    """How many quotations a piece of text leaves open (+) or closes without opening (-). A straight mark can't
    say which it is, so it counts only where the text starts or ends with the one left over."""
    curly = s.count("“") - s.count("”")
    if curly or "“" in s or "”" in s or s.count('"') % 2 == 0:
        return curly
    return 1 if s.startswith('"') else -1 if s.endswith('"') else 0


def _paired(s: str) -> bool:
    """Whether every quotation mark in the text has its partner, in order: counting alone would accept the end of
    one quotation and the start of the next."""
    depth = 0
    for ch in s:
        depth += (ch == "“") - (ch == "”")
        if depth < 0:
            return False
    return not depth and s.count('"') % 2 == 0


_MARK_RX = {m: re.compile(f"[{m}]") for m in ('”"', "”", "“")}


def _whole_quotation(T: str, a: int, b: int) -> tuple[int, int]:
    """A sentence from inside a longer quotation, widened to the sentences that hold the whole quotation, so the
    reader sees where it starts and ends and often who is speaking. Only within one paragraph and only up to
    `_QUOTE_MAX` characters: otherwise the sentence is left as it is. It only ever adds source text."""
    seg = T[a:b].strip()
    left = _open_quotes(seg)
    if not left:
        return a, b
    start = T.rfind("\n", 0, a) + 1
    end = T.find("\n", max(a, b - 1))
    end = len(T) if end < 0 else end
    marks = "”\"" if "“" not in seg and "”" not in seg else ("”" if left > 0 else "“")
    found = ([m.start() for m in _MARK_RX[marks].finditer(T[:end]) if m.start() >= b] if left > 0
             else [m.start() for m in _MARK_RX[marks].finditer(T[:a]) if m.start() >= start][::-1])
    if not found:
        return a, b
    x, y = _sentence_span(T, min(a, found[0]), max(b - 1, found[0] + 1))
    wide = T[x:y].strip()
    # it must also start outside any quotation, which only the text before it in the paragraph can show
    whole = len(wide) <= _QUOTE_MAX and "\n" not in wide and _paired(wide) and _paired(T[start:x])
    return (x, y) if whole else (a, b)


def around(arts: Sequence[Art], q: dict) -> dict | None:
    """The sentence containing the quote and a window around it, or None if the quote isn't there."""
    quote = _fold(q["t"])[0]
    for T in _quote_texts(arts, q):
        Tf, idx = _fold(T)
        if (span := _locate(Tf, quote)) is not None:
            i = idx[span[0]]
            j = idx[span[1] - 1] + 1
            a, b = _sentence_span(T, i, j)
            return {"sentence": js_trim(T[a:b]), "near": T[max(a, i - 60):min(b, j + 40)]}
    return None


def source_line(arts: Sequence[Art], q: dict) -> dict | None:
    """The whole sentence(s) holding a quote, as an exact slice of one headline or body from that outlet:
    {a: article id, f: "title" | "text", s, e, t}. Searched in the order the support check reads them. None
    when no single headline or body holds the quote: the display never joins two pieces of text."""
    qf = _fold(q["t"])[0]
    for art in placement_order(arts):
        if art.feed != q["o"] or (q.get("a") is not None and art.id != q["a"]):
            continue
        for part in ("title", "text"):
            T = getattr(art, part) or ""
            Tf, idx = _fold(T)
            span = _locate(Tf, qf)
            if span is None:
                continue
            a, b = _whole_quotation(T, *_sentence_span(T, idx[span[0]], idx[span[1] - 1] + 1))
            line = js_trim(T[a:b])
            s = a + T[a:b].find(line)
            return {"a": art.id, "f": part, "s": s, "e": s + len(line), "t": line}
    return None


def line_ok(arts: Sequence[Art], line: dict) -> bool:
    """Is this stored line still, word for word, whole sentence(s) of an article from the outlet it names, and
    does it hold its quote? The stored offsets are tried first. An edit elsewhere in the article moves an
    unchanged sentence, so they are then updated; a sentence that was changed or extended fails."""
    art = next((x for x in arts if x.id == line["a"] and x.feed == line["o"]), None)
    if art is None or line["f"] not in ("title", "text") or not line["t"]:
        return False
    T, t = getattr(art, line["f"]) or "", line["t"]
    starts = [line["s"]]
    k = T.find(t)
    while k >= 0:
        starts.append(k)
        k = T.find(t, k + 1)
    for s in starts:
        e = s + len(t)
        if s >= 0 and T[s:e] == t and js_trim(T[slice(*_sentence_span(T, s, e))]) == t:
            line["s"], line["e"] = s, e
            return _locate(_fold(t)[0], _fold(line["q"])[0]) is not None
    return False


def _link_headline(sentence: str) -> bool:
    """A line of five or more words all in capitals: a link to another article, or a banner, set inside the text."""
    return sentence == sentence.upper() and sum(any(c.isalpha() for c in w) for w in sentence.split()) >= 5


def _has_content(row: dict) -> bool:
    """A one-outlet row is shown as its source sentence, so it needs one that does more than introduce a list."""
    return not all(x["t"].rstrip().endswith(":") for x in row["lines"])  # all() of no lines is true


def _one_per_sentence(group: list[dict]) -> list[dict]:
    """Rows of one group that show the same sentence of the same outlet, or part of it, become one row with the
    whole sentence: shown in source words, they differ at most in a claim's speaker, so the row names every
    speaker confirmed for it."""
    groups: dict[tuple[str, str], list[dict]] = {}
    for row in group:
        longest = max((x["lines"][0] for x in group if related.holds(x["lines"][0], row["lines"][0])),
                      key=lambda line: len(line["t"]))
        groups.setdefault(related.seen_as(longest), []).append(row)
    out = []
    for k, rows in groups.items():
        base = next(r for r in rows if related.seen_as(r["lines"][0]) == k)
        names = dict.fromkeys(r["who"] for r in rows if r.get("who"))
        # "Ruiz" beside "Ana Ruiz" is one person
        base["who"] = " · ".join(n for n in names if not any(n != m and n in m for m in names)) or None
        if len({r.get("kind") for r in rows}) > 1:
            base["kind"] = "attributed"
        moved = next((r for r in rows if r.get("moved")), None)
        if moved and not base.get("moved"):  # the support check's panel lists the moved sentence
            base.update({key: moved[key] for key in ("moved", "sentence", "t")})
        out.append(base)
    return out


def _mark_repeats(groups: dict[str, list[dict]]) -> None:
    """`again` on each line, going through the groups in reading order: False, or the name of the group where an
    earlier row already shows that outlet's sentence."""
    first: dict[tuple[str, str], str] = {}
    for name, rows in groups.items():
        for row in rows:
            for x in row["lines"]:
                x["again"] = first.get(related.seen_as(x), False)
            for x in row["lines"]:
                first.setdefault(related.seen_as(x), name)


def _weekdays(text: str) -> set[str]:
    return {day.lower() for day in _DAY.findall(text)}


def check_lines(f: dict, arts: Sequence[Art], *, require_check: bool = False, verify_rows: bool = True) -> dict:
    """Re-check a pipeline result before it is shown. It adds no text and puts no two outlets' sentences together
    that the pipeline didn't. A source line that fails is cut; a line that is little more than a price, or has
    no specific point in common with the rest of its match (related.py), leaves it. A saved match also loses a line
    whose source sentence contradicts the model's weekday, as new matches do. A match left with one outlet
    becomes that outlet's individual voice, as does each line of a "figures differ" card, which an older saved
    result may still hold. A line all in capitals is a link headline, not the article, and is never shown.
    Matched rows showing the same sentence are combined when that is safe. Then the group check's saved verdict
    (groupcheck.py) keeps only lines it approved together; with `require_check`, a result it has not checked
    shows no match (the page passes it; the check itself needs the matches as they were before it).
    Individual voices and claims are shown
    as their source sentences: a row goes if it has none or the sentence only introduces a list, and rows on one
    sentence become one. A claim's speaker is named only if its sentence shows them speaking and nobody else beside them; where the model
    gave no such name, one the sentence names outright is used. Sentences already
    shown are marked. A legacy line pointing to the wrong article is recovered from the article the model read.
    If that changes its sentence, it stays matched only where the group check has approved the new one.
    Mutates and returns `f`."""
    f["sourced"] = True
    voices: list[dict] = []
    relocated: dict[tuple, dict] = {}
    for d in f.get("dropped", []):  # saved before 2026-12-02: say which word a "joined" quote left out
        if d.get("joined") and "left_out" not in d and d.get("q"):
            gaps = quote_gaps(placement_order(arts), d["q"])
            if gaps is not None and (skipped := left_out(gaps)) is not None:
                d["left_out"] = skipped

    def citation(x: dict) -> tuple:
        return x["o"], x["a"], x["f"], x["t"]

    def good(row: dict) -> list[dict]:
        kept = []
        for x in row.get("lines", []):
            read = x.pop("_read_article", x["a"])
            old_citation = citation(x) if read != x["a"] else None
            old_text = x["t"]
            if old_citation is not None:
                exact = source_line(arts, {"o": x["o"], "a": read, "t": x["q"]})
                if exact is None:
                    continue
                x.update(exact)
            if not line_ok(arts, x) or _link_headline(x["t"]):
                continue
            if old_citation is not None and x["t"] == old_text:
                relocated[old_citation] = x
            kept.append(x)
        return kept

    def voice(row: dict) -> None:
        if check_row(row, "unique", placement_order(arts))[0] == "ok":
            voices.append(row)

    def alone(x: dict) -> dict:
        return {"t": x["said"], "o": [x["o"]], "q": {"o": x["o"], "t": x["q"], "a": x["a"]}, "lines": [x]}

    for key in ("unique", "claims"):
        for row in f.get(key, []):
            row["lines"] = good(row)
    score = related.scorer(arts)
    claims = []
    for row in filter(_has_content, f.get("claims", [])):
        who = row.get("who") or ""
        if not any(says(who, x["t"]) and not other_speaker(who, x["t"]) for x in row["lines"]):
            found = {named_speaker(x["t"], stored_text(arts, x["o"])) for x in row["lines"]} - {None}
            row["who"] = found.pop() if len(found) == 1 else None
        claims.append(row)
    f["claims"] = _one_per_sentence(claims)
    f["moved"] = sum(bool(r.get("moved")) for r in f["claims"])
    shared = []
    for row in f.get("shared", []):
        candidates = []
        for x in good(row):
            written, source = _weekdays(x.get("said", "")), _weekdays(x["t"])
            if related.names_nothing(x["t"]) or (written and source and written.isdisjoint(source)):
                voice(alone(x))
            else:
                candidates.append(x)
        lines, apart = related.split(candidates, score)
        for x in apart:
            voice(alone(x))
        outlets = {x["o"] for x in lines}
        if len(outlets) >= 2:
            shared.append({**row, "o": [o for o in row["o"] if o in outlets], "lines": lines})
        elif lines:
            voice(alone(lines[0]))
        else:  # nothing to show as source text: at most the quoted outlet's own sentence
            voice({"t": row["t"], "o": [row["q"]["o"]], "q": row["q"], "lines": []})
    for card in f.pop("numbers", []):
        for x in (x for value in card["vals"] for x in good(value)):
            voice(alone(x))
    f["shared"] = related.combine(shared)
    if require_check or "group_check" in f:
        f["shared"], apart = groupcheck.approve(f["shared"], f.get("group_check"))
        for x in apart:
            voice(alone(x))
    f["unique"] = _one_per_sentence(list(filter(_has_content, [*f.get("unique", []), *voices])))
    _mark_repeats({"matched": f["shared"], "voices": f["unique"], "claims": f["claims"]})
    if relocated:
        for x in (f.get("summary") or {}).get("lines", []):
            if exact := relocated.get(citation(x)):
                x.update({k: exact[k] for k in ("a", "f", "s", "e")})
    if verify_rows:
        for row in f["unique"]:
            row["ok"] = verify_quote(arts, row["q"])
    return f


# One sentence quoted in two parts: `“A,” the report says, “b`. A model often copies it as one quotation, "A, b",
# dropping the speaker words without marking the gap. Only this exact shape is allowed for: one comma beside the
# first closing mark, speaker words with no other punctuation, a comma, and a second part that carries on in
# lower case. A full stop, a second comma or a capital there means it may be another sentence or speaker.
_BREAK = re.compile(r"""(?P<c1>,)?["”](?P<c2>,)?[^\S\n]+(?P<narr>[^.!?;:,"“”\n]{1,80}),[^\S\n]+["“](?=[a-z])""")
_SAYS = (r"(?:says|said|writes|wrote|adds|added|notes|noted|states|stated|argues|argued|explains|explained|"
         r"continues|continued)")
_SPEAKER = re.compile(rf"(?:{_SAYS} (?P<after>.+)|(?P<before>.+?) {_SAYS})")
_NOT_SAID = re.compile(r"\b(?:not|never|no|nobody|neither|nor|none)\b|n[’']t\b", re.I)
# The speaker words must be a bare name or description. Anything more can hide a second speaker
# ("said the aide of what Ruiz called"), change the meaning ("falsely states") or spoil the label ("Ruiz also").
# Lower case only, so names like Kelly or May pass.
_MORE = re.compile(r"\b(?:[a-z]+(?:ly|ing|ed)|also|later|then|again|further|once|even|still|just|first|has|have|had|"
                   r"will|would|could|may|might|can|should|today|yesterday|tonight|on|in|at|to|last|next|ago|about|"
                   r"when|while|as|who|whom|which|what|how|but|and|or|if|after|before|during)\b")
_MAX_NAMED_FIRST = 6  # "a person familiar with the matter said"
_MAX_VERB_FIRST = 4   # "said Mayor Ana Ruiz": after the verb, more words are more often a new clause


def _speaker_words(narr: str) -> str | None:
    """The speaker, copied from `narr`, when it is nothing but "X said" or "said X"; else None."""
    m = _SPEAKER.fullmatch(" ".join(narr.split()))
    if not m or _NOT_SAID.search(narr):
        return None
    who = m["after"] or m["before"]
    if len(who.split()) > (_MAX_VERB_FIRST if m["after"] else _MAX_NAMED_FIRST) or _MORE.search(who):
        return None
    return None if re.search(rf"\b{_SAYS}\b", who) else who  # two speaking verbs: more than one speaker


def split_quote(arts: Sequence[Art], q: dict) -> tuple[str, str] | None:
    """(the whole source sentence, who is speaking) when the quote is both parts of one split quotation joined
    up, else None. The speaker is "Unnamed source" unless the speaker words hold a name."""
    qf = _fold(q["t"])[0]
    if "..." in qf:  # a marked gap is judged by `_locate`'s own limits
        return None
    T = stored_text(arts, q["o"], q.get("a"))
    for m in _BREAK.finditer(T):
        who = _speaker_words(m["narr"])
        if who is None or bool(m["c1"]) == bool(m["c2"]):
            continue
        comma = m.start("c1") if m["c1"] else m.start("c2")
        for drop in ((), (comma,)):  # the first part's comma is punctuation: the model may keep it or not
            keep = [k for k in range(len(T)) if not (m.start("narr") <= k < m.end()) and k not in drop]
            Tf, idx = _fold("".join(T[k] for k in keep))
            span = _locate(Tf, qf)
            if span is None:
                continue
            i, j = keep[idx[span[0]]], keep[idx[span[1] - 1]] + 1
            if not (i < m.start() and j > m.end()):  # it must take words from both sides of the break
                continue
            if any(i < e.end() < j and _ends_sentence(T, e) for e in _END.finditer(T)):
                continue
            a, b = _sentence_span(T, i, j)
            sentence = js_trim(T[a:b])
            if len(sentence) <= _SENT_MAX and "\n" not in sentence:
                named = any(w[:1].isupper() and w not in _PRONOUN_SUBJECTS for w in who.split())
                return sentence, who if named else "Unnamed source"
    return None


_PRONOUN_SUBJECTS = frozenset("He She They It I We You".split())
_PIECES = 3  # most separate parts a rejected quote may be built from and still be called "joined"


def _whole_piece_at(text: str, piece: str, start: int) -> int:
    at = text.find(piece, start)
    while at >= 0:
        end = at + len(piece)
        before = text[at - 1] if at else ""
        after = text[end:end + 1]
        if not (before.isalnum() or before == "_" or after.isalnum() or after == "_"):
            return at
        at = text.find(piece, at + 1)
    return -1


def quote_gaps(arts: Sequence[Art], q: dict) -> list[str] | None:
    """If a quote that failed is made only of words copied from the outlet's article, in order, in a few separate
    parts: what the article has between those parts, as written there. Else None. Used to word the reason it was
    dropped; it changes no verdict."""
    T = stored_text(arts, q["o"], q.get("a"))
    Tf, idx = _fold(T)
    words = _fold(q["t"])[0].replace("...", " ").split()
    pos = parts = i = 0
    gaps: list[str] = []
    while i < len(words) and parts < _PIECES:
        for j in range(len(words), i, -1):
            piece = " ".join(words[i:j]).strip(_EDGE + "[]-")
            hit = _whole_piece_at(Tf, piece, pos) if len(piece) >= _MIN_PIECE else -1
            if hit >= 0:
                if parts:
                    gaps.append(T[idx[pos]:idx[hit]].strip() if hit < len(idx) else "")
                pos, parts, i = hit + len(piece), parts + 1, j
                break
        else:
            if words[i].strip(_EDGE + "[]-"):
                return None
            i += 1  # a stray dash or mark between parts
    return gaps if i == len(words) and parts > 0 else None


def joined(arts: Sequence[Art], q: dict) -> bool:
    return quote_gaps(arts, q) is not None


_LEFT_OUT_WORDS = 3  # a gap of up to this many words inside one sentence: the quote left words out, it joined nothing


def left_out(gaps: list[str]) -> str | None:
    """The words a quote skipped, when it is one passage with a word or two missing (not two passages joined)."""
    if len(gaps) != 1 or re.search(r"[.!?]\s|\n", gaps[0] + " "):
        return None
    return gaps[0] if len(gaps[0].split()) <= _LEFT_OUT_WORDS else None


_NAME = r"[A-Z][\w.’'-]*"
_SPK_ACC = re.compile(rf"according to ((?:{_NAME}{JS_S}?){{1,5}})", re.ASCII)
_SPK_SAID = re.compile(rf"((?:{_NAME}{JS_S}){{1,5}})(?:said|says|told)\b", re.ASCII)


def speaker(sent: str) -> str:
    m = _SPK_ACC.search(sent) or _SPK_SAID.search(sent)
    return re.sub(r"[.,]$", "", js_trim(m.group(1))) if m else "Unnamed source"


_VERBS = ("said|says|told|tells|wrote|writes|added|adds|announced|announces|confirmed|confirms|stated|states|argued|"
          "argues|claimed|claims|explained|explains|noted|notes|warned|warns|alleged|alleges|reported|reports|report|"
          "denied|denies|insisted|insists|recalled|recalls|revealed|reveals|clarified|clarifies|urged|urges|accused|"
          "accuses|called|calls|characterized|admitted|acknowledged|expressed|disclosed|responded|replied|concluded|"
          "stressed|cautioned|testified")
_VERBS_BEFORE = "said|says|wrote|writes|added|adds|explained|explains|noted|argued|stated"  # "told X": X is the listener
# A name right after one of these is usually part of someone else's description: "Netanyahu of Israel said".
_NOT_THE_SUBJECT = frozenset("of with to for from about on at against by than like in or not".split())
_HONORIFICS = frozenset("Mr. Mrs. Ms. Dr. Sen. Rep. Gov. Cmdr. Col. Gen. Judge President Senator Governor Cardinal Pope".split())
_ASIDE = r"(?:\s*\([^)]{1,30}\))?(?:\s*,[^;\"“”]{1,90}?,)?"  # "(D-Mich.)", ", the county engineer,"
_ADVERBS = r"(?:(?:has|have|had|also|later|then|previously|reportedly|further)\s+){0,2}"


def _surname(who: str) -> str | None:
    """The last name of a person given in full, as later sentences use it: "Todd Blanche" -> "Blanche"."""
    words = who.split()
    if len(words) < 2 or not (words[-1][:1].isupper() and words[-2][:1].isupper() and len(words[-1]) > 2):
        return None
    return words[-1]


def _heads_phrase(before: list[str], who: str, surname_only: bool) -> bool:
    """Whether a name found after these words can be the subject of the verb that follows it."""
    if not before:
        return True
    last = before[-1]
    if last.lower() in _NOT_THE_SUBJECT:
        return False
    if last == "and" and len(before) > 1 and before[-2][:1].isupper():
        return False  # "Roskosmos and NASA said": half of the speakers
    # a surname after someone else's first name is someone else: "Meghan Markle said"
    return not (surname_only and last[:1].isupper() and last[-1] not in ",.:;\"”)" and last not in who.split()
                and last not in _HONORIFICS)


@lru_cache(maxsize=1024)
def _says_rx(form: str) -> tuple[re.Pattern, re.Pattern, re.Pattern]:
    """The three patterns `says` uses for one name, compiled once: the same names recur in every story."""
    name = r"(?<![\w'-])(?i:" + re.escape(form) + r")(?![\w'-])"
    ends = r"(?=\s*(?:[,.;:)\"”—–]|$|who\b|on\b|in\b))"  # the name ends the phrase: not "according to Russian data"
    return (re.compile(name + _ASIDE + r"\s*,?\s*" + _ADVERBS + rf"(?:{_VERBS})\b"),
            re.compile(rf"\b(?:{_VERBS_BEFORE})\s+(?:the\s+)?{name}{ends}"),
            re.compile(rf"\b[Aa]ccording to\s+(?:the\s+)?{name}{ends}"))


def says(who: str, text: str, *, allow_surname: bool = True) -> bool:
    """Does this sentence itself show `who` as the speaker? Only three shapes count: "WHO (aside) said",
    "said WHO" and "according to WHO", with the name whole, or a person's surname. A pattern or a model can pick
    a name that is only mentioned, or half a name; when unsure, the answer is no."""
    who = " ".join(who.split()).replace("’", "'")
    if not who or who == "Unnamed source":
        return False
    t = " ".join(text.split()).replace("’", "'")
    for form in filter(None, (who, _surname(who) if allow_surname else None)):
        said, before, according = _says_rx(form)
        for m in said.finditer(t):
            if _heads_phrase(t[:m.start()].split(), who, form != who):
                return True
        if before.search(t) or according.search(t):
            return True
    return False


# Verbs that put words in a mouth. "reported" is left out: a trailing "the AP reported" passes someone else's
# account on, and is not a second speaker.
_SAID = re.compile(r"\b(?:said|says|told|confirmed|confirms|stated|states|wrote|writes|noted|notes|added|adds|argued|"
                   r"argues|warned|warns|claimed|claims|insisted|insists|explained|explains|announced|announces|"
                   r"denied|denies|[Aa]ccording to)(?![\w-])")
_NEW_CLAUSE = re.compile(r";|\b(?:but|while|whereas|although|though)\b", re.I)  # a new subject may follow
_SAME_SPEAKER = re.compile(r"(?:\b(?:he|she|they|it)(?:\s+(?:also|later|then|has|have))?|"
                           r"(?:\band|,)(?:\s+(?:also|then|later))?)\s*$", re.I)


def _outside_quotes(t: str) -> str:
    """The sentence without what is inside quotation marks: those words are the speaker's, not the article's."""
    t = re.sub(r"“[^“”]*”|\"[^\"]*\"", " ", t)
    return re.sub(r"“[^“”]*$|^[^“”]*”", " ", t)


@lru_cache(maxsize=512)
def _mine_rx(n: str) -> re.Pattern:
    return re.compile(rf"(?<![\w-]){re.escape(n)}(?![\w-])")


@lru_cache(maxsize=512)
def _lead_rx(n: str) -> re.Pattern:
    # right after the verb ("said Mayor X"), not merely further on ("Y said, while Moscow said")
    return re.compile(rf"\s*(?:the\s+)?{re.escape(n)}(?![\w-])")


def other_speaker(who: str, text: str) -> bool:
    """Whether the sentence also has someone else speaking, so that one name over it would give them all of it:
    "..., Mayor Klitschko said, while Moscow said ...". A pronoun, or "and added", carries the same speaker on."""
    t = " ".join(_outside_quotes(text).split()).replace("’", "'")
    who = " ".join(who.split()).replace("’", "'")
    names = [n.lower() for n in (who, _surname(who), re.sub(r"^(?:the|an?) ", "", who, flags=re.I)) if n]
    mine = [_mine_rx(n) for n in names]
    leads = [_lead_rx(n) for n in names]
    last = 0
    for m in _SAID.finditer(t):
        clause = _NEW_CLAUSE.split(t[last:m.start()])[-1].rstrip()  # where this verb's own subject is
        last = m.end()
        after = t[m.end():].lower()
        if m[0].lower() == "according to":
            if not any(rx.match(after) for rx in leads):
                return True
        elif not (any(rx.search(clause.lower()) for rx in mine) or _SAME_SPEAKER.search(clause)
                  or any(rx.match(after) for rx in leads)):
            return True
    return False


_CAP = r"(?:[A-Z][\w.'&-]*|\d+[A-Z][\w-]+)"
_PROPER = rf"{_CAP}(?:\s+(?:(?:of|for)\s+(?:the\s+)?)?{_CAP})*"
_ACRONYM = r"(?:\s+\([A-Z]{2,8}\))?"
# Where a sentence itself names its speaker. Each shape needs the whole name next to the speaking words.
_NAMED = [re.compile(x) for x in (
    # according to the Justice Department.
    rf"\b[Aa]ccording to (?:[Tt]he )?({_PROPER}){_ACRONYM}(?=\s*(?:[,.;:)—–]|$))",
    # ..., the U.S. Coast Guard said.
    rf",\s+(?:the )?({_PROPER}){_ACRONYM}\s+(?:said|says|confirmed)(?=\s*(?:\.(?:\s|$)|$))",
    # "...," said Assistant Attorney General Tysen A. Duva
    rf"[,.?!][”\"]\s+(?:said|says)\s+(?:the )?({_PROPER})",
    # The Norfolk Constabulary confirmed ...
    rf"^(?:(?:The|A|An) )?({_PROPER}){_ACRONYM}\s+(?:(?:has|have|also|later) )?(?:said|says|told|confirmed)\b",
)]
# Capitalised only because they start a sentence, or too general to say who: never a name by themselves
_NOT_A_NAME = frozenset(
    "A An And As At Before After But By Earlier For From He Her His However I In It Its Later Meanwhile On One "
    "She So Some That The Their Then There These They This Those We What When While Who Speaking Also Now "
    "Today Yesterday Monday Tuesday Wednesday Thursday Friday Saturday Sunday January February March April May "
    "June July August September October November December Officials Official Police Authorities Prosecutors "
    "Reports Sources Witnesses Residents Experts Analysts Critics Researchers Host President Mayor Governor "
    "Judge Secretary Chairman Minister Spokesperson Spokesman Spokeswoman Company Agency".split())


@lru_cache(maxsize=1024)
def _proper_rx(word: str) -> tuple[re.Pattern, re.Pattern]:
    return (re.compile(rf"[a-z,;] {re.escape(word)}\b"),
            re.compile(rf"\b{re.escape(word.lower())}\b"))


def _proper_noun(word: str, article: str) -> bool:
    """A one-word name: an acronym, or a word the article also capitalises in mid-sentence and never writes in
    lower case. A first word alone proves nothing ("Neighbors said")."""
    if len(word) > 1 and word.isupper():
        return True
    capitalised, lower = _proper_rx(word)
    return bool(capitalised.search(article)) and not lower.search(article)


def named_speaker(text: str, article: str) -> str | None:
    """The one speaker a sentence names outright, copied from it, or None: no name, only a general word
    ("officials", "the company"), two different names, or another speaker beside it."""
    t = " ".join(text.split()).replace("’", "'")
    found: list[str] = []
    for rx in _NAMED:
        for m in rx.finditer(t):
            who = m[1].rstrip(".,'") if not re.search(r"\b[A-Z]\.$", m[1]) else m[1]
            words = who.split()
            before = t[:m.start(1)].split()
            if (words[0] in _NOT_A_NAME or (len(words) == 1 and not _proper_noun(who, article))
                    or (before and before[-1].lower() in ("of", "and", "with"))):
                continue
            found.append(who)
    names = [n for n in dict.fromkeys(found) if not any(n != m and n in m for m in found)]
    if len(names) != 1 or other_speaker(names[0], text):
        return None
    start = " ".join(text.split()).replace("’", "'").find(names[0])
    return " ".join(text.split())[start:start + len(names[0])]  # in the source's own marks


def check_row(r: dict, kind: str, arts: Sequence[Art]) -> tuple[str, dict]:
    """The three checks for one proposed row. `arts` must be in placement order.

    kind: shared | unique | claim | fig. Returns (verdict, info):
      ("ok", {})                                  quote found, numbers match, attribution kept
      ("moved", {"who", "sentence"})              stated flatly but attributed in the source
      ("dropped", {why: missing, joined?, left_out?})  quote not in the stored text as written; `joined`: its words
                                                  are, in separate parts; `left_out`: the word or two it skipped
      ("dropped", {why: numbers, miss, have})     the fact has numbers its quote does not
    """
    text = r.get("t") or r.get("v")
    ctx = around(arts, r["q"])
    split = None
    if ctx is None:
        # A split quotation read as one. Facts and claims only: a figure would lose its attribution.
        split = split_quote(arts, r["q"]) if kind != "fig" else None
        if split is None:
            info = {"why": "missing", "closest": "", "sim": 0}
            gaps = quote_gaps(arts, r["q"])
            if gaps is None:
                return "dropped", info
            skipped = left_out(gaps)
            return "dropped", {**info, "joined": True, **({"left_out": skipped} if skipped is not None else {})}
        r["q"] = {**r["q"], "t": split[0]}  # the evidence is the source's own sentence, speaker words and all
        ctx = {"sentence": split[0], "near": split[0]}
    have = nums_in(r["q"]["t"], kind == "fig")
    names = name_numbers(text, stored_text(arts, r["q"]["o"], r["q"].get("a")))
    miss = [n for n in _lacking(text, r["q"]["t"], kind == "fig") if n not in names]
    if miss and len(ctx["sentence"]) <= _SENT_MAX:
        # The quote is verbatim but stops short of the number (models cut a clause where it feels complete).
        # If the source sentence it sits in carries every missing number, that sentence is the evidence.
        if not set(miss) & set(_lacking(text, ctx["sentence"], kind == "fig")):
            r["q"] = {**r["q"], "t": ctx["sentence"]}
            ctx["near"] = ctx["sentence"]  # all of it is the quote now, so a "said" anywhere in it counts
            miss = []
    if "1" in miss and _one_is_a(text, r["q"]["t"]):
        miss.remove("1")
    if miss:
        return "dropped", {"why": "numbers", "miss": miss, "have": have}
    if split and kind != "claim":  # always attributed, so it can never be matched across outlets as a fact
        return "moved", {"who": split[1], "sentence": split[0]}
    if (kind in ("shared", "unique") and not CUE_NEAR.search(text) and not CUE_SENT.search(text)
            and (CUE_NEAR.search(ctx["near"]) or CUE_SENT.search(ctx["sentence"]))):
        return "moved", {"who": speaker(ctx["sentence"]), "sentence": ctx["sentence"]}
    return "ok", {}


def day_clash(r: dict, arts: Sequence[Art]) -> bool:
    """Whether a row's wording names a weekday and its quoted source sentence names only other ones: the model
    put the quote under another day's event. The quote is still the outlet's own words, so the row is shown, but
    it is never matched with another outlet's."""
    said = _weekdays(r["t"])
    ctx = around(arts, r["q"]) if said else None
    there = _weekdays(ctx["sentence"]) if ctx else set()
    return bool(there) and said.isdisjoint(there)


def support_check(facts: dict[str, Any], arts: Sequence[Art]) -> dict[str, Any]:
    """Run the gate once over a story's facts (idempotent via `checked`). Mutates and returns `facts`."""
    f = facts
    if not f or f.get("checked"):
        return f
    arts = placement_order(arts)
    f["checked"] = True
    f["moved"] = 0
    f["dropped"] = [{"why": "missing", **d} for d in f.get("dropped", [])]
    f.setdefault("claims", [])

    def keep(r: dict, kind: str) -> bool:
        verdict, info = check_row(r, kind, arts)
        if verdict == "dropped":
            text = r.get("t") or r.get("v")
            f["dropped"].append({"t": text, "o": r["q"]["o"], "q": r["q"], **info})
            return False
        if verdict == "moved":
            f["claims"].append({"who": info["who"], "t": r.get("t") or r.get("v"), "kind": "attributed", "o": r["o"],
                                "q": r["q"], "moved": kind, "sentence": info["sentence"]})
            f["moved"] += 1
            return False
        return True

    f["shared"] = [r for r in f.get("shared", []) if keep(r, "shared")]
    f["unique"] = [r for r in f.get("unique", []) if keep(r, "unique")]
    f["claims"] = [r for r in f["claims"] if r.get("moved") or keep(r, "claim")]
    if "numbers" in f:  # the demo data's figure groups: checked like the rest
        for n in f["numbers"]:
            n["vals"] = [v for v in n["vals"] if keep(v, "fig")]
        f["numbers"] = [n for n in f["numbers"] if len(n["vals"]) >= 2]
    return f


def fact_rows(f: dict) -> list[dict]:
    return [*f["shared"], *f["unique"], *f["claims"], *(v for n in f.get("numbers", []) for v in n["vals"])]


def fact_stats(f: dict | None, arts: Sequence[Art], shown: bool, gate: str = "normalized",
               *, prechecked: bool = False) -> dict:
    """demo factStats: quote-source pairs verified, dropped and moved for a story whose facts are shown.

    `prechecked` says `annotate_ok` has just marked every row, so its verdict is reused instead of checking
    the same quotes a second time."""
    if not shown or not f:
        return {"ok": 0, "bad": 0, "moved": 0, "n": 0}
    arts = placement_order(arts)
    rows = fact_rows(f)
    ok = sum(len(r["o"]) for r in rows if r.get("ok")) if prechecked else \
        sum(len(r["o"]) for r in rows if verify_quote(arts, r["q"], gate))
    return {"ok": ok, "bad": len(f["dropped"]), "moved": f.get("moved", 0), "n": len(rows)}


def annotate_ok(f: dict, arts: Sequence[Art], gate: str = "normalized",
                verify: Callable[[Sequence[Art], dict, str], bool] = verify_quote) -> dict:
    """Mark every remaining row with `ok` (quote found verbatim) so the client never re-checks."""
    arts = placement_order(arts)
    for r in fact_rows(f):
        r["ok"] = verify(arts, r["q"], gate)
    return f
