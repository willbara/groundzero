"""The support check (verification gate). Rules only, no model.

Ported from demo/app.js (`norm`, `storedText`, `verify`, `numsIn`, `around`, `speaker`, `supportCheck`).
Every fact the model proposes must:
  1. quote text that exists in the stored article text   → else dropped, why="missing"
  2. carry no number its quote doesn't carry              → else dropped, why="numbers"
  3. keep attribution: a fact stated flatly whose quote sits next to "said"/"according to"
     is moved to attributed claims with the speaker found by a regex → moved

Facts are demo-shaped dicts (see gz/models.py `StoryFacts`): rows {t, o, q:{o,t}, who?, kind?}, figure
groups {label, vals:[{v, o, q}]}, dropped rows {t, o, q, why, ...}. The check mutates and returns them.
"""
from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from typing import Any

from .tally import Art, placement_order
from .text import JS_S, js_lower, js_trim

GATE_MODES = ("normalized", "strict")


def norm(t: str, gate: str = "normalized") -> str:
    if gate == "strict":
        return t
    t = re.sub("[‘’]", "'", t)
    t = re.sub("[“”]", '"', t)
    t = re.sub(f"{JS_S}+", " ", t)
    return js_lower(t)


def stored_text(arts: Sequence[Art], feed: str) -> str:
    """All of one outlet's text in a story, as the model saw it: headline, blank line, body."""
    return "\n\n".join(f"{a.title}\n\n{a.text}" for a in arts if a.feed == feed)


def verify_quote(arts: Sequence[Art], q: dict, gate: str = "normalized") -> bool:
    t = stored_text(arts, q["o"])
    return bool(t) and norm(q["t"], gate) in norm(t, gate)


NUMW = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
        "ten": 10, "eleven": 11, "twelve": 12, "twenty": 20, "hundred": 100}
_NUMW_RX = [(re.compile(rf"\b{w}\b", re.ASCII), str(v)) for w, v in NUMW.items()]
_THOUSANDS = re.compile(r"(\d),(\d)", re.ASCII)
_NUM = re.compile(r"\d+(?:\.\d+)?", re.ASCII)
_A_AN = re.compile(r"\b(a|an)\b", re.ASCII)


def nums_in(t: str, a_is_one: bool = False) -> list[str]:
    """Numbers in a text, digits and number words, in first-seen order (a JS Set)."""
    t = _THOUSANDS.sub(r"\1\2", js_lower(str(t)))
    out = dict.fromkeys(_NUM.findall(t))
    for rx, v in _NUMW_RX:
        if rx.search(t):
            out.setdefault(v)
    if a_is_one and _A_AN.search(t):
        out.setdefault("1")
    return list(out)


CUE_NEAR = re.compile(r"\b(said|says|say|claim(?:ed|ing|s)?|told|alleg(?:ed|es))\b", re.I | re.ASCII)
CUE_SENT = re.compile(r"\baccording to\b", re.I | re.ASCII)
_BOUND = ".!?\n"


def around(arts: Sequence[Art], q: dict) -> dict | None:
    """The sentence containing the quote and a window around it, or None if the quote isn't there."""
    T = stored_text(arts, q["o"])
    i = js_lower(T).find(js_lower(q["t"]))
    if i < 0:
        return None
    j = i + len(q["t"])
    a = i
    while a > 0 and T[a - 1] not in _BOUND:
        a -= 1
    b = j
    while b < len(T) and T[b] not in _BOUND:
        b += 1
    return {"sentence": js_trim(T[a:b + 1]), "near": T[max(a, i - 60):min(b, j + 40)]}


_NAME = r"[A-Z][\w.’'-]*"
_SPK_ACC = re.compile(rf"according to ((?:{_NAME}{JS_S}?){{1,5}})", re.ASCII)
_SPK_SAID = re.compile(rf"((?:{_NAME}{JS_S}){{1,5}})(?:said|says|told)\b", re.ASCII)


def speaker(sent: str) -> str:
    m = _SPK_ACC.search(sent) or _SPK_SAID.search(sent)
    return re.sub(r"[.,]$", "", js_trim(m.group(1))) if m else "Unnamed source"


def check_row(r: dict, kind: str, arts: Sequence[Art]) -> tuple[str, dict]:
    """The three checks for one proposed row. `arts` must be in placement order.

    kind: shared | unique | claim | fig. Returns (verdict, info):
      ("ok", {})                                  quote found, numbers match, attribution kept
      ("moved", {"who", "sentence"})              stated flatly but attributed in the source
      ("dropped", {why: missing})                 quote not in the stored text
      ("dropped", {why: numbers, miss, have})     the fact has numbers its quote does not
    """
    text = r.get("t") or r.get("v")
    ctx = around(arts, r["q"])
    if ctx is None:
        return "dropped", {"why": "missing", "closest": "", "sim": 0}
    have = nums_in(r["q"]["t"], kind == "fig")
    miss = [n for n in nums_in(text, kind == "fig") if n not in have]
    if miss:
        return "dropped", {"why": "numbers", "miss": miss, "have": have}
    if (kind in ("shared", "unique") and not CUE_NEAR.search(text) and not CUE_SENT.search(text)
            and (CUE_NEAR.search(ctx["near"]) or CUE_SENT.search(ctx["sentence"]))):
        return "moved", {"who": speaker(ctx["sentence"]), "sentence": ctx["sentence"]}
    return "ok", {}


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
    for n in f.get("numbers", []):
        n["vals"] = [v for v in n["vals"] if keep(v, "fig")]
    f["numbers"] = [n for n in f.get("numbers", []) if len(n["vals"]) >= 2]
    return f


def fact_rows(f: dict) -> list[dict]:
    return [*f["shared"], *f["unique"], *f["claims"], *(v for n in f["numbers"] for v in n["vals"])]


def fact_stats(f: dict | None, arts: Sequence[Art], shown: bool, gate: str = "normalized") -> dict:
    """demo factStats: quote-source pairs verified, dropped and moved for a story whose facts are shown."""
    if not shown or not f:
        return {"ok": 0, "bad": 0, "moved": 0, "n": 0}
    arts = placement_order(arts)
    rows = fact_rows(f)
    ok = sum(len(r["o"]) for r in rows if verify_quote(arts, r["q"], gate))
    return {"ok": ok, "bad": len(f["dropped"]), "moved": f.get("moved", 0), "n": len(rows)}


def annotate_ok(f: dict, arts: Sequence[Art], gate: str = "normalized",
                verify: Callable[[Sequence[Art], dict, str], bool] = verify_quote) -> dict:
    """Mark every remaining row with `ok` (quote found verbatim) so the client never re-checks."""
    arts = placement_order(arts)
    for r in fact_rows(f):
        r["ok"] = verify(arts, r["q"], gate)
    return f
