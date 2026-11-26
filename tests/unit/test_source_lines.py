"""Source lines: what a comparison shows is copied from that outlet's article, and a failed check only removes."""
from __future__ import annotations

import copy
from dataclasses import replace

import numpy as np
import pytest
from test_diff import A, row, unit

from gz.export import _mark
from gz.pipeline import diff, verify
from gz.pipeline.verify import check_lines, source_line

ARTS = [A(1, "a", "Storm kills 12 in the valley", "Rain fell all week. The storm killed 12 people on Sunday, "
          "and roads stayed shut. Damage reached $3 million.", 2),
        A(2, "b", "Valley storm", "At least 12 people died in the storm. Damage reached $5 million.", 1),
        A(3, "c", "Storm", "The storm killed 12 people near the river. Losses hit $3 million.", 3)]


@pytest.fixture(autouse=True)
def cards_on(monkeypatch):
    """These tests cover the card's own removal rules, which still hold while the app leaves cards off."""
    monkeypatch.setattr(verify, "FIGURE_CARDS", True)


def built():
    rows = [row("unique", "MODEL a: storm deaths.", "a", "The storm killed 12 people"),
            row("unique", "MODEL b: storm deaths.", "b", "12 people died in the storm"),
            row("figure", "$3 million", "a", "Damage reached $3 million", label="Storm damage"),
            row("figure", "$5 million", "b", "Damage reached $5 million", label="Storm damage"),
            row("figure", "$3 million", "c", "Losses hit $3 million", label="Storm damage")]
    diff.verify_rows(rows, ARTS)
    fv = np.stack([unit(1), unit(1, 0.05)])
    lv = np.stack([unit(0, 1)] * 3)
    return diff.build(rows, fv, lv, ARTS, ["a", "b", "c"])


def edited(article: int, **change):
    return [replace(a, **change) if a.id == article else a for a in ARTS]


def shown(arts, facts=None):
    return check_lines(copy.deepcopy(facts or built()), arts)


def test_a_line_is_the_whole_sentence_from_one_headline_or_body():
    line = source_line(ARTS, {"o": "a", "t": "The storm killed 12 people"})
    assert (line["a"], line["f"]) == (1, "text")
    assert line["t"] == "The storm killed 12 people on Sunday, and roads stayed shut."
    assert ARTS[0].text[line["s"]:line["e"]] == line["t"]
    assert source_line(ARTS, {"o": "a", "t": "Storm kills 12"})["f"] == "title"
    assert source_line(ARTS, {"o": "a", "t": "in the valley Rain fell all week"}) is None  # headline + body
    assert source_line(ARTS, {"o": "b", "t": "The storm killed 12 people on Sunday"}) is None  # another outlet's words


def test_each_outlet_gets_its_own_line_oldest_first():
    out = built()
    (match,) = out["shared"]
    assert [(x["o"], x["said"]) for x in match["lines"]] == [("b", "MODEL b: storm deaths."), ("a", "MODEL a: storm deaths.")]
    (card,) = out["numbers"]
    by_value = {v["v"]: [(x["o"], x["v"], x["t"]) for x in v["lines"]] for v in card["vals"]}
    assert by_value == {"$3 million": [("a", "$3 million", "Damage reached $3 million."),
                                       ("c", "$3 million", "Losses hit $3 million.")],  # c's own quote, not a's
                        "$5 million": [("b", "$5 million", "Damage reached $5 million.")]}
    assert all(len(r["lines"]) == 1 for r in out["unique"] + out["claims"])


def test_unchanged_articles_lose_nothing():
    out = shown(ARTS)
    assert out["sourced"] and len(out["shared"]) == 1 and len(out["numbers"]) == 1 and not out["unique"]


def test_an_edit_elsewhere_keeps_the_unchanged_sentence():
    out = shown(edited(1, text="Update: names added.\n" + ARTS[0].text))
    (match,) = out["shared"]
    assert match["o"] == ["a", "b"]
    mine = next(x for x in match["lines"] if x["o"] == "a")
    assert ("Update: names added.\n" + ARTS[0].text)[mine["s"]:mine["e"]] == mine["t"]


def test_a_changed_or_extended_sentence_only_removes():
    for text in (ARTS[0].text.replace("12 people", "14 people"),
                 ARTS[0].text.replace("roads stayed shut.", "roads stayed shut, police denied.")):
        before = built()
        out = shown(edited(1, text=text), before)
        assert out["shared"] == []
        (left,) = [r for r in out["unique"] if r["o"] == ["b"]]
        assert left["t"] == "MODEL b: storm deaths."  # b's own sentence: nothing is rewritten
        assert [x["t"] for x in left["lines"]] == ["At least 12 people died in the storm."]
        assert not [r for r in out["unique"] if r["o"] == ["a"]]


def test_a_line_given_to_the_wrong_outlet_is_removed():
    facts = built()
    for x in facts["shared"][0]["lines"]:
        if x["o"] == "a":
            x["o"] = "c"
    out = shown(ARTS, facts)
    assert out["shared"] == [] and [r["o"] for r in out["unique"]] == [["b"]]


def test_a_figure_card_left_with_one_value_stops_being_a_comparison():
    out = shown(edited(2, text="At least 12 people died in the storm."))  # b's figure sentence is gone
    assert out["numbers"] == []
    figures = sorted((r["o"][0], r["t"]) for r in out["unique"] if r["t"].startswith("Storm damage"))
    assert figures == [("a", "Storm damage: $3 million"), ("c", "Storm damage: $3 million")]
    assert all(len(r["o"]) == 1 for r in out["unique"])


def test_a_match_saved_without_lines_is_never_shown_as_one():
    facts = built()
    for r in facts["shared"]:
        del r["lines"]
    out = shown(ARTS, facts)
    assert out["shared"] == [] and out["unique"] == []  # nor as a voice: there is no source sentence to show


def test_a_value_is_marked_only_where_the_text_has_exactly_it():
    assert _mark("It cost 290 or 29.5, then 29.", "29") == "It cost 290 or 29.5, then <b>29</b>."
    assert _mark("Shares rose 32%.", "32%") == "Shares rose <b>32%</b>."
    assert _mark("About 9,700 pounds.", "700") == "About 9,700 pounds."
    assert _mark("Twelve died.", "12") == "Twelve died."
    assert _mark("<b>x</b>", None) == "&lt;b&gt;x&lt;/b&gt;"
