"""The last touch on the Facts card: which claims are labelled, and which repeats are folded or left out."""
from __future__ import annotations

import copy

import pytest

from gz.export import _claim_head
from gz.pipeline.display import speaks, tidy


def line(o: str, t: str, a: int = 1, again=False) -> dict:
    return {"o": o, "a": a, "f": "text", "s": 0, "e": len(t), "t": t, "q": t, "said": "MODEL.", "again": again}


def one(x: dict, **more) -> dict:
    return {"t": "MODEL.", "o": [x["o"]], "q": {"o": x["o"], "t": x["t"]}, "lines": [x], **more}


def facts(shared=(), unique=(), claims=()) -> dict:
    return {"shared": list(shared), "unique": list(unique), "claims": list(claims)}


@pytest.mark.parametrize("text", [
    "The mill reopens in May, two people familiar with the plan said.",
    "The harbor board contended that a new pier would cost less.",
    "Ortiz left early, calling nobody and saying the plan is “a leaky boat.”",
    "Lenders hailed it as a “victory” for the town.",
    "“The lamps on the north pier stay lit until spring.”",
    "ORTIZ: Bring the boats in.",
])
def test_a_sentence_with_someone_speaking_keeps_its_label(text):
    assert speaks(text)


@pytest.mark.parametrize("text", [
    "The ferry carries forty cars and leaves at noon.",
    "Reports on the pier fill nine boxes.",
    "The state did not post the results.",
    "That said, there are no signs of the fault on older boats.",
    "Fans of the “Blue Harbor” series wait for a sequel.",
])
def test_a_plain_statement_has_no_label(text):
    assert not speaks(text)
    (row,) = tidy(facts(claims=[one(line("a", text), who=None)]))["claims"]
    assert row["speaks"] is False and _claim_head(row) == ""


def test_a_named_speaker_and_an_unnamed_one_are_still_labelled():
    named = one(line("a", "Costs may rise."), who="Dana Ortiz")
    unnamed = one(line("b", "Costs may rise, officials said."), who=None)
    out = tidy(facts(claims=[named, unnamed]))["claims"]
    assert not any("speaks" in r for r in out)
    assert "Dana Ortiz" in _claim_head(out[0]) and "Attributed" in _claim_head(out[1])


def test_part_of_an_earlier_line_is_folded_but_a_longer_line_is_left_whole():
    whole, part, more = "The pier shut. Boats left.", "Boats left.", "The pier shut. Boats left. It reopens in May."
    pair = lambda t: {"t": "MODEL.", "o": ["a", "b"], "lines": [line("a", t), line("b", f"It says: {t}", 2)]}  # noqa: E731
    out = tidy(facts(shared=[pair(whole), pair(part)], unique=[one(line("a", more))]))
    assert [[x["again"] for x in r["lines"]] for r in out["shared"]] == [[False, False], ["matched", False]]
    assert [r["lines"][0]["again"] for r in out["unique"]] == [False]
    assert tidy(facts(unique=[one(line("a", whole))], claims=[one(line("c", part), who="X")]))["claims"][0]["lines"][0]["again"] is False


def test_voices_that_add_nothing_are_left_out():
    repeat, inside, own = (one(line("a", t, again=g)) for t, g in
                           (("The pier shut.", "matched"), ("It was time.", False), ("Boats left.", False)))
    quoted = one(line("a", "Ortiz said: “Nobody cared for it. It was time. We start in May.”"), who="Ortiz")
    out = tidy(facts(unique=[repeat, inside, own], claims=[quoted]))
    assert [r["lines"][0]["t"] for r in out["unique"]] == ["Boats left."]
    assert len(out["claims"]) == 1


def test_a_voice_stays_when_the_claim_on_the_same_sentence_folds_to_it():
    t = "The pier shuts in May, Ortiz said."
    out = tidy(facts(unique=[one(line("a", t))], claims=[one(line("a", t, again="voices"), who="Ortiz")]))
    assert len(out["unique"]) == 1 and out["claims"][0]["lines"][0]["again"] == "voices"


def test_a_claim_with_no_label_that_only_repeats_is_left_out_unless_the_check_moved_it():
    plain = one(line("a", "The pier shut.", again="matched"), who=None)
    moved = {**copy.deepcopy(plain), "moved": "unique"}
    assert len(tidy(facts(claims=[plain, moved]))["claims"]) == 1


def test_no_words_and_no_matches_change():
    pair = {"t": "MODEL.", "o": ["a", "b"], "lines": [line("a", "The pier shut."), line("b", "The pier is shut.", 2)]}
    before = facts(shared=[pair], unique=[one(line("c", "Boats left.", 3))])
    after = tidy(copy.deepcopy(before))
    assert [[(x["o"], x["t"]) for x in r["lines"]] for r in after["shared"]] == [[("a", "The pier shut."), ("b", "The pier is shut.")]]
    assert after["unique"][0]["lines"][0]["t"] == "Boats left."
