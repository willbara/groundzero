from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime

import pytest

from gz import time as gzt
from gz.pipeline import figures, tally, text, verify


@dataclass
class A:
    id: int
    feed: str
    title: str
    text: str
    at: int = 0
    img: str | None = None


@pytest.mark.parametrize("s,a_is_one,want", [
    ("Killed 1,200 people", False, ["1200"]),
    ("1,000,000 and 3.5%", False, ["1000000", "3.5"]),
    ("two of the twelve", False, ["2", "12"]),
    ("a new record", True, ["1"]),
    ("a new record", False, []),
    ("someone else", False, []),  # \bone\b must not match inside "someone"
    ("Twenty-nine attorneys", False, ["29"]),            # a compound is one number, not 20
    ("thirty three and forty-two", False, ["33", "42"]),
    ("fifteen of the ninety", False, ["15", "90"]),
])
def test_nums_in(s, a_is_one, want):
    assert verify.nums_in(s, a_is_one) == want


@pytest.mark.parametrize("sent,who", [
    ("The ceasefire holds, according to Defense Minister Dara Voss.", "Defense Minister Dara Voss"),
    ("President Kwan said the deal was done.", "President Kwan"),
    ("the deal was done, officials said.", "Unnamed source"),
])
def test_speaker(sent, who):
    assert verify.speaker(sent) == who


def test_norm_modes():
    assert verify.norm("It’s  “Fine”\nNow") == "it's fine now"  # quote marks go, the apostrophe stays
    assert verify.norm("It’s", "strict") == "It’s"


def _story(text_body: str):
    return [A(1, "x", "Headline here", text_body)]


def _facts(row, kind="shared"):
    return {"shared": [row] if kind == "shared" else [], "unique": [], "claims": [], "numbers": [], "dropped": []}


def test_gate_missing_quote():
    arts = _story("The council approved the budget on Tuesday.")
    f = verify.support_check(_facts({"t": "Budget approved.", "o": ["x"], "q": {"o": "x", "t": "approved the plan"}}), arts)
    assert f["shared"] == [] and f["dropped"][0]["why"] == "missing"


def test_gate_changed_number():
    arts = _story("The storm killed 12 people across the region.")
    f = verify.support_check(_facts({"t": "The storm killed 21 people.", "o": ["x"],
                                     "q": {"o": "x", "t": "The storm killed 12 people"}}), arts)
    d = f["dropped"][0]
    assert (d["why"], d["miss"], d["have"]) == ("numbers", ["21"], ["12"])


@pytest.mark.parametrize("src,quote", [
    ("It was one of Russia’s newest vessels.", "one of Russia's newest vessels"),       # ’ written as '
    ("He called it “a dangerous storm” on Friday.", 'called it "a dangerous storm"'),   # curly double quotes
    ("Invited are Orvane CEO Mara […]", "Invited are Orvane CEO Mara [...]"),      # … written as ...
    ("Talks in Geneva – the third round.", "Talks in Geneva - the third round"),       # en dash
    ("It rose\n\nsharply last week.", "It rose sharply last week"),                    # paragraph break joined
])
def test_gate_ignores_typography_only(src, quote):
    arts = _story(src)
    f = verify.support_check(_facts({"t": "x", "o": ["x"], "q": {"o": "x", "t": quote}}), arts)
    assert f["dropped"] == [] and len(f["shared"]) == 1
    # the quote must also pass the "shown as verified" check, or the UI would flag a fact the gate kept
    assert verify.verify_quote(arts, f["shared"][0]["q"])


@pytest.mark.parametrize("src,quote", [
    ('"Iran funded al-Qaeda," Pompeo claimed in an interview.', "Iran funded al-Qaeda."),         # , " -> .
    ('He said the cuts would hurt "families and small businesses" this year.', '"families and small businesses"'),
    ("Prices rose 4% last month, the report said.", "Prices rose 4% last month"),                # nothing to strip
])
def test_gate_ignores_edge_punctuation(src, quote):
    arts = _story(src)
    f = verify.support_check(_facts({"t": "x 4%" if "4%" in src else "x", "o": ["x"], "q": {"o": "x", "t": quote}}), arts)
    assert f["dropped"] == [], f
    rows = [*f["shared"], *f["claims"]]
    assert rows and all(verify.verify_quote(arts, r["q"]) for r in rows)


def _gate(src, quote, text="x"):
    arts = _story(src)
    return verify.support_check(_facts({"t": text, "o": ["x"], "q": {"o": "x", "t": quote}}), arts), arts


@pytest.mark.parametrize("src,quote", [
    ("Rubio called them “radical clerics” on Friday.", "Rubio called them 'radical clerics'"),   # “” written as ''
    ("Rubio called them “radical clerics” on Friday.", "Rubio called them radical clerics"),      # marks dropped
    ("Voters rejected ‘no deal’ to the plan.", 'Voters rejected "no deal" to the plan'),
])
def test_gate_ignores_which_quote_marks(src, quote):
    f, arts = _gate(src, quote)
    assert f["dropped"] == [] and verify.verify_quote(arts, f["shared"][0]["q"])


def test_gate_apostrophe_is_still_a_letter():
    f, _ = _gate("The company kept its own records.", "The company kept it's own records")
    assert f["shared"] == [] and f["dropped"][0]["why"] == "missing"


@pytest.mark.parametrize("quote", [
    "The Orvane CEO and Alice Brandt... are widely regarded to have smuggled chips",
    "The Orvane CEO and Alice Brandt [...] are widely regarded to have smuggled chips",
    "The Orvane CEO and Alice Brandt … are widely regarded to have smuggled chips",
])
def test_gate_accepts_elision_of_a_clause(quote):
    f, arts = _gate("The Orvane CEO and Alice Brandt, a former executive at a Singapore firm, are widely regarded "
                    "to have smuggled chips to China.", quote)
    assert f["dropped"] == [] and verify.verify_quote(arts, f["shared"][0]["q"])


@pytest.mark.parametrize("quote", [
    "are widely regarded to have smuggled... The Orvane CEO and Alice Brandt",          # pieces out of order
    "The Orvane CEO and Alice Brandt... are widely regarded to have been jailed",        # a piece not in the text
    "The Orvane CEO and Alice Brandt... chips",                                           # a piece too short to prove anything
])
def test_gate_rejects_bad_elision(quote):
    f, _ = _gate("The Orvane CEO and Alice Brandt, a former executive, are widely regarded to have smuggled chips "
                 "to China.", quote)
    assert f["shared"] == [] and f["dropped"][0]["why"] == "missing"


def test_gate_rejects_elision_that_splices_distant_sentences():
    src = "The mayor opened the new library on Monday. " + "Filler words about the weather. " * 12 + \
          "The council then voted to close the old pool."
    f, _ = _gate(src, "The mayor opened the new library on Monday... The council then voted to close the old pool.")
    assert f["shared"] == [] and f["dropped"][0]["why"] == "missing"


def test_gate_widens_a_short_quote_to_the_sentence_that_has_the_number():
    src = "Democrats proposed a bill that would force justices to retire after 18 years, though they could serve on."
    f, arts = _gate(src, "Democrats proposed a bill that would force justices to retire",
                    text="Democrats proposed forcing justices to retire after 18 years.")
    assert f["dropped"] == [] and f["shared"][0]["q"]["t"] == src
    assert verify.verify_quote(arts, f["shared"][0]["q"])


def test_gate_does_not_widen_to_a_sentence_without_the_number():
    f, _ = _gate("The bill would force justices to retire. Critics said 18 years is too long.",
                 "The bill would force justices to retire", text="The bill would force justices to retire after 18 years.")
    assert f["shared"] == [] and f["dropped"][0]["why"] == "numbers"


def test_gate_does_not_widen_to_a_huge_sentence():
    src = "The bill would force justices to retire " + "and then some more words " * 30 + "after 18 years."
    f, _ = _gate(src, "The bill would force justices to retire", text="Justices retire after 18 years.")
    assert f["shared"] == [] and f["dropped"][0]["why"] == "numbers"


def test_gate_punctuation_only_quote_is_missing():
    arts = _story("It was fine.")
    f = verify.support_check(_facts({"t": "x", "o": ["x"], "q": {"o": "x", "t": " ... "}}), arts)
    assert f["shared"] == [] and f["dropped"][0]["why"] == "missing"


def test_gate_still_drops_real_differences():
    arts = _story("It was one of Russia’s newest vessels.")
    for bad in ("one of Russia's oldest vessels", "one ofRussia's newest vessels"):
        f = verify.support_check(_facts({"t": "x", "o": ["x"], "q": {"o": "x", "t": bad}}), arts)
        assert f["shared"] == [] and f["dropped"][0]["why"] == "missing"


def test_gate_attribution_found_through_folded_match():
    """A folded match must map back to the real text, or the 'said' next to the quote is missed."""
    arts = _story("The plant isn’t unsafe, the mayor said on Monday.")
    f = verify.support_check(_facts({"t": "The plant is safe.", "o": ["x"],
                                     "q": {"o": "x", "t": "The plant isn't unsafe"}}), arts)
    assert f["shared"] == [] and f["moved"] == 1


def test_gate_lost_attribution_moves_to_claims():
    arts = _story("The plant is safe, the mayor said on Monday.")
    f = verify.support_check(_facts({"t": "The plant is safe.", "o": ["x"],
                                     "q": {"o": "x", "t": "The plant is safe"}}), arts)
    assert f["shared"] == [] and f["moved"] == 1
    assert f["claims"][0]["moved"] == "shared" and f["claims"][0]["kind"] == "attributed"


def test_gate_keeps_good_fact_and_is_idempotent():
    arts = _story("The council approved the budget on Tuesday.")
    f = verify.support_check(_facts({"t": "The council approved the budget.", "o": ["x"],
                                     "q": {"o": "x", "t": "The council approved the budget"}}), arts)
    assert len(f["shared"]) == 1 and f["dropped"] == []
    assert verify.support_check(f, arts) is f and len(f["shared"]) == 1


def test_is_copy_and_wire_origin():
    body = "The quick brown fox jumped over the lazy dog near the river bank on a cold morning in November."
    arts = [A(1, "paper", "Fox jumps dog", body, at=10), A(2, "wire", "Fox jumps dog", body, at=20),
            A(3, "other", "Different take entirely", "Nothing in common with the rest of the text here at all.", at=5)]
    src = tally.sources_of(arts, {"wire": "Wire", "paper": "Newspaper", "other": "Newspaper"})
    # the paper ran first, but the wire is the origin of syndicated copy
    assert src.copy_of == {"paper": "wire"} and src.indep == 2


def test_assign_tiers_cutoff():
    """Every story with facts at or over its cutoff shows them: the cap limits a run's extractions, not the page."""
    rs = [tally.Ranked(id=f"s{i}", folder="f", indep=i, n_feeds=i, first=i, has_facts=i != 4) for i in range(1, 7)]
    tally.assign_tiers(rs, lambda f: 3)
    assert {r.id: r.tier for r in rs} == {"s1": "C", "s2": "A", "s3": "B", "s4": "A", "s5": "B", "s6": "B"}
    tally.assign_tiers(rs, lambda f: 3, llm_on=False)
    assert all(r.tier != "B" for r in rs)


def test_lead_index_picks_centroid_headline():
    heads = ["Orvane reinstates Quint as CEO", "Quint returns as Orvane CEO after probe", "Markets rally"]
    assert text.lead_index(heads) in (0, 1)
    assert text.lead_index(["only one"]) == 0


def test_word_diff():
    ops = text.word_diff_ops("the cat sat", "the dog sat")
    assert ops == [("=", ["the"]), ("-", ["cat"]), ("+", ["dog"]), ("=", ["sat"])]
    assert text.word_diff_html("a <b>", "a c") == "a <del>&lt;b&gt;</del> <ins>c</ins>"


def test_muted_by():
    assert text.muted_by(["GTA", "crypto"], ["GTA 6 delayed again"]) == "GTA"
    assert text.muted_by(["GTA"], ["Vegtables"]) is None
    # Escaped, so it must not raise. Like \b...\b, a word ending in a symbol never matches.
    assert text.muted_by(["c++"], ["Why C++ matters"]) is None


def test_time_helpers():
    t = gzt.local_hhmm_to_utc("17:15", date(2026, 11, 23))
    assert t == datetime(2026, 11, 23, 23, 15, tzinfo=UTC)
    assert gzt.to_iso(t) == "2026-11-23T23:15:00Z" and gzt.parse_iso("2026-11-23T23:15:00Z") == t
    assert gzt.fmt_hhmm(t) == "17:15" and gzt.long_date(t) == "Monday 23 November 2026"
    assert gzt.local_day_start(t) == datetime(2026, 11, 23, 6, 0, tzinfo=UTC)
    with pytest.raises(ValueError):
        gzt.to_iso(datetime(2026, 1, 1))


# ---- numbers the gate must not mistake for claims, and ones it must still catch

def test_gate_ignores_digits_that_are_part_of_a_name_the_article_uses():
    src = "Xiaomi unveiled the 18 Pro Max. I put the camera to the test in Paris. The Xiaomi 18 Pro Max is a phone."
    f, arts = _gate(src, "I put the camera to the test in Paris", text="The reviewer tested the Xiaomi 18 Pro Max camera in Paris.")
    assert f["dropped"] == [] and len(f["shared"]) == 1


def test_gate_still_drops_a_name_with_digits_the_article_never_uses():
    f, _ = _gate("I put the phone to the test in Paris.", "I put the phone to the test in Paris",
                 text="The reviewer tested the Xiaomi 18 Pro Max in Paris.")
    assert f["shared"] == [] and f["dropped"][0]["why"] == "numbers" and f["dropped"][0]["miss"] == ["18"]


def test_gate_ignores_a_digit_inside_a_name_the_article_uses():
    """The ransomware group "n0n" was read as the number 0, which dropped the story's main sentence."""
    src = "The banks disclosed that a cyberattack exposed customer data. A group called n0n claimed it."
    f, _ = _gate(src, "The banks disclosed that a cyberattack exposed customer data",
                 text="The banks disclosed that an n0n cyberattack exposed customer data.")
    assert f["dropped"] == [] and len(f["shared"]) == 1


@pytest.mark.parametrize("src, text, miss", [
    ("A group called n0n took data.", "The n0n group took 40 files.", ["40"]),            # a real number still counts
    ("A group took data.", "The n0n group took data.", ["0"]),                              # not the article's name
    ("A fine was set. It was US5m in all.", "A fine of US5m was set.", ["5"]),             # money, not a name
])
def test_gate_still_drops_numbers_around_a_name_with_inner_digits(src, text, miss):
    quote = src.split(".")[0]
    f, _ = _gate(src, quote, text=text)
    assert f["shared"] == [] and f["dropped"][0]["miss"] == miss


def test_gate_does_not_treat_a_month_and_day_as_a_name():
    """'November 12' is a date a quote must carry, even though 'November 12' is in the article."""
    src = "Orvane named Quint. The firm said he had resigned on November 12 after the affairs."
    f, _ = _gate(src, "Orvane named Quint", text="Quint resigned on November 12.")
    assert f["shared"] == [] and f["dropped"][0]["miss"] == ["12"]


@pytest.mark.parametrize("quote,text", [
    ("a reward of up to $5m on his head", "The reward was 5,000,000 dollars."),
    ("exposed details of more than 1.5 million individuals", "It exposed details of 1,500,000 people."),
    ("a 2.5 billion fine", "A fine of 2,500,000,000 dollars."),
    ("exposed 1,500,000 people", "It exposed 1.5 million people."),
])
def test_gate_equates_a_figure_with_its_spelled_out_form(quote, text):
    f, _ = _gate(f"Officials said the case involved {quote}.", quote, text=text)
    assert f["dropped"] == [], f


def test_gate_still_drops_a_different_figure():
    f, _ = _gate("The breach exposed more than 1.5 million individuals.", "exposed more than 1.5 million individuals",
                 text="The breach exposed 15,000,000 people.")
    assert f["shared"] == [] and f["dropped"][0]["why"] == "numbers"


@pytest.mark.parametrize("quote,text", [
    ("since the late '60s", "since the late 1960s"),
    ("since the late 1960s", "since the late '60s"),
    ("throughout the ’80s", "throughout the 1980s"),
    ("throughout the ‘90s", "throughout the 1990s"),
    ("throughout the '20s", "throughout the 2020s"),
    ("throughout the 2020s", "throughout the '20s"),
])
def test_gate_equates_a_clipped_decade_with_its_full_form(quote, text):
    f, _ = _gate(f"Officials described the period {quote}.", quote, text=text)
    assert f["dropped"] == [], f


def test_expanded_reads_an_ambiguous_decade_both_ways_but_a_later_one_as_the_past():
    assert verify.expanded("the '20s") == {"20": [{"1920", "2020"}]}
    assert verify.expanded("the '30s") == {"30": [{"1930"}]}


def test_gate_still_drops_a_different_decade():
    f, _ = _gate("Officials described the period since the late '60s.", "since the late '60s",
                 text="since the late 1970s")
    assert f["dropped"] and f["dropped"][0]["why"] == "numbers"


def test_expanded_keeps_a_magnitude_and_a_decade_under_the_same_digits():
    # The digits 60 are a decade and a magnitude in one sentence; neither reading may overwrite the other.
    assert verify.expanded("in the '60s the fund lost 60 million") == {"60": [{"60000000"}, {"1960"}]}


def test_gate_keeps_a_magnitude_beside_a_decade_with_the_same_digits():
    # The decade expansion must not lose the quote's 60 million, so a model writing 60,000,000 still passes.
    src = "In the '60s the fund lost 60 million dollars."
    f, _ = _gate(src, src, text="In the 1960s the fund lost 60,000,000 dollars.")
    assert f["dropped"] == [], f


@pytest.mark.parametrize("quote,text", [
    ("The fund opened in 1960", "The fund lost 60 million in the '60s"),
    ("It cost 5,000,000 dollars", "It cost 5 million dollars, then 5 billion"),
    ("It cost 5,000,000 dollars", "It cost 5 billion, then 5 million dollars"),
])
def test_gate_needs_support_for_every_mention_of_the_same_digits(quote, text):
    f, _ = _gate(f"{quote}.", quote, text=text)
    assert f["dropped"] and f["dropped"][0]["why"] == "numbers", f


@pytest.mark.parametrize("quote,text", [
    ("It cost 5 million dollars", "It cost 5 billion dollars"),
    ("It cost $5 million", "It cost $5bn"),
    ("It cost five million dollars", "It cost 5 billion dollars"),
    ("It cost 5 million dollars", "It cost five billion dollars"),
    ("It cost $5 billion", "It cost $5 trillion"),
    ("It cost 5 million dollars", "It cost 5 million dollars across 5 sites, or 5 billion"),
    ("It has 5 sites", "It raised 5 million dollars"),
    ("It has 5 sites and 8 million users", "It has 5 million users"),
    ("It rose from 900 to 2 million", "It rose from 900 million"),
])
def test_gate_needs_the_whole_figure_not_only_its_digits(quote, text):
    f, _ = _gate(f"{quote}.", quote, text=text)
    assert f["dropped"] and f["dropped"][0]["why"] == "numbers", f


@pytest.mark.parametrize("quote,text", [
    ("It cost $5 million", "It cost 5m dollars"),
    ("It cost $5m", "It cost 5,000,000 dollars"),
    ("It cost 5,000,000 dollars", "It cost $5 million"),
    ("It cost five million dollars", "It cost $5 million"),
    ("It cost $1,500 million", "It cost $1.5 billion"),
    ("It was a $5-million deal", "It was a $5 million deal"),
    ("It cost 5 mln euros", "It cost 5 million euros"),
    ("It cost $3 to $5 billion", "It cost at least $3 billion"),
    ("It cost $3-$5bn", "It cost at least $3 billion"),
    ("It cost between 1.5 and 2 million", "It cost at least 1.5 million"),
    ("It cost 3 or 4 million", "It may have cost 3 million"),
    ("It cost a million dollars", "It cost 1 million dollars"),
    ("The B2B firm lost $7 million", "The B2B firm lost $7 million"),
    ("The firm lost $7 million", "The B2B firm lost $7 million"),
])
def test_gate_accepts_the_same_figure_written_another_way(quote, text):
    src = f"{quote} at the B2B firm."  # the name stands in the article, as it would
    f, _ = _gate(src, quote, text=text)
    assert f["dropped"] == [], f


def test_gate_widens_to_the_sentence_only_when_it_gives_the_whole_figure():
    f, _ = _gate("The firm, with 5 sites, raised $5 billion.", "The firm, with 5 sites",
                 text="The firm raised $5 billion.")
    assert f["dropped"] == [] and f["shared"][0]["q"]["t"].endswith("$5 billion."), f
    f, _ = _gate("The firm, with 5 sites, raised $5 million.", "The firm, with 5 sites",
                 text="The firm raised $5 billion.")
    assert f["dropped"] and f["dropped"][0]["why"] == "numbers", f


def test_3m_is_three_million_but_3_m_is_three_metres():
    # A model writing "3 million" against a quote saying "3M" must not be dropped as a different figure.
    f, _ = _gate("The fund lost $3M last year.", "lost $3M last year", text="The fund lost 3 million dollars.")
    assert f["dropped"] == [], f
    assert verify.expanded("3M") == {"3": [{"3000000"}]}
    assert verify.expanded("$3m") == {"3": [{"3000000"}]}
    assert verify.expanded("3 million") == {"3": [{"3000000"}]}
    assert verify.expanded("3 m") == {} and verify.expanded("3 metres") == {}
    assert figures.parse("a reward", "3M").number == 3_000_000
    assert figures.parse("a length", "3 m").number == 3
    assert figures.parse("a length", "3 metres").number == 3


def test_gate_no_one_is_not_a_number():
    f, _ = _gate("Silence is not proof that nobody is recording.", "Silence is not proof that nobody is recording",
                 text="Silence does not prove no one is recording.")
    assert f["dropped"] == [] and verify.nums_in("no one knew, one another, someone's") == []
    assert sorted(verify.nums_in("one of the five")) == ["1", "5"]  # a real "one" still counts


# ---- the sentence splitter: a full stop that doesn't end a sentence must not cut one

def _sentence(src: str, quote: str) -> str:
    return verify.around(_story(src), {"o": "x", "t": quote})["sentence"]


@pytest.mark.parametrize("sentence,quote", [
    ("The firm paid $1.5 billion for it.", "billion for it"),                                  # decimal
    ("Update to version 1.8.7 or later today.", "or later today"),                             # version number
    ("Clips saved on home.nest.com will be deleted.", "will be deleted"),                      # web address
    ("The mail came from login.example[.]cz last week.", "last week"),                         # defanged address
    ("Tehran blamed U.S. violations of its airspace.", "violations of its airspace"),          # U.S.
    ("The U.S. Senate seat flipped on Tuesday.", "flipped on Tuesday"),                        # U.S. + a name
    ("Critics faulted Gov. Lena Voss on Monday.", "on Monday"),                             # title
    ("Turek backs Rep. Dana Whitfield for the job.", "for the job"),                             # title
    ("Dr. J. D. Smith and Mr. Quint testified.", "testified"),                                 # title, initials
    ("President BEATRIX J. KWAN signed it.", "signed it"),                                     # initial, all caps
    ("The court paused it on Nov. 14, a day early.", "a day early"),                           # month before a day
    ("Tides peak through 4 p.m. Thursday in the city.", "in the city"),                        # p.m. + weekday
    ("Acme Inc. Chief Executive Jo Park resigned.", "resigned"),                               # Inc. + a name
    ("He lives on St. Mark's Place now.", "Place now"),                                        # St.
    ("Vantor folded it in... and Pico OS kept it.", "and Pico OS kept it"),                             # lowercase follows
    ("“Is it safe?” he asked the board.", "Is it safe"),                                       # quoted question
    ("The vendor, Yahoo! and others, declined.", "declined"),                                  # lowercase follows
])
def test_splitter_keeps_a_sentence_whole(sentence, quote):
    assert _sentence(f"Earlier text here. {sentence} Later text here.", quote) == sentence


@pytest.mark.parametrize("first,second", [
    ("Talks were held in the U.S.", "The next round is in May."),                # abbreviation ends the sentence
    ("It was bought by Acme Inc.", "He declined to comment."),
    ("The office closes at 5 p.m.", "“We will reopen Monday,” a sign reads."),    # ...before a quote
    ("He said “we won.”", "Then he left the room."),                             # closing quote stays with first
    ('She called it "a mistake."', "Nobody replied to her."),
    ("The review is done (see the report.)", "A vote follows next week."),
    ("Is it over?", "Officials would not say."),
    ("She used to run a Chick-fil-A.", "Her shop closed last year."),                # not an initial
    ("They paid in 2025.", "iPhone sales then rose sharply."),                   # a name that starts lowercase
])
def test_splitter_still_ends_a_sentence(first, second):
    src = f"{first} {second}"
    assert _sentence(src, first.split()[1] + " " + first.split()[2].strip(".?)\"”")) == first
    assert _sentence(src, " ".join(second.split()[1:3]).strip(".?,”")) == second


def test_splitter_ends_a_sentence_at_a_line_break():
    assert _sentence("A heading with no stop\nthe body starts here.", "body starts here") == "the body starts here."


def test_gate_widens_across_a_decimal_to_the_whole_sentence():
    src = "The fine was levied on a firm with $201.5 billion in sales, up 4% on the year."
    f, _ = _gate(src, "The fine was levied on a firm", text="The firm's sales rose 4%.")
    assert f["dropped"] == [] and f["shared"][0]["q"]["t"] == src


def test_gate_does_not_widen_into_the_next_sentence_after_an_abbreviation():
    f, _ = _gate("The firm is based in the U.S. The fine was 40 million dollars.", "The firm is based in the U.S",
                 text="The U.S. firm was fined 40 million dollars.")
    assert f["shared"] == [] and f["dropped"][0]["why"] == "numbers"


def test_gate_finds_attribution_on_the_far_side_of_an_abbreviation():
    """"according to" at the start of the sentence was lost when the splitter cut at "Gov."."""
    src = "According to the office of Gov. Lena Voss, the plant is safe."
    f, _ = _gate(src, "the plant is safe", text="The plant is safe.")
    assert f["shared"] == [] and f["moved"] == 1 and f["claims"][0]["sentence"] == src


def test_gate_judges_attribution_on_the_whole_sentence_once_a_quote_is_widened_to_it():
    src = ("The research group said it investigated a 2026 break-in at a U.S. company in which the intruder "
           "used a staff directory taken from an earlier attack in late 2025.")
    f, arts = _gate(src, "used a staff directory taken from an earlier attack", text="The 2026 intruder used a staff directory.")
    assert f["shared"] == [] and f["moved"] == 1 and f["claims"][0]["q"]["t"] == src
    # and the same row, checked again on the widened quote, gets the same answer
    assert verify.check_row({"t": "The 2026 intruder used a staff directory.", "q": {"o": "x", "t": src}}, "unique", arts)[0] == "moved"


def test_run_warnings_are_plain_text_without_repeats():
    from gz import repo
    got = repo.run_warnings(['<span class="e">error</span> Associated Press: HTTP 503', "<b>2</b> failed &amp; skipped",
                             '<span class="e">error</span> Associated Press: HTTP 503', "  "])
    assert got == ["Associated Press: HTTP 503", "2 failed & skipped"]
