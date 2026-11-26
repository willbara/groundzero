"""Fact-level diff across outlets. Embeddings and thresholds, no chat model.

Input: per-article rows that passed (or were re-attributed by) the support check.
  facts    sentences from different independent outlets are one fact when their embeddings are within
           FACT_SIM and their numbers don't clash; reported by 2+ outlets → "shared", otherwise "unique".
           A row holds one sentence per outlet and every pair in it matches (see _groups). A sentence whose
           weekday its own quote contradicts is never matched (verify.day_clash)
  figures  figures.py decides which rows are the same measure (unit and label rules; LABEL_SIM is only a
           floor); if their numbers differ the group becomes a "figures differ" card (every value, who
           reported it, no winner); if they agree it is a shared fact. Dates, addresses, identifiers
           and other non-quantities are left out
  claims   kept per outlet with their speaker, plus facts the gate moved here. Not matched across outlets:
           tried with FACT_SIM and a same-speaker rule, it merged one person's different statements

Honest limit: a disagreement is shown only when two outlets' labels use the same words, so a free
paraphrase ("Russian vessels hit" vs "ships struck") is missed, and a small model can still label two
different quantities alike. The next lever is the prompt (comparable labels, perhaps a fixed vocabulary),
judged against the diff scorer.
"""
from __future__ import annotations

from collections.abc import Collection, Sequence
from itertools import combinations

import numpy as np

from . import figures
from .tally import Art, placement_order
from .verify import annotate_ok, check_row, day_clash, nums_in, source_line

FACT_SIM = 0.88  # set on 5 of the probe stories, checked on the other 5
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


def _groups(vecs: np.ndarray, texts: list[str], outlets: list[str], thr: float,
            held: Collection[int] = ()) -> list[list[int]]:
    """Which sentences state the same fact. Pairs from different outlets with cosine >= thr are joined best
    first, so each sentence goes with its closest match. A join needs every pair in the new row to match,
    keeps one sentence per outlet, and never puts together two sentences whose numbers have none in common.
    A sentence in `held` stays alone.

    Not union-find: within one story most sentences are alike, so one loose pair chained a story's facts
    into a single row that showed one sentence and hid the rest."""
    n = len(outlets)
    clusters = {i: [i] for i in range(n)}
    if n > 1:
        sims = vecs @ vecs.T
        nums = [set(nums_in(t)) for t in texts]

        def fits(x: int, y: int) -> bool:
            clash = bool(nums[x] and nums[y] and not nums[x] & nums[y])
            return outlets[x] != outlets[y] and sims[x, y] >= thr and not clash and x not in held and y not in held

        where = list(range(n))  # sentence -> its cluster's key
        pairs = sorted((p for p in combinations(range(n), 2) if fits(*p)), key=lambda p: -float(sims[p]))
        for i, j in pairs:
            a, b = where[i], where[j]
            if a != b and all(fits(x, y) for x in clusters[a] for y in clusters[b]):
                for k in clusters[b]:
                    where[k] = a
                clusters[a] += clusters.pop(b)
    return sorted((sorted(c) for c in clusters.values()), key=lambda g: g[0])


def _lines(held: Sequence[tuple[dict, str]], arts: Sequence[Art]) -> list[dict]:
    """What each outlet itself wrote, from its own row's quote: one line per (row, the model's wording of it),
    oldest article first. `said` and `q` are kept so a line left alone can stand as that outlet's own row."""
    out = []
    for r, said in held:
        line = source_line(arts, r["q"])
        if line is not None:
            out.append({**line, "o": r["q"]["o"], "q": r["q"]["t"], "said": said})
    when = {a.id: a.at for a in arts}
    return sorted(out, key=lambda x: (when[x["a"]], x["a"], x["s"]))


def _rep(idx: list[int], vecs: np.ndarray) -> int:
    """The most central member. One or two are equally central by definition, so take the first: otherwise
    rounding noise (vectors shift slightly with the batch) decides which sentence the reader sees."""
    if len(idx) <= 2:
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
                                  "moved": "unique", "sentence": r["info"]["sentence"], "lines": _lines([(r, r["t"])], arts)})
            out["moved"] += 1
        elif r["kind"] == "claim":
            out["claims"].append({"who": r.get("who") or "Unnamed source", "t": r["t"],
                                  "kind": r.get("claim_kind") or "attributed", "o": r["o"], "q": r["q"],
                                  "lines": _lines([(r, r["t"])], arts)})

    if facts:
        outlets = [r["q"]["o"] for r in facts]
        held = {i for i, r in enumerate(facts) if day_clash(r, arts)}
        groups = (_groups(fact_vecs, [r["t"] for r in facts], outlets, FACT_SIM, held) if fact_vecs is not None
                  else [[i] for i in range(len(facts))])
        for g in groups:
            rep = facts[_rep(g, fact_vecs) if fact_vecs is not None else g[0]]
            row = {"t": rep["t"], "o": by_outlet(outlets[i] for i in g), "q": rep["q"],
                   "lines": _lines([(facts[i], facts[i]["t"]) for i in g], arts)}
            if len(g) > 1:  # what the one displayed sentence stands for, so a bad merge can be seen and scored
                row["members"] = [{"o": outlets[i], "t": facts[i]["t"]} for i in g]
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
            held: dict[object, dict[str, dict]] = {}  # value -> outlet -> that outlet's own row
            for i in g:
                r, q = figs[i], quantities[i]
                key = q.number if q.number is not None else r["t"].strip().lower()  # a group has one unit
                v = vals.setdefault(key, {"v": r["t"], "o": [], "q": r["q"]})
                v["o"] = by_outlet([*v["o"], r["q"]["o"]])
                held.setdefault(key, {}).setdefault(r["q"]["o"], r)
            for key, v in vals.items():
                mine = held[key].values()
                v["lines"] = _lines([(r, f"{r['label']}: {r['t']}") for r in mine], arts)
                value = {r["q"]["o"]: r["t"] for r in mine}
                for line in v["lines"]:
                    line["v"] = value[line["o"]]  # highlighted only where the line has exactly this text
            label = figs[_rep(g, label_vecs) if label_vecs is not None else g[0]]["label"]
            if len(vals) >= 2:
                out["numbers"].append({"label": label, "vals": list(vals.values())})
                continue
            v = next(iter(vals.values()))
            row = {"t": f"{label}: {v['v']}", "o": v["o"], "q": v["q"], "lines": v["lines"]}
            verdict, info = check_row(row, "unique", arts_sorted)
            if verdict == "dropped":
                out["dropped"].append({"t": row["t"], "o": row["q"]["o"], "q": row["q"], **info})
            else:
                (out["shared"] if len(row["o"]) >= 2 else out["unique"]).append(row)
    return annotate_ok(out, arts)
