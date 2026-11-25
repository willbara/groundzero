"""Which figures are compared. Every label vector here is identical, the worst case (the embeddings say all
labels match), so the rules alone must keep unrelated quantities apart. Rows are from real probe runs."""
from __future__ import annotations

import numpy as np
import pytest

from gz.pipeline import diff, figures


def grouped(*rows):
    """rows: (outlet, label, value[, quote]). Returns the cross-outlet groups as (kind, sorted row indexes)."""
    qs = [figures.parse(r[1], r[2], r[3] if len(r) > 3 else "") for r in rows]
    assert all(qs), qs
    vecs = np.ones((len(rows), 1), dtype=np.float32)
    out = []
    for g in figures.group(qs, [r[1] for r in rows], [r[0] for r in rows], vecs, diff.LABEL_SIM):
        if len({rows[i][0] for i in g}) > 1:
            out.append(("differ" if len({qs[i].number for i in g}) > 1 else "agree", g))
    return out


@pytest.mark.parametrize("value, quote, number, unit", [
    ("8,000", "about 8,000 enterprise companies", 8000, "count"),
    ("68", "will set off 68 drums", 68, "count"),
    ("9,700", "or 9,700 pounds, of the solvent material", 9700, "pound"),      # unit only in the quote
    ("68", "68 barrels containing nearly 9,500lb", 68, "count"),            # another number's unit is not ours
    ("$283.7 million", "", 283.7e6, "money:$"),
    ("$1tn", "adding more than $1tn (£760bn)", 1e12, "money:$"),
    ("5", "could add up to $5 to an order", 5, "money:$"),
    ("21.7 million", "21.7 million metric tonnes", 21.7e6, "tonne"),
    ("29%", "", 29, "percent"),
    ("90 percent", "", 90, "percent"),
    ("five minutes", "", 5, "minute"),
    ("14-day", "a 14-day read-only scan", 14, "day"),
    ("19", "The 19-page report", 19, "page"),
    ("100 miles", "", 100, "mile"),
    ("more than 12 times", "", 12, "times"),
    ("twenty-nine", "", 29, "count"),
])
def test_parse_reads_number_and_unit(value, quote, number, unit):
    q = figures.parse("x", value, quote)
    assert (q.number, q.unit) == (pytest.approx(number), unit)


@pytest.mark.parametrize("value", ["more than doubled", "more than a dozen", "half a year", "a quarter",
                                   "hundreds", "10 to 15"])
def test_vague_amounts_are_quantities_without_a_number(value):
    assert figures.parse("x", value) == figures.Quantity(None)


@pytest.mark.parametrize("label, value", [
    ("account identifier", "WSIAccount"), ("connection status", "never completed"),
    ("server address", "170.39.226.219"), ("firmware version", "4.8.3"), ("flaw", "CVE-2026-1234"),
    ("router model", "GL-AXT1800"), ("firmware version date", "December 5, 2024"), ("deadline", "16 November"),
    ("report date", "2026-11-23"), ("launch year", "2027"), ("filing time", "5:15 p.m."),
])
def test_dates_addresses_identifiers_and_names_are_not_figures(label, value):
    assert figures.parse(label, value) is None


# Every pair of these appeared together on one "figures differ" card in the first probe runs.
@pytest.mark.parametrize("a, b", [
    (("enterprise companies served", "8,000"), ("share price", "$260.41")),
    (("carbon dioxide equivalent emissions", "21.7 million", "21.7 million metric tonnes"),
     ("data center emissions growth", "more than 12 times")),
    (("account identifier count", "3"), ("breach time", "five minutes")),
    (("breach time", "five minutes"), ("exploit count", "more than a dozen")),
    (("premium customers", "6,000"), ("leaked customer and employee records", "16,000")),
    (("customer email addresses", "16,000"), ("organizations infiltrated by n0n", "93")),
    (("customer email addresses", "16,000"), ("total ransom demands", "$283.7 million")),
    (("routers analyzed", "152"), ("additional affected owners", "2")),
    (("report length", "19", "The 19-page report"), ("investigation duration", "more than half a year")),
    (("barrels of solvent", "68", "68 barrels"), ("pounds of solvent", "9,700", "9,700 pounds of solvent")),
    (("barrels of solvent", "68"), ("dust plume distance", "100 miles")),
    (("barrels of solvent", "68"), ("town residents", "400")),
    (("share price increase", "29%"), ("share price decline", "50%")),
    (("share price increase", "29%"), ("global GPU market share", "90 percent")),
    (("market value increase", "$1tn"), ("share price increase", "32%")),
    (("market value increase", "$1tn"), ("company valuation", "$4 trillion")),
    (("days since resignation", "11", "just 11 days after"), ("petition signatures", "200,000")),
])
def test_real_false_cards_are_never_grouped(a, b):
    assert grouped(("a", *a), ("b", *b)) == []


@pytest.mark.parametrize("a, b", [
    (("barrels of solvent", "68"), ("barrels of solvent", "86")),                  # counts
    (("storm death toll", "12"), ("deaths from the storm", "19")),                        # reworded
    (("people killed", "at least 12"), ("death toll", "15")),                             # reworded
    (("workers injured", "40"), ("wounded workers", "55")),                               # reworded
    (("deal value", "$43.9 billion"), ("deal value", "$4.9 billion")),                    # money
    (("storm damage", "$3 million"), ("damage from storm", "$5m")),
    (("share price increase", "29%"), ("share price rise", "32 percent")),                # percent, reworded
    (("pounds of solvent", "9,700", "9,700 pounds"), ("pounds of solvent", "9,500", "9,500lb")),
])
def test_real_disagreements_are_shown(a, b):
    assert grouped(("a", *a), ("b", *b)) == [("differ", [0, 1])]


@pytest.mark.parametrize("a, b", [
    (("enterprise companies served", "8,000"), ("Kestrel customers", "8,000")),          # large: number is enough
    (("barrels of solvent", "68"), ("drums of solvent material", "68")),                  # small: shares a word
    (("deal value", "$43.9 billion"), ("price of the deal", "$43,900,000,000")),          # same amount, two spellings
])
def test_agreements_are_grouped(a, b):
    assert grouped(("a", *a), ("b", *b)) == [("agree", [0, 1])]


def test_a_small_number_alone_does_not_make_an_agreement():
    assert grouped(("a", "number of incidents", "2"), ("b", "owners reporting shell", "2")) == []
    assert grouped(("a", "share price increase", "50%"), ("b", "share price decline", "50%")) == []  # opposite


def test_free_paraphrase_is_missed_rather_than_guessed():
    """The accepted failure (figures.py): different words, different values, no card."""
    assert grouped(("a", "barrels of solvent", "68"), ("b", "drums of solvent material", "86")) == []


def test_far_apart_values_are_not_one_quantity():
    assert grouped(("a", "customers affected", "12"), ("b", "customers affected", "16,000")) == []


def test_an_outlet_with_two_values_under_one_label_gives_no_card():
    rows = [("a", "carbon emissions", "21.7 million"), ("a", "carbon emissions", "15.6 million"),
            ("b", "carbon emissions", "19 million")]
    assert grouped(*rows) == []
    assert grouped(rows[0], rows[1], ("b", "carbon emissions", "15.6 million")) == [("agree", [1, 2])]


def test_a_group_holds_one_value_per_outlet():
    """Union-find put all of these on one card. Each outlet may appear with only one value."""
    rows = [("a", "barrels of solvent", "68"), ("b", "barrels of solvent", "68"),
            ("b", "dust plume distance", "100 miles"), ("b", "town residents", "400"),
            ("c", "barrels of solvent", "70")]
    assert grouped(*rows) == [("differ", [0, 1, 4])]


def test_build_leaves_out_non_quantities_and_keeps_vectors_aligned():
    arts_text = "Hackers used 170.39.226.219 as a server. They hit 24 routers."
    arts = [type("A", (), {"id": 1, "feed": "a", "title": "t", "text": arts_text, "at": 1})(),
            type("A", (), {"id": 2, "feed": "b", "title": "t", "text": "Attackers hit 30 routers.", "at": 2})()]
    rows = [{"kind": "figure", "t": v, "label": lab, "o": [f], "q": {"o": f, "t": q}} for f, lab, v, q in [
        ("a", "server address", "170.39.226.219", "used 170.39.226.219 as a server"),
        ("a", "routers hit", "24", "They hit 24 routers"),
        ("b", "routers hit", "30", "Attackers hit 30 routers")]]
    diff.verify_rows(rows, arts)
    vecs = np.array([[0, 1], [1, 0], [1, 0]], dtype=np.float32)  # a misaligned index would not group these
    out = diff.build(rows, None, vecs, arts, ["a", "b"])
    assert [[v["v"] for v in g["vals"]] for g in out["numbers"]] == [["24", "30"]]
    assert out["shared"] == [] and out["unique"] == []
