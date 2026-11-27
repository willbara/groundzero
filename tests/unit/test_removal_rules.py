"""The display-time rules added after the fresh-article tests and the review of whole screens. Names and events are
made up, after real failures."""
from __future__ import annotations

import copy

import numpy as np
import pytest
from test_diff import A, row, unit

from gz.pipeline import diff, related
from gz.pipeline.verify import check_lines, says


@pytest.mark.parametrize(("who", "text"), [
    ("Russian", "At least 400 have died, according to Russian government figures."),
    ("Israel", "The judges in the trial of Prime Minister Dana Ortiz of Israel said a charge should be dropped."),
    ("Password", "In a post, 1Password says it began investigating on Monday."),
    ("Sen.-elect Ana Ruiz", "President Lee said he will meet with Sen.-elect Ana Ruiz (D-Ohio) to discuss the bill."),
    ("Ana Ruiz", "Greg's suspicions of her only grow as he learns of her past."),
    ("Sen. Tom Reyes", "A congresswoman has called for a ban, echoing Sen. Tom Reyes' proposal."),
    ("Thomas Hale", "Meghan Hale said the family had not been told."),
    ("NASA", "Roskosmos and NASA said the launch went well."),
    ("City Hall", "The visit came after a push by City Hall."),
    ("Unnamed source", "A person familiar with the matter said talks are over."),
])
def test_a_name_that_is_not_shown_speaking_is_not_a_speaker(who, text):
    assert not says(who, text)


@pytest.mark.parametrize(("who", "text"), [
    ("Todd Brook", "Brook said the office had found nothing."),
    ("Todd Brook", "The charge is unproven, and Todd Brook, the county attorney, told reporters so."),
    ("Dana Ortiz", "Dana Ortiz, the county engineer, said seven pumps were running."),
    ("Maj. Gen. Eric Sand", '"Waiting is no option," said Maj. Gen. Eric Sand, who leads the work.'),
    ("Variety", "The show returns Jan. 7, according to Variety."),
    ("Sen. John Reed", "Reed, R-La., told the station he expected delays."),
    ("the FCC spokesperson", '"We will follow the law," the FCC spokesperson said.'),
])
def test_a_name_shown_speaking_is_kept(who, text):
    assert says(who, text)


STORY = [A(1, "a", "Harbor strike", "The harbor strike began Monday. Deckhands want new overtime rules.", 1),
         A(2, "b", "Harbor strike halts boats", "The harbor strike began Monday, halting boats. Mail will be late.", 2),
         A(3, "c", "Harbor strike", "Harbor officials met on the strike. Island grocers say shelves hold to Friday.", 3)]


def test_a_line_with_nothing_specific_in_common_leaves_the_match():
    score = related.scorer(STORY)
    lines = [{"o": "a", "t": "The harbor strike began Monday."},
             {"o": "b", "t": "The harbor strike began Monday, halting boats."},
             {"o": "c", "t": "Island grocers say shelves hold to Friday."}]
    kept, out = related.split(lines, score)
    assert [x["o"] for x in kept] == ["a", "b"] and [x["o"] for x in out] == ["c"]
    kept, out = related.split([lines[0], lines[2]], score)
    assert len(kept) == 1 and len(out) == 1


def built(second: str, quote: str):
    rows = [row("unique", "MODEL a.", "a", "Deckhands want new overtime rules"),
            row("unique", second, "c", quote),
            row("figure", "3 boats", "a", "The harbor strike began Monday", label="boats"),
            row("claim", "MODEL claim.", "c", "Island grocers say shelves hold to Friday", who="Harbor officials")]
    diff.verify_rows(rows, STORY)
    return diff.build(rows, np.stack([unit(1), unit(1, 0.05)]), np.stack([unit(0, 1)]), STORY, ["a", "b", "c"])


def test_an_unrelated_match_becomes_two_individual_voices_and_a_speaker_is_removed():
    made = built("MODEL c.", "Harbor officials met on the strike")
    assert len(made["shared"]) == 1
    out = check_lines(copy.deepcopy(made), STORY)
    assert out["shared"] == [] and {"MODEL a.", "MODEL c."} <= {r["t"] for r in out["unique"]}
    assert "numbers" not in out
    (claim,) = out["claims"]
    assert claim["who"] is None


def line(outlet: str, text: str, article: int = 1, at: int = 0) -> dict:
    return {"o": outlet, "a": article, "f": "text", "s": at, "t": text}


def matched(*lines: dict) -> dict:
    return {"t": "model", "o": list(dict.fromkeys(x["o"] for x in lines)), "lines": list(lines)}


def test_rows_sharing_one_outlets_sentence_stay_apart_so_each_line_states_the_rows_one_fact():
    # combined, no one fact would be in all three lines: a's bullets each give one, b's sentence both (rule 11)
    ram, storage = line("a", "- 12GB of memory", at=40), line("a", "- 256GB of storage", at=90)
    both = line("b", "Memory goes to 12GB and storage to 256GB.", 2)
    rows = [matched(storage, both), matched(ram, dict(both))]
    assert related.combine(copy.deepcopy(rows)) == rows


def test_rows_showing_the_same_sentences_become_one():
    a, b = line("a", "The bridge shut on Monday."), line("b", "The bridge is shut.", 2)
    other = matched(line("a", "It ships Friday.", at=200), line("b", "Sales open Friday.", 2, at=60))
    one, two = related.combine([matched(a, b), other, matched(dict(a), dict(b))])
    assert [x["t"] for x in one["lines"]] == [a["t"], b["t"]] and one["o"] == ["a", "b"]
    assert two == other


def test_rows_stay_apart_when_combining_would_show_a_new_pair():
    hub = line("a", "The bridge shut and the ferry stopped.")
    rows = [matched(hub, line("b", "The bridge shut.", 2)), matched(dict(hub), line("c", "The ferry stopped.", 3))]
    assert related.combine(copy.deepcopy(rows)) == rows  # b's and c's sentences were never side by side


def test_rows_sharing_nothing_are_not_combined():
    rows = [matched(line("a", "One."), line("b", "Uno.", 2)), matched(line("a", "Two.", at=9), line("b", "Dos.", 2, 9))]
    assert related.combine(copy.deepcopy(rows)) == rows


def claimed(*claims: tuple[str, str]) -> dict:
    """Checked and shown claims from (who, quote) pairs on one article."""
    rows = [row("claim", "MODEL.", "a", quote, who=who) for who, quote in claims]
    diff.verify_rows(rows, CLAIMS)
    return check_lines(diff.build(rows, None, None, CLAIMS, ["a"]), CLAIMS)


CLAIMS = [A(7, "a", "Mill reopens", "The firm listed these changes:\n- New roof.\n"
            "Dana Ortiz said the mill reopens in May and hiring starts soon. Costs may rise, a memo shows.", 1)]


def test_a_claim_that_only_introduces_a_list_is_not_shown():
    out = claimed(("The firm", "The firm listed these changes"), ("Dana Ortiz", "the mill reopens in May"))
    assert [r["lines"][0]["t"] for r in out["claims"]] == ["Dana Ortiz said the mill reopens in May and hiring starts soon."]


def test_a_claim_with_no_source_sentence_is_not_shown():
    made = {"shared": [], "numbers": [], "unique": [], "dropped": [],
            "claims": [{"who": "Dana Ortiz", "t": "MODEL.", "o": ["a"], "q": {"o": "a", "t": "never written"}}]}
    assert check_lines(made, CLAIMS)["claims"] == []


@pytest.mark.parametrize("order", [(0, 1), (1, 0)])
def test_claims_on_one_sentence_are_one_row_naming_whoever_that_sentence_shows_speaking(order):
    both = [("Dana Ortiz", "the mill reopens in May"), ("The firm", "hiring starts soon")]
    (only,) = claimed(*(both[i] for i in order))["claims"]
    assert only["who"] == "Dana Ortiz"


def test_a_combined_row_does_not_show_a_sentence_and_part_of_it():
    part, whole = line("a", "The bridge shut."), line("a", "Bridge news The bridge shut.", at=9)
    other = line("b", "The bridge is shut.", 2)
    (one,) = related.combine([matched(part, other), matched(whole, dict(other))])
    assert [x["t"] for x in one["lines"]] == [whole["t"], other["t"]]


@pytest.mark.parametrize("order", [(0, 1), (1, 0)])
def test_a_claim_inside_another_claims_sentence_is_one_row_with_the_whole_sentence(order):
    short, long = "In a note, Ruiz said the pier is safe.", "In a note, Ruiz said the pier is safe. Work goes on."
    text = {short: ("Ruiz", 0), long: ("Ana Ruiz", 100)}
    made = {"numbers": [], "unique": [], "dropped": [], "shared": [], "claims": []}
    arts = [A(i, "a", "Pier", t, i) for i, t in enumerate(text, 1)]
    for i in order:
        t, (who, _) = list(text.items())[i]
        made["claims"].append({"who": who, "t": "MODEL.", "o": ["a"], "q": {"o": "a", "t": "the pier is safe"}})
        made["claims"][-1]["lines"] = [{"a": i + 1, "f": "text", "s": 0, "e": len(t), "t": t, "o": "a",
                                        "q": "the pier is safe", "said": "MODEL."}]
    (only,) = check_lines(made, arts)["claims"]
    assert only["lines"][0]["t"] == long


def voiced(*quotes: str) -> list[dict]:
    """Checked and shown individual voices from quotes of one article."""
    rows = [row("unique", "MODEL.", "a", quote) for quote in quotes]
    diff.verify_rows(rows, CLAIMS)
    made = diff.build(rows, None, None, CLAIMS, ["a"])
    return check_lines(made, CLAIMS)["unique"]


def test_voices_on_one_sentence_are_one_row_and_a_list_lead_in_is_not_a_voice():
    shown = voiced("The firm listed these changes", "Costs may rise", "a memo shows")
    assert [r["lines"][0]["t"] for r in shown] == ["Costs may rise, a memo shows."]


def test_a_sentence_already_shown_above_is_marked():
    made = {"numbers": [], "unique": [], "dropped": [], "shared": [], "claims": []}
    texts = {1: "The harbor strike began Monday.", 2: "The harbor strike began Monday, halting boats."}
    lines = [{"a": a, "f": "text", "s": 0, "e": len(t), "t": t, "o": o, "q": t, "said": "MODEL."}
             for (a, t), o in zip(texts.items(), "ab", strict=True)]
    made["shared"] = [matched(*copy.deepcopy(lines))]
    made["claims"] = [{"who": "Dana Ortiz", "t": "MODEL.", "o": ["a"], "q": {"o": "a", "t": texts[1]},
                       "lines": [copy.deepcopy(lines[0])]}]
    out = check_lines(made, STORY)
    assert [x["again"] for x in out["shared"][0]["lines"]] == [False, False]
    assert out["claims"][0]["lines"][0]["again"] == "matched"
