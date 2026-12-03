"""Source lines: what a comparison shows is copied from that outlet's article, and a failed check only removes."""
from __future__ import annotations

import copy
from dataclasses import replace

import numpy as np
from test_diff import A, row, unit

from gz.pipeline import diff, groupcheck
from gz.pipeline.verify import check_lines, source_line

ARTS = [A(1, "a", "Storm kills 12 in the valley", "Rain fell all week. The storm killed 12 people on Sunday, "
          "and roads stayed shut. Damage reached $3 million.", 2),
        A(2, "b", "Valley storm", "At least 12 people died in the storm. Damage reached $5 million.", 1),
        A(3, "c", "Storm", "The storm killed 12 people near the river. Losses hit $3 million.", 3)]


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
    match, figure = out["shared"]
    assert [(x["o"], x["said"]) for x in match["lines"]] == [("b", "MODEL b: storm deaths."), ("a", "MODEL a: storm deaths.")]
    assert [(x["o"], x["t"]) for x in figure["lines"]] == [("a", "Damage reached $3 million."),
                                                         ("c", "Losses hit $3 million.")]  # c's own quote, not a's
    assert [x["t"] for r in out["unique"] for x in r["lines"]] == ["Damage reached $5 million."]
    assert all(len(r["lines"]) == 1 for r in out["unique"] + out["claims"])


def test_unchanged_articles_lose_nothing():
    out = shown(ARTS)
    assert out["sourced"] and len(out["shared"]) == 2 and len(out["unique"]) == 1 and "numbers" not in out


def test_an_edit_elsewhere_keeps_the_unchanged_sentence():
    out = shown(edited(1, text="Update: names added.\n" + ARTS[0].text))
    match, _figure = out["shared"]
    assert match["o"] == ["a", "b"]
    mine = next(x for x in match["lines"] if x["o"] == "a")
    assert ("Update: names added.\n" + ARTS[0].text)[mine["s"]:mine["e"]] == mine["t"]


def test_a_changed_or_extended_sentence_only_removes():
    for text in (ARTS[0].text.replace("12 people", "14 people"),
                 ARTS[0].text.replace("roads stayed shut.", "roads stayed shut, police denied.")):
        before = built()
        out = shown(edited(1, text=text), before)
        assert [r["o"] for r in out["shared"]] == [["a", "c"]]  # only the match without the changed sentence
        (left,) = [r for r in out["unique"] if r["o"] == ["b"] and r["t"].startswith("MODEL")]
        assert left["t"] == "MODEL b: storm deaths."  # b's own sentence: nothing is rewritten
        assert [x["t"] for x in left["lines"]] == ["At least 12 people died in the storm."]
        assert not [r for r in out["unique"] if r["o"] == ["a"]]


def test_a_line_given_to_the_wrong_outlet_is_removed():
    facts = built()
    for x in facts["shared"][0]["lines"]:
        if x["o"] == "a":
            x["o"] = "c"
    out = shown(ARTS, facts)
    assert [r["o"] for r in out["shared"]] == [["a", "c"]]  # the figure match, which still holds
    assert sorted(r["o"] for r in out["unique"]) == [["b"], ["b"]]


def test_a_saved_match_rechecks_a_weekday_that_the_source_contradicts():
    arts = [
        A(1, "a", "Burglary", "The suspects were taken into custody near the house on Monday.", 1),
        A(2, "b", "Burglary", "The suspects were taken back into custody after appearing in court on Wednesday.", 2),
        A(3, "c", "Burglary", "Both suspects were taken into custody near the residence on Monday.", 3),
    ]
    lines = [
        {**source_line(arts, {"o": a.feed, "t": a.text}),
         "o": a.feed, "q": a.text, "said": "Both suspects were taken into custody on Monday."}
        for a in arts
    ]
    row = {"t": lines[0]["said"], "o": ["a", "b", "c"], "q": {"o": "a", "t": arts[0].text}, "lines": lines}
    group = {groupcheck.key(lines): groupcheck.record(lines, lines)}
    facts = {"shared": [row], "group_check": {"v": groupcheck.VERSION, "groups": group}}
    out = check_lines(facts, arts, require_check=True)
    assert [r["o"] for r in out["shared"]] == [["a", "c"]]
    assert [r["lines"][0]["t"] for r in out["unique"]] == [arts[1].text]


def test_an_older_results_figures_differ_card_becomes_each_outlets_own_line():
    facts = built()
    mine = facts["shared"].pop()["lines"]  # saved as results were before cards were removed
    other = facts["unique"].pop()["lines"]
    facts["numbers"] = [{"label": "Storm damage", "vals": [{"v": "$3 million", "o": ["a", "c"], "lines": mine},
                                                           {"v": "$5 million", "o": ["b"], "lines": other}]}]
    out = shown(ARTS, facts)
    assert "numbers" not in out and len(out["shared"]) == 1
    assert sorted((r["o"][0], r["lines"][0]["t"]) for r in out["unique"]) == [
        ("a", "Damage reached $3 million."), ("b", "Damage reached $5 million."), ("c", "Losses hit $3 million.")]
    assert all(len(r["o"]) == 1 for r in out["unique"])


def test_a_match_saved_without_lines_is_never_shown_as_one():
    facts = built()
    for r in facts["shared"]:
        del r["lines"]
    out = shown(ARTS, facts)
    assert out["shared"] == []  # nor as a voice: there is no source sentence to show
    assert [x["t"] for r in out["unique"] for x in r["lines"]] == ["Damage reached $5 million."]
