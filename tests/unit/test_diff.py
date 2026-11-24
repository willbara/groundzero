from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from gz.pipeline import diff


@dataclass
class A:
    id: int
    feed: str
    title: str
    text: str
    at: int = 0


ARTS = [A(1, "a", "Storm", "The storm killed 12 people. Officials said the bridge collapsed. Damage reached $3 million.", 1),
        A(2, "b", "Storm", "At least 12 people died in the storm. Damage reached $5 million, the mayor said.", 2),
        A(3, "c", "Storm", "Twelve people were killed. Losses hit $3 million.", 3)]


def row(kind, t, feed, quote, **kw):
    return {"kind": kind, "t": t, "o": [feed], "q": {"o": feed, "t": quote}, **kw}


def unit(*xs):
    v = np.array(xs + (0,) * (4 - len(xs)), dtype=np.float32)
    return v / np.linalg.norm(v)


def test_shared_unique_and_figures():
    rows = [row("unique", "The storm killed 12 people.", "a", "The storm killed 12 people"),
            row("unique", "Twelve people died in the storm.", "b", "12 people died in the storm"),
            row("unique", "The bridge collapsed.", "a", "the bridge collapsed"),           # attributed → moved
            row("figure", "$3 million", "a", "Damage reached $3 million", label="Storm damage"),
            row("figure", "$5 million", "b", "Damage reached $5 million", label="Damage from storm"),
            row("figure", "$3 million", "c", "Losses hit $3 million", label="Storm losses"),
            row("unique", "A dam broke.", "c", "a dam broke")]                            # quote missing
    diff.verify_rows(rows, ARTS)
    assert [r["status"] for r in rows] == ["verified", "verified", "moved", "verified", "verified", "verified", "dropped"]
    fv = np.stack([unit(1, 0.1), unit(1, 0.12)])                 # the two death-toll facts
    lv = np.stack([unit(0, 1), unit(0, 1, 0.1), unit(0, 1, 0.05)])  # three damage labels
    out = diff.build(rows, fv, lv, ARTS, ["a", "b", "c"])
    assert [(r["t"], r["o"]) for r in out["shared"]] == [("The storm killed 12 people.", ["a", "b"])]
    assert out["unique"] == [] and out["moved"] == 1 and out["claims"][0]["who"] == "Officials"
    (g,) = out["numbers"]
    assert {v["v"]: v["o"] for v in g["vals"]} == {"$3 million": ["a", "c"], "$5 million": ["b"]}
    assert out["dropped"][0]["why"] == "missing" and all(r["ok"] for r in out["shared"])


def test_agreeing_figures_become_a_shared_fact_and_no_vectors_means_no_grouping():
    rows = [row("figure", "$3 million", "a", "Damage reached $3 million", label="Storm damage"),
            row("figure", "$3 million", "c", "Losses hit $3 million", label="Storm losses")]
    diff.verify_rows(rows, ARTS)
    out = diff.build(rows, None, np.stack([unit(1), unit(1)]), ARTS, ["a", "b", "c"])
    assert out["numbers"] == [] and out["shared"][0]["t"] == "Storm damage: $3 million" and out["shared"][0]["o"] == ["a", "c"]
    out = diff.build(rows, None, None, ARTS, ["a", "b", "c"])
    assert len(out["unique"]) == 2
