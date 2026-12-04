"""Small text helpers ported from demo/app.js, with JavaScript regex semantics.

JS regexes without the `u` flag treat \\w, \\d and \\b as ASCII, but \\s as Unicode whitespace.
Python's `re` is Unicode-aware by default, so patterns here use re.ASCII and spell out JS's
\\s class explicitly (JS_S) so behaviour matches the demo byte for byte.

Known, accepted difference: JS indexes strings in UTF-16 code units and Python in code points.
Offsets only differ around astral characters (emoji); the fixture has one such article and no
quote windows touch it.
"""
from __future__ import annotations

import html
import math
import re
from collections.abc import Iterable, Sequence
from itertools import islice
from typing import Protocol

# JavaScript's \s (ECMAScript WhiteSpace + LineTerminator)
JS_S = r"[\t\n\v\f\r    -     　﻿]"

STOP = frozenset(
    "the a an of in on at to for and or as is are was be by with from after before over into its it this "
    "that his her their says say said what how why who will has have not new more than just".split(" ")
)

_WORD = re.compile(r"[a-z0-9][a-z0-9'’]+", re.ASCII)
_POSS = re.compile(r"['’]s$", re.ASCII)
_ALNUM = re.compile(r"[a-z0-9]+", re.ASCII)


def js_lower(s: str) -> str:
    return s.lower()


def js_trim(s: str) -> str:
    return re.sub(rf"^{JS_S}+|{JS_S}+$", "", s)


def esc(s: object) -> str:
    """The demo's esc(): & < > " ' as entities."""
    return html.escape("" if s is None else str(s), quote=True).replace("&#x27;", "&#39;")


def words(h: str) -> set[str]:
    """Headline content words (demo `words`)."""
    out: set[str] = set()
    for w in _WORD.findall(js_lower(h)):
        w = _POSS.sub("", w)
        if len(w) > 2 and w not in STOP:
            out.add(w)
    return out


def tri(t: str | None) -> set[str]:
    """Word trigrams (demo `tri`)."""
    w = _ALNUM.findall(js_lower(str(t or "")))
    triples = zip(w, islice(w, 1, None), islice(w, 2, None), strict=False)
    return set(map(" ".join, triples))


def overlap(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / min(len(a), len(b))


class HasHeadline(Protocol):
    h: str


def lead_order(heads: Sequence[str]) -> list[int]:
    """Indexes of the headlines, nearest the cluster centroid first, approximated by word overlap (demo `setTitle`).
    The first one titles the story. Ties keep the order given."""
    if len(heads) < 2:
        return list(range(len(heads)))
    ws = [words(h) for h in heads]
    scores = [sum(len(wi & wj) for j, wj in enumerate(ws) if j != i) / math.sqrt(max(1, len(wi)))
              for i, wi in enumerate(ws)]
    return sorted(range(len(ws)), key=lambda i: -scores[i])


def lead_index(heads: Sequence[str]) -> int:
    return next(iter(lead_order(heads)), 0)


def _esc_re(w: str) -> str:
    return re.sub(r"[.*+?^${}()|\[\]\\]", lambda m: "\\" + m.group(0), w)


def muted_by(mute: Iterable[str], headlines: Sequence[str]) -> str | None:
    """First mute word found as a whole word in any headline, case-insensitive (demo `mutedBy`)."""
    for w in mute:
        rx = re.compile(rf"\b{_esc_re(w)}\b", re.I | re.ASCII)
        if any(rx.search(h) for h in headlines):
            return w
    return None


def word_diff_ops(a: str, b: str, compact: bool = False) -> list[tuple[str, list[str]]]:
    """LCS word diff (demo `wordDiff`), as [(op, words)] with op in '=', '-', '+'."""
    A, B = re.split(f"{JS_S}+", str(a)), re.split(f"{JS_S}+", str(b))
    n, m = len(A), len(B)
    L = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        for j in range(m - 1, -1, -1):
            L[i][j] = L[i + 1][j + 1] + 1 if A[i] == B[j] else max(L[i + 1][j], L[i][j + 1])
    out: list[tuple[str, list[str]]] = []

    def push(k: str, w: str):
        if out and out[-1][0] == k:
            out[-1][1].append(w)
        else:
            out.append((k, [w]))

    i = j = 0
    while i < n and j < m:
        if A[i] == B[j]:
            push("=", A[i])
            i += 1
            j += 1
        elif L[i + 1][j] >= L[i][j + 1]:
            push("-", A[i])
            i += 1
        else:
            push("+", B[j])
            j += 1
    while i < n:
        push("-", A[i])
        i += 1
    while j < m:
        push("+", B[j])
        j += 1
    if compact:
        last = len(out) - 1
        for k, (op, ws) in enumerate(out):
            if op == "=" and len(ws) > 10:
                out[k] = (op, [*(ws[:4] if k else []), "…", *(ws[-4:] if k < last else [])])
    return out


def word_diff_html(a: str, b: str, compact: bool = False) -> str:
    parts = []
    for op, ws in word_diff_ops(a, b, compact):
        t = esc(" ".join(ws))
        parts.append(t if op == "=" else f"<del>{t}</del>" if op == "-" else f"<ins>{t}</ins>")
    return " ".join(parts)
