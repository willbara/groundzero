"""Fact-level diff across outlets. Embeddings and thresholds, no chat model.

Input: per-article rows that passed (or were re-attributed by) the support check.
  facts    rows from different independent outlets whose embeddings are within FACT_SIM are one fact;
           reported by 2+ outlets → "shared", otherwise "unique"
  figures  figures.py decides which rows are the same measure (unit and label rules; LABEL_SIM is only a
           floor); if their numbers differ the group becomes a "figures differ" card (every value, who
           reported it, no winner); if they agree it is a shared fact. Dates, addresses, identifiers
           and other non-quantities are left out
  claims   kept per outlet with their speaker, plus facts the gate moved here

Honest limit: a disagreement is shown only when two outlets' labels use the same words, so a free
paraphrase ("Russian vessels hit" vs "ships struck") is missed, and a small model can still label two
different quantities alike. The next lever is the prompt (comparable labels, perhaps a fixed vocabulary),
judged against the diff scorer.
"""
from __future__ import annotations

from collections.abc import Sequence

import numpy as np

from . import figures
from .tally import Art, placement_order
from .verify import annotate_ok, check_row

FACT_SIM = 0.86
LABEL_SIM = 0.80
_KIND = {"unique": "unique", "claim": "claim", "figure": "fig"}


def verify_rows(rows: list[dict], arts: Sequence[Art]) -> list[dict]:
    """Attach the gate's verdict to every row: status verified | moved | dropped, plus details."""
    arts = placement_order(arts)
    for r in rows:
        verdict, info = check_row(r, _KIND[r["kind"]], arts)
        r["status"] = {"ok": "verified", "moved": "moved", "dropped": "dropped"}[verdict]
        r["info"] = info
    return rows


def _groups(vecs: np.ndarray, outlets: list[str], thr: float) -> list[list[int]]:
    """Union-find over pairs from different outlets with cosine >= thr."""
    n = len(outlets)
    parent = list(range(n))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    if n > 1:
        sims = vecs @ vecs.T
        for i in range(n):
            for j in range(i + 1, n):
                if outlets[i] != outlets[j] and sims[i, j] >= thr:
                    parent[find(i)] = find(j)
    out: dict[int, list[int]] = {}
    for i in range(n):
        out.setdefault(find(i), []).append(i)
    return sorted(out.values(), key=lambda g: g[0])


def _rep(idx: list[int], vecs: np.ndarray) -> int:
    if len(idx) == 1:
        return idx[0]
    c = vecs[idx].mean(axis=0)
    return idx[int(np.argmax(vecs[idx] @ c))]


def build(rows: list[dict], fact_vecs: np.ndarray | None, label_vecs: np.ndarray | None,
          arts: Sequence[Art], outlet_order: Sequence[str]) -> dict:
    """Group checked rows into the display shape (shared/numbers/unique/claims/dropped), with ok flags."""
    order = {f: i for i, f in enumerate(outlet_order)}
    by_outlet = lambda o: sorted(set(o), key=lambda f: order.get(f, 99))  # noqa: E731
    out: dict = {"shared": [], "numbers": [], "unique": [], "claims": [], "dropped": [], "checked": True, "moved": 0}
    facts = [r for r in rows if r["kind"] == "unique" and r["status"] == "verified"]
    figs = [r for r in rows if r["kind"] == "figure" and r["status"] == "verified"]
    for r in rows:
        if r["status"] == "dropped":
            out["dropped"].append({"t": r["t"], "o": r["q"]["o"], "q": r["q"], **r["info"]})
        elif r["status"] == "moved":
            out["claims"].append({"who": r["info"]["who"], "t": r["t"], "kind": "attributed", "o": r["o"], "q": r["q"],
                                  "moved": "unique", "sentence": r["info"]["sentence"]})
            out["moved"] += 1
        elif r["kind"] == "claim":
            out["claims"].append({"who": r.get("who") or "Unnamed source", "t": r["t"],
                                  "kind": r.get("claim_kind") or "attributed", "o": r["o"], "q": r["q"]})

    if facts:
        outlets = [r["q"]["o"] for r in facts]
        groups = _groups(fact_vecs, outlets, FACT_SIM) if fact_vecs is not None else [[i] for i in range(len(facts))]
        for g in groups:
            rep = facts[_rep(g, fact_vecs) if fact_vecs is not None else g[0]]
            row = {"t": rep["t"], "o": by_outlet(outlets[i] for i in g), "q": rep["q"]}
            (out["shared"] if len(row["o"]) >= 2 else out["unique"]).append(row)

    quantities = [figures.parse(r["label"], r["t"], r["q"]["t"], r.get("text", "")) for r in figs]
    keep = [i for i, q in enumerate(quantities) if q is not None]
    if keep:
        figs, quantities = [figs[i] for i in keep], [quantities[i] for i in keep]
        if label_vecs is not None:
            label_vecs = label_vecs[keep]
        outlets = [r["q"]["o"] for r in figs]
        groups = figures.group(quantities, [r["label"] for r in figs], outlets, label_vecs, LABEL_SIM)
        arts_sorted = placement_order(arts)
        for g in groups:
            vals: dict[object, dict] = {}
            for i in g:
                r, q = figs[i], quantities[i]
                key = q.number if q.number is not None else r["t"].strip().lower()  # a group has one unit
                v = vals.setdefault(key, {"v": r["t"], "o": [], "q": r["q"]})
                v["o"] = by_outlet([*v["o"], r["q"]["o"]])
            label = figs[_rep(g, label_vecs) if label_vecs is not None else g[0]]["label"]
            if len(vals) >= 2:
                out["numbers"].append({"label": label, "vals": list(vals.values())})
                continue
            v = next(iter(vals.values()))
            row = {"t": f"{label}: {v['v']}", "o": v["o"], "q": v["q"]}
            verdict, info = check_row(row, "unique", arts_sorted)
            if verdict == "dropped":
                out["dropped"].append({"t": row["t"], "o": row["q"]["o"], "q": row["q"], **info})
            else:
                (out["shared"] if len(row["o"]) >= 2 else out["unique"]).append(row)
    return annotate_ok(out, arts)
