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
    assert [(r["t"], r["o"]) for r in out["shared"]] == [("The storm killed 12 people.", ["a", "b"]),
                                                       ("Storm damage: $3 million", ["a", "c"])]
    assert [(r["o"], r["t"]) for r in out["unique"]] == [(["b"], "Damage from storm: $5 million")]
    assert out["moved"] == 1 and out["claims"][0]["who"] == "Officials" and "numbers" not in out
    assert out["dropped"][0]["why"] == "missing" and all(r["ok"] for r in out["shared"])


def test_agreeing_figures_become_a_shared_fact_and_no_vectors_means_no_grouping():
    rows = [row("figure", "$3 million", "a", "Damage reached $3 million", label="Storm damage"),
            row("figure", "$3 million", "c", "Losses hit $3 million", label="Storm losses")]
    diff.verify_rows(rows, ARTS)
    out = diff.build(rows, None, np.stack([unit(1), unit(1)]), ARTS, ["a", "b", "c"])
    assert out["shared"][0]["t"] == "Storm damage: $3 million" and out["shared"][0]["o"] == ["a", "c"]
    out = diff.build(rows, None, None, ARTS, ["a", "b", "c"])
    assert len(out["unique"]) == 2


def sentences(*rows, vecs):
    """Run build over (outlet, sentence) facts that all pass the gate."""
    arts = [A(n, f, "t", " ".join(t for o, t in rows if o == f), n) for n, f in enumerate("abc", 1)]
    made = [row("unique", t, o, t) for o, t in rows]
    diff.verify_rows(made, arts)
    assert all(r["status"] == "verified" for r in made), made
    return diff.build(made, np.stack(vecs), None, arts, list("abc"))


def angle(deg):
    return unit(np.cos(np.radians(deg)), np.sin(np.radians(deg)))


def test_a_chain_of_similar_pairs_does_not_merge_unlike_sentences():
    """0-1 and 1-2 are close, 0-2 is not. Union-find put all three on one row and showed one of them."""
    out = sentences(("a", "He will resign."), ("b", "He is resigning."), ("c", "He lost the primary."),
                    vecs=[angle(0), angle(20), angle(40)])  # cos 20 deg = .94, cos 40 deg = .77
    assert [r["o"] for r in out["shared"]] == [["a", "b"]] and [r["o"] for r in out["unique"]] == [["c"]]


def test_each_outlet_gives_a_row_only_its_closest_sentence():
    out = sentences(("a", "He will resign."), ("b", "He is in his fifth term."), ("b", "He is resigning."),
                    vecs=[angle(0), angle(20), angle(5)])
    (shared,) = out["shared"]
    assert sorted(m["t"] for m in shared["members"]) == ["He is resigning.", "He will resign."]
    assert [r["t"] for r in out["unique"]] == ["He is in his fifth term."]


def test_sentences_whose_numbers_clash_are_never_one_fact():
    same = [angle(0), angle(0)]
    out = sentences(("a", "The flaw dates to December 5."), ("b", "The flaw was fixed on November 20."), vecs=same)
    assert out["shared"] == [] and len(out["unique"]) == 2
    out = sentences(("a", "They will detonate 68 barrels."), ("b", "A court let them detonate the barrels."), vecs=same)
    assert len(out["shared"]) == 1  # only one side has a number: nothing clashes


def test_a_pair_always_shows_its_first_sentence():
    """Two vectors are equally close to their midpoint; float noise used to pick which sentence was shown."""
    v = np.stack([angle(3), angle(0)])
    assert diff._rep([0, 1], v) == 0 and diff._rep([0, 1], v[::-1]) == 0


def test_a_dropped_number_says_what_it_counts():
    rows = diff.verify_rows([row("figure", "7", "a", "a quote the article lacks", label="adult symptoms"),
                             row("unique", "A dam broke.", "c", "a dam broke")], ARTS)
    assert [r["t"] for r in diff.build(rows, None, None, ARTS, ["a", "c"])["dropped"]] == ["adult symptoms: 7", "A dam broke."]
