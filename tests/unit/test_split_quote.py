"""One quotation split by its speaker words, copied by a model as one: the single case the check allows for."""
from __future__ import annotations

import pytest
from test_diff import A

from gz.pipeline.verify import check_row, joined, split_quote

SENTENCE = ("“At no point,” Virginia’s complaint says, “did Grok ask whether the image was of a real person.”")


def arts(text, title="Lawsuit"):
    return [A(1, "a", title, text, 1)]


def q(t):
    return {"o": "a", "t": t}


def check(text, quote, kind="unique", said="Grok did not ask whether the image was real."):
    row = {"t": said, "o": ["a"], "q": q(quote)}
    verdict, info = check_row(row, kind, arts(text))
    return verdict, info, row["q"]["t"]


@pytest.mark.parametrize("quote", ["At no point, did Grok ask whether the image was of a real person",
                                   "At no point did Grok ask whether the image was of a real person.",
                                   "“At no point, did Grok ask”"])
def test_the_whole_source_sentence_becomes_the_evidence(quote):
    verdict, info, evidence = check("Intro. " + SENTENCE + " Both states disagree.", quote)
    assert verdict == "moved" and info == {"who": "Virginia’s complaint", "sentence": SENTENCE}
    assert evidence == SENTENCE


def test_a_claim_stays_a_claim_and_a_fact_is_never_left_flat():
    quote = "At no point, did Grok ask whether"
    assert check(SENTENCE, quote, "claim")[0] == "ok"
    # even when the model's sentence carries its own "says", it goes to claims, so it cannot join a match
    assert check(SENTENCE, quote, said="The complaint says Grok never asked.")[0] == "moved"
    assert check(SENTENCE, quote, "shared")[0] == "moved"


def test_a_figure_never_uses_a_split_quotation():
    text = "“We lost,” the mayor said, “about 12 homes in the fire.”"
    assert check(text, "We lost, about 12 homes", "unique")[0] == "moved"
    verdict, info, evidence = check(text, "We lost, about 12 homes", "fig", said="12")
    assert (verdict, info["why"], evidence) == ("dropped", "missing", "We lost, about 12 homes")


def test_numbers_are_still_checked():
    verdict, info, _ = check("“We lost,” the mayor said, “many homes.”", "We lost, many homes", said="They lost 40 homes.")
    assert (verdict, info["why"], info["miss"]) == ("dropped", "numbers", ["40"])


@pytest.mark.parametrize("text, who", [
    ("“We lost,” said Mayor Ana Ruiz, “everything.”", "Mayor Ana Ruiz"),
    ('"We lost," he said, "everything."', "Unnamed source"),
    ("‘no’ “We lost”, the Garante said, “everything.”", "the Garante"),
    ("“We lost,” Kelly said, “everything.”", "Kelly"),
    ("“We lost,” a person familiar with the matter said, “everything.”", "Unnamed source"),
    ("“We lost,” the woman wrote, “everything.”", "Unnamed source"),
])
def test_the_speaker_is_copied_from_the_source_or_unnamed(text, who):
    assert split_quote(arts(text), q("We lost, everything"))[1] == who


@pytest.mark.parametrize("text", [
    "“We lost,” the mayor said. “everything is gone.”",                   # two sentences
    "“We lost.” the mayor said, “everything is gone.”",                   # the first part ended
    "“We lost,” the mayor said, “Everything is gone.”",                   # a new quotation
    "“We lost,” said the mayor, to which Ruiz replied, “everything is gone.”",  # another speaker
    "“We lost,” the mayor said Ruiz claimed, “everything is gone.”",      # two speaking verbs
    "“We lost,” the mayor said of the vote Ruiz called, “everything is gone.”",  # not just speaker words
    "“We lost,” the mayor never said, “everything is gone.”",             # negated
    "“We lost,” the mayor didn’t say, “everything is gone.”",
    "“We lost,” the mayor laughed, “everything is gone.”",                # not a speaking verb
    "“We lost” the mayor said “everything is gone.”",                     # no commas: not this shape
    "“We lost,” the mayor said,\n“everything is gone.”",                  # across lines
    "We lost, the mayor said, everything is gone.",                       # no quotation at all
    # speaker words that are more than a bare name: found by probing after the first held-out run
    "“We lost,” said the aide of what Ruiz called, “everything is gone.”",   # the second part is Ruiz's
    "“We lost,” said an aide about a plan Ruiz described, “everything is gone.”",
    "“We lost,” said an aide of the plan Ruiz made, “everything is gone.”",
    "“We lost,” the aide quoting Ruiz said, “everything is gone.”",
    "“We lost,” the memo falsely states, “everything is gone.”",             # changes the meaning
    "“We lost,” Ruiz jokingly said, “everything is gone.”",
    "“We lost,” Ruiz also said, “everything is gone.”",                     # would spoil the speaker label
    "“We lost,” said Ruiz on Tuesday, “everything is gone.”",
    "“We lost,” Ruiz later added, “everything is gone.”",
])
def test_other_shapes_stay_dropped(text):
    assert split_quote(arts(text), q("We lost, everything is gone")) is None
    assert check(text, "We lost, everything is gone")[0] == "dropped"


def test_changed_reordered_or_one_sided_quotes_stay_dropped():
    for quote in ("At no point, did Grok ask if the image was of a real person",  # a changed word
                  "did Grok ask, at no point",                                    # reordered
                  "At no point, Grok asked",
                  "At no point ... did Grok ask whether the picture"):
        assert split_quote(arts(SENTENCE), q(quote)) is None
    assert split_quote(arts(SENTENCE), {"o": "b", "t": "At no point, did Grok ask"}) is None  # another outlet


def test_a_quote_reaching_into_the_sentence_before_stays_dropped():
    assert split_quote(arts("It failed. " + SENTENCE), q("It failed. At no point, did Grok ask")) is None


def test_joined_words_the_reason_for_a_drop_only_when_the_parts_are_the_articles_own():
    text = "The agency said the flaw was fixed. Later it listed the affected releases for customers."
    assert joined(arts(text), q("The agency said ... the affected releases for customers"))
    assert joined(arts(text), q("The agency said the affected releases"))
    assert not joined(arts(text), q("The agency says the flaw was patched"))
    assert not joined(arts(text), q("the affected releases ... The agency said"))  # out of order
    assert not joined(arts(text), q("agen"))


def test_a_quote_that_skips_a_word_says_which():
    """A speaker's slip the model tidied (TechCrunch, 2026-12-02): the reason names the word, the verdict stays."""
    from gz.pipeline.verify import check_row, left_out, quote_gaps
    text = ("But there's also a turbo mode: “We also have turbo mode that achieves more than a 2,000 output tokens "
            "per second — 2,200 output tokens per second. That's an insane speed,” he said.")
    gaps = quote_gaps(arts(text), q("turbo mode that achieves more than 2,000 output tokens per second"))
    assert gaps == ["a"] and left_out(gaps) == "a"
    verdict, info = check_row({"t": "2,000", "v": "2,000", "q": q("turbo mode that achieves more than 2,000 output "
                                                                 "tokens per second"), "o": ["a"]}, "fig", arts(text))
    assert verdict == "dropped" and info["joined"] and info["left_out"] == "a"
    # two passages joined across a sentence end, or a long gap, are still "joins separate passages"
    two = "The agency said the flaw was fixed. Later it listed the affected releases for customers."
    assert left_out(quote_gaps(arts(two), q("The agency said ... the affected releases for customers"))) is None
    assert left_out(["the flaw was fixed in"]) is None and left_out(["a", "b"]) is None
