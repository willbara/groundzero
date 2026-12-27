"""The story summary (summary.py): a written sentence is shown only if plain code finds everything in it in the one
line it shortens, and no piece of news is told twice. Cases are from the tuning set and the two held-out sets. The model
is a stand-in."""
from __future__ import annotations

import asyncio
import copy
import hashlib
import sqlite3
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from test_groupcheck import ARTS, built

from gz.llm.api import ApiChat
from gz.llm.client import LLMError
from gz.pipeline import groupcheck, shorten, summary
from gz.pipeline.verify import check_lines
from scripts.summary_test import keep_pool, metadata_pool, prior_stories


def L(t: str, o: str = "a", k: str = "voice", who: str | None = None, a: int = 1) -> dict:
    x = {"o": o, "a": a, "f": "text", "s": 0, "e": len(t), "t": t, "k": k}
    return {**x, "who": who} if who else x


def fails(text: str, line: dict) -> str:
    return shorten.fails(text, line)


# ── the check, one sentence against its line ─────────────────────────────────

def test_a_faithful_shortening_passes():
    line = L("Rafe Collins, a founding member of one of the most influential bands, known for their soaring harmonies, "
             "the Harbor Four, has died at age 85.")
    assert fails("Rafe Collins, a founding member of the Harbor Four, has died at age 85.", line) == ""


def test_curly_and_straight_apostrophes_are_the_same_word():
    line = L("Mossgate Games has explained why you can’t visit casinos in Hollow Tide.")
    assert fails("Mossgate Games has explained why you can't visit casinos in Hollow Tide.", line) == ""


def test_an_invented_middle_initial_fails():
    line = L("Arlo Pruitt filed a petition, which U.S. District Judge Leon Marsden granted on Monday.")
    assert fails("U.S. District Judge Leon W. Marsden granted a petition filed by Arlo Pruitt.", line) == \
        "name not in its line"


def test_a_name_filled_in_for_there_fails():
    line = L("Tuesday’s high tide there reached just over 10 feet, the second highest on record.")
    assert fails("Tuesday's high tide in Port Sable reached just over 10 feet.", line) == "name not in its line"


def test_the_publication_time_written_as_a_fact_fails():
    line = L("After some teasing, we finally have a trailer for the next Orvane Quest film, Lantern.")
    assert fails("Gridlock published a trailer for the next Orvane Quest film, Lantern, on Mar 9, 11:28 AM.",
                 line) != ""


def test_an_invented_purpose_fails():
    line = L("Keyvault has since lengthened the code from six digits to ten alphanumeric characters.")
    assert fails("Keyvault lengthened the code from six digits to ten characters to prevent phishing.", line) == \
        "word not in its line"


def test_a_number_not_in_the_line_fails():
    assert fails("About 41,000 homes lost power.", L("About 40,000 homes lost power overnight.")) == \
        "number not in its line"


def test_a_dropped_hedge_on_the_kept_part_fails():
    line = L("Kestrel Labs is set to be sentenced next September and could face billions of dollars in penalties.")
    assert fails("Kestrel Labs faces billions of dollars in penalties.", line) == "hedge dropped"
    assert fails("Kestrel Labs is set to be sentenced next September.", line) == ""  # the hedged part left out


def test_a_dropped_negation_on_the_kept_part_fails():
    line = L("The postponement was not due to any safety or security incidents.")
    assert fails("The postponement was due to safety incidents.", line) == "negation dropped"
    line = L("It hasn’t offered any information about the breach, but Harbor Registry has taken some systems offline.")
    assert fails("Harbor Registry has taken some systems offline.", line) == ""


def test_a_time_bound_survives_shortening_and_saved_card_rechecks():
    line = L("Orvane will not open the new station until June, after the ceremony in May.")
    wrong = "Orvane will open the new station in May."
    assert fails(wrong, line) == "time bound changed"
    assert fails("Orvane will open the new station in June.", line)
    assert fails("Orvane will not open the new station until May.", line)
    assert fails(line["t"], line) == ""
    assert fails(wrong, L(line["t"].replace("will not", "won’t")))
    other = L("The city approved the construction budget on Friday.", "b", a=2)
    card = build(reply((1, wrong), (2, other["t"])), lines(line, other), title="Orvane station")
    assert card["sentences"][0]["by"] == "outlet"
    assert card["sentences"][0]["text"] == line["t"]
    card["sentences"][0].update(text=wrong, by="model")
    f = {"unique": [{"lines": [line]}, {"lines": [other]}], "summary": card}
    summary.recheck(f)
    assert f["summary"]["form"] == "picked"


def test_a_bounded_date_can_lose_a_trailing_aside_but_no_part_of_the_date():
    kept = "Orvane will not open the new station until June 18, 2031."
    line = L(kept[:-1] + ", after the ceremony in May.")
    assert fails(kept, line) == ""
    assert fails(kept.replace(", 2031", ""), line) == "time bound changed"
    assert fails(kept, L(kept[:-1] + ", unless the permit arrives early.")) == "time bound changed"
    other = L("The city approved the construction budget on Friday.", "b", a=2)
    card = build(reply((1, kept), (2, other["t"])), lines(line, other), title="Orvane station")
    assert card["sentences"][0]["text"] == kept
    f = {"unique": [{"lines": [line]}, {"lines": [other]}], "summary": card}
    summary.recheck(f)
    assert f["summary"]["form"] == "written"


def test_a_dateline_is_not_a_changed_time_bound():
    kept = "Orvane will not open the new station until June 18, 2031."
    line = L("PORT LIRREN — " + kept)
    assert fails(kept, line) == ""
    assert fails("Orvane will open the new station in June.", line) == "time bound changed"
    other = L("The city approved the construction budget on Friday.", "b", a=2)
    card = build(reply((1, kept), (2, other["t"])), lines(line, other), title="Orvane station")
    card["form"] = "written"
    card["sentences"][0].update(text=summary.clean(line["t"]), by="outlet")
    f = {"unique": [{"lines": [line]}, {"lines": [other]}], "summary": card}
    summary.recheck(f)
    assert f["summary"]["form"] == "written"


def test_periods_inside_a_line_do_not_hide_a_date_change():
    for action in ("reopen its U.S. office", "put $3.2 million into the station"):
        line = L(f"Orvane will not {action} until June, after the ceremony in May.")
        assert fails(f"Orvane will not {action} until May.", line) == "time bound changed"


def test_an_added_negation_or_hedge_fails():
    line = L("The council voted to close the pool.")
    assert fails("The council did not vote to close the pool.", line) == "negation added"
    assert fails("The council may vote to close the pool.", line) == "hedge added"


def test_a_claim_must_keep_its_speaker():
    line = L("Rafe Collins died on Saturday aged 85, his publicist Dana Whitlock said.", k="claim", who="Dana Whitlock")
    assert fails("Rafe Collins died on Saturday aged 85.", line) == "claim written as fact"
    assert fails("His publicist Dana Whitlock said Rafe Collins died on Saturday aged 85.", line) == ""


def test_naming_the_right_person_does_not_make_them_the_speaker():
    line = L("Ana Ruiz said Miguel Reyes knew about the repairs.", k="claim", who="Ana Ruiz")
    swapped = "Miguel Reyes said Ana Ruiz knew about the repairs."
    assert fails(swapped, line) == "claim written as fact"

    other = L("The pool will open in June.", "b", a=2)
    f = {"unique": [{"lines": [other]}], "claims": [{"lines": [line]}], "summary": {
        "v": summary.VERSION, "form": "written", "lines": [line, other],
        "sentences": [{"text": swapped, "from": 0}, {"text": other["t"], "from": 1}],
    }}
    summary.recheck(f)
    assert f["summary"]["form"] == "picked"
    assert [x["t"] for x in f["summary"]["lines"]] == [line["t"], other["t"]]


def test_the_page_turns_saved_headline_prose_into_picked():
    headline = {**L("Council votes to close the pool", "a"), "f": "title"}
    body = L("The council voted 5-2 to close the Elm Street pool.", "b", a=2)
    f = {"shared": [{"lines": [headline, body]}], "unique": [], "claims": [], "summary": {
        "v": summary.VERSION, "form": "written", "lines": [headline, body],
        "sentences": [{"text": "Council votes to shut the pool.", "from": 0}, {"text": body["t"], "from": 1}],
    }}
    summary.recheck(f)
    assert f["summary"]["form"] == "picked"
    assert [x["t"] for x in f["summary"]["lines"]] == [headline["t"], body["t"]]


def test_a_place_qualifier_must_belong_to_the_speaker_in_both_sentences():
    line = L("Mayor Ana Ruiz of Springfield said Miguel Reyes knew about the repairs.", k="claim", who="Ana Ruiz")
    assert fails("Mayor Ana Ruiz of Springfield said Reyes knew about the repairs.", line) == ""
    assert not shorten.keeps_speaker("Miguel Reyes said Mayor Ana Ruiz of Springfield knew about the repairs.", line)
    assert not shorten.keeps_speaker("Mayor Ana Ruiz of Springfield said Reyes knew, but Miguel Reyes denied it.", line)
    assert not shorten.keeps_speaker("Springfield said Reyes knew about the repairs.", line)


def test_a_speaker_title_from_the_claim_counts_as_in_the_line():
    line = L("Irani also claimed Iran’s navy had fired missiles at the carrier.", k="claim",
             who="Rear Adm. Dara Irani")
    assert fails("Rear Adm. Dara Irani claimed Iran's navy had fired missiles at the carrier.", line) == ""


def test_dropping_according_to_fails():
    line = L("Almost 700,000 customers were still without power, according to PowerOutage.us.")
    assert fails("Almost 700,000 customers were still without power.", line) == "attribution dropped"


def test_a_quote_must_be_in_the_line():
    line = L("With “Hollow Tide” fever in full gear, the soundtrack debuted at No. 1.")
    assert fails('"Hollow Tide: The Album" debuted at No. 1.', line) != ""


def test_too_long_fails():
    line = L(" ".join(["word"] * 50))
    assert fails(" ".join(["word"] * 41), line) == "too long"


def test_a_plan_told_as_done_fails():
    # held-out set 1: "a judge sentences him in October 2027" became "A judge sentenced"
    line = L("Pruitt is staring down roughly 2.5 years behind bars when a judge sentences him in October 2027.")
    assert fails("A judge sentenced Pruitt to roughly 2.5 years behind bars in October 2027.", line) == \
        "not said to have happened"
    assert fails("Acme sold its stores.", L("Acme agreed to sell its stores.")) == "not said to have happened"
    assert fails("Acme raised prices in May.", L("Acme will raise prices in May.")) == "not said to have happened"
    # these did happen
    assert fails("Skylark canceled 250 flights.", L("The outage forced Skylark to cancel 250 flights.")) == ""
    assert fails("Teams sent a command Monday.", L("The end came Monday, when teams sent a command.")) == ""


def test_a_place_nearby_is_not_the_place():
    line = L("Orb Works has unveiled plans for a venue adjacent to its Epic Park site.")
    assert fails("Orb Works unveiled plans for a venue at Epic Park.", line) == "place changed"


def test_a_sentence_cut_off_fails():
    assert fails("The maps address a Supreme Court ruling, Ardmore v.",
                 L("The maps address a Supreme Court ruling, Ardmore v.")) == "cut off"
    line = L("Lee, 19, was charged with tampering; Ray, 20, and Kim, 21, were charged with giving false information.")
    assert fails("Lee, 19, was charged with tampering; Ray, 20, and", line) == "cut off"
    assert fails('The king told the government to carry on," a statement said.',
                 L('The king told the government to carry on," a statement said.')) == "cut off"


def test_the_speakers_own_words_outside_the_quote_marks_fail():
    line = L('Ruiz said, "the people see this award to me as a win."', k="claim", who="Ana Ruiz")
    assert fails("Ruiz said the people see this award to me as a win.", line) == "whose words is lost"
    assert fails('Ruiz said, "the people see this award to me as a win."', line) == ""


def test_a_dropped_condition_or_limit_fails():
    assert fails("The office will close in May.", L("The office will close in May unless the council votes to fund it.")) \
        == "condition dropped"
    line = L("The state must pledge that it will not oppose projects based on the companies behind them.")
    assert fails("The state must pledge that it will not oppose projects.", line) == "condition dropped"


def test_the_same_fact_in_another_spelling_passes():
    line = L("On Dec. 6, U.S. exports fell 4 percent to $5bn, the agency said.")
    assert fails("The agency said US exports fell 4% to $5 billion on December 6.", line) == ""
    assert fails("The agency said US exports fell 4% to $6 billion on December 6.", line) == "number not in its line"


def test_a_name_in_full_comes_from_the_storys_other_lines():
    line, other = L("Marsden granted the petition on Monday."), L("Judge Leon Marsden heard the case.", "b")
    text = "Leon Marsden granted the petition on Monday."
    assert fails(text, line) == "name not in its line"
    assert shorten.fails(text, line, shorten.full_names([line, other])) == ""


def test_a_dropped_source_is_put_back():
    line = L("Home sales fell 6.2% last month, the Realtors Association said.")
    assert fails("Home sales fell 6.2% last month.", line) == "attribution dropped"
    assert shorten.credited("Home sales fell 6.2% last month.", line) == line["t"]


def test_a_lost_nearly_or_at_least_is_put_back():
    line = L("Programs covered by the bill are projected to cost nearly $1.4 trillion over 10 years.")
    assert fails("The bill is projected to cost $1.4 trillion over 10 years.", line) == "amount changed"
    whole = shorten.with_limits("The bill is projected to cost $1.4 trillion over 10 years.", line)
    assert whole == "The bill is projected to cost nearly $1.4 trillion over 10 years." and fails(whole, line) == ""
    killed = L("The strikes killed at least two people in the capital, and at least two people were killed in the east.")
    assert shorten.with_limits("Two people were killed in the capital.", killed) == "At least two people were killed in the capital."


def test_an_amount_given_both_ways_or_as_exact_is_left_alone():
    both = L("The fund raised $5 million, just over $5 million with interest.")
    assert shorten.with_limits("The fund raised $5 million.", both) == "The fund raised $5 million."
    assert fails("The fund raised over $5 million.", L("The fund raised $5 million.")) == "amount changed"
    assert fails("The plan runs 10 years.", L("The plan runs over 10 years.")) == ""  # a span of time


def test_the_thing_a_line_says_only_might_be_is_not_told_as_wanted():
    line = L("Sam Orr has called for the government to expand its oversight of AI, claiming that a new federal agency "
             "might be needed.")
    assert fails("Sam Orr called for a new federal agency.", line) == "hedge dropped"
    assert fails("Sam Orr called for the government to expand its oversight of AI.", line) == ""


def test_it_does_not_become_a_name_the_line_gives_later():
    line = L("Doomsday is only barely trailing it in an era where it is competing during its opening weekend against Dune 3.")
    assert fails("Doomsday is only barely trailing Dune 3.", line) == "name the line leaves open"
    before = L("Tesla built the van in Austin, and dealers sold it for $29,000.")
    assert fails("Tesla built the van in Austin.", before) == ""


def test_a_line_is_overtaken_once_the_story_says_it_happened_or_was_called_off():
    sign = "President Ana Ruiz is expected to sign the farm bill into law on Wednesday."
    assert shorten.overtaken(sign, ["Ruiz signs farm bill, delaying cuts"])
    assert shorten.overtaken("The king and Queen Clara will attend the Christmas service in Norfolk.",
                             ["Queen Clara to miss Christmas Day church service as she recovers from flu"])
    for later in ("Ruiz to sign farm bill", "Ruiz signs trade deal", "Senate signs off farm bill", "Ruiz may sign farm bill"):
        assert not shorten.overtaken(sign, [later]), later
    assert not shorten.overtaken("Ruiz signed the farm bill.", ["Ruiz signs farm bill"])
    assert not shorten.overtaken("Acme will let schools turn off AI in search.", ["Acme lets schools turn off AI in search"])
    assert not shorten.overtaken("Acme will release Widget 28 in May.", ["Acme releases Widget 27 early"])


def test_the_model_is_not_given_a_line_the_story_has_moved_on_from():
    f = {"unique": [{"lines": [dict(L("Ruiz is expected to sign the farm bill on Wednesday.", o=o, a=a))]}
                    for o, a in (("a", 1), ("b", 2))]}
    at = datetime(2026, 12, 23, 9, tzinfo=UTC)
    arts = [SimpleNamespace(id=1, at=at, title="Farm bill nears the finish"),
            SimpleNamespace(id=2, at=at + timedelta(hours=2), title="What the farm bill does")]
    assert [x["o"] for x in summary.lines_of(f, arts)] == ["a", "b"]
    arts[1].title = "Ruiz signs farm bill"
    assert summary.lines_of(f, arts) == []
    arts[1].at = at - timedelta(days=1)  # an older headline says nothing about it
    assert [x["o"] for x in summary.lines_of(f, arts)] == ["a"]


def test_lost_commas_come_back_from_the_line():
    line = L("The state will rescind, void, and nullify the plans.")
    assert shorten.with_commas("The state will rescind void and nullify the plans.", line) == line["t"]
    quoted = L('Mills called the panel, "a joke," and left.')
    assert shorten.with_commas("Mills called the panel a joke and left.", quoted) == "Mills called the panel a joke and left."
    title = L('He wrote a memoir, "Spare," in 2023.')
    assert shorten.with_commas("He wrote a memoir Spare in 2023.", title) == "He wrote a memoir, Spare, in 2023."
    aside = L("Vela, the video company, is closing.")  # the comma that closed an aside is not wanted
    assert shorten.with_commas("The company is closing.", aside) == "The company is closing."


# ── the card ─────────────────────────────────────────────────────────────────

def lines(*xs: dict) -> list[dict]:
    return [{**x, "others": x.get("others", [])} for x in xs]


LINES = lines(L("The council voted 5-2 on Tuesday to close the Elm Street pool.", "a", "matched"),
              L("The council said the site could reopen as a park next year.", "b", a=2),
              L("Repairs would have cost $1.2 million, Mayor Ana Ruiz said.", "b", "claim", "Ana Ruiz", a=2),
              L("The pool opened in 1962.", "a"),
              L("Swimmers held a small protest outside the pool on Wednesday evening.", "c", a=3))
VOTE = "The council voted 5-2 on Tuesday to close the Elm Street pool."
COST = "Mayor Ana Ruiz said repairs would have cost $1.2 million."


def reply(*items) -> dict:
    """Facts drafted by the model: (line or lines, sentence)."""
    return {"summary": [{"fact": t[:20], "lines": [n] if isinstance(n, int) else list(n), "text": t} for n, t in items]}


def build(data, pool=LINES, repeats=(), title="Council votes to close Elm Street pool") -> dict:
    """The card, with a repeat check that names the pairs of sentences in `repeats`."""
    async def check(texts):
        return next(((i, j) for i, a in enumerate(texts) for j, b in enumerate(texts) if i < j and (a, b) in repeats), None)
    return asyncio.run(summary.build(data, pool, title, check))


def texts(card: dict) -> list[str]:
    return [x["text"] for x in card["sentences"]]


def test_a_card_that_passes_is_written():
    s = build(reply((1, VOTE), (3, COST)))
    assert s["form"] == "written" and s["fail"] == "" and texts(s) == [VOTE, COST]
    assert [x["from"] for x in s["sentences"]] == [0, 1] and [x["o"] for x in s["lines"]] == ["a", "b"]
    assert {x["by"] for x in s["sentences"]} == {"model"}
    assert all("others" not in x for x in s["lines"])  # what the builder chose from is not saved


def test_a_failed_sentence_gives_way_to_the_outlets_own():
    s = build(reply((1, VOTE), (2, "The council said the site will reopen as a park.")))  # hedge dropped
    assert s["dropped"][0]["fail"] == "hedge dropped"
    assert texts(s) == [VOTE, LINES[1]["t"]] and [x["by"] for x in s["sentences"]] == ["model", "outlet"]


def test_an_outlets_sentence_with_an_open_it_does_not_replace_a_refused_one():
    line = L("Doomsday is only barely trailing it while it is competing during its opening weekend against Dune 3.")
    s = build(reply((1, VOTE), (4, "Doomsday is only barely trailing Dune 3."), (2, LINES[1]["t"])), [*LINES[:3], *lines(line)])
    assert not any("Doomsday" in t for t in texts(s)) and s["dropped"][0]["fail"] == shorten.OPEN


def test_a_failed_sentence_may_be_supported_by_another_line_of_the_same_fact():
    pool = lines(L("The council shut the pool after a long debate.", "a", "matched"),
                 L("Ardmore council members voted 5-2 to close the pool on Tuesday.", "b", a=2), LINES[4])
    s = build(reply(((1, 2), "Ardmore council members voted 5-2 to close the pool."), (3, LINES[4]["t"])), pool)
    assert texts(s)[0] == "Ardmore council members voted 5-2 to close the pool." and s["lines"][0]["o"] == "b"


def test_a_sentence_is_not_moved_to_a_line_that_only_shares_its_words():
    # held-out set 1: "leaked the day before the show" was cited to a line that says "that morning ... the show"
    pool = lines(L("A trailer appeared online.", "a", "matched"),
                 L("Before the show, days after images leaked, the store posted the trailer the same day.", "b", a=2))
    s = build(reply(((1, 2), "The trailer leaked days before the show.")), pool)
    assert "The trailer leaked days before the show." not in texts(s)


def test_a_repeat_is_left_out_and_a_spare_takes_its_place():
    park, protest = LINES[1]["t"], LINES[4]["t"]
    s = build(reply((1, VOTE), (3, COST), (2, park), (5, protest)), repeats={(VOTE, COST)})
    assert texts(s) == [VOTE, park, protest]
    assert s["dropped"][-1]["fail"] == f"repeats: {VOTE}"


def test_a_sentence_left_out_as_a_repeat_does_not_come_back_as_filler():
    pool = lines(L("The council voted 5-2 on Tuesday to close the Elm Street pool.", "a", "matched"),
                 {**L("Elm Street pool will shut, the council decided on Tuesday night.", "b", "matched", a=2)})
    pool[0]["others"] = [pool[1]]
    s = build(reply((1, VOTE), (2, pool[1]["t"])), pool[:2], repeats={(VOTE, pool[1]["t"])})
    assert s["lines"] == []  # nothing else to show: no card


def test_the_fourth_fact_is_a_spare():
    s = build(reply((1, VOTE), (3, COST), (2, LINES[1]["t"]), (5, LINES[4]["t"])))
    assert len(s["sentences"]) == summary.SHOW == 3


def test_the_first_sentence_stands_by_itself():
    pool = lines(L("The firings were announced in May.", "a", "matched"),
                 L("Ardmore Airport fired two controllers in May for leaving early.", "b", "matched", a=2))
    s = build(reply((1, pool[0]["t"]), (2, pool[1]["t"])), pool, title="Ardmore Airport fires two controllers")
    assert texts(s) == [pool[1]["t"], pool[0]["t"]]
    for t in ("The firings were announced in a memo.", "Two are expected to have a bent display.",
              "However, Acme said no.", 'The statement continues: "Acme said no."', "As for Acme, it plans a watch.", "In each case Acme is named."):
        assert not summary.leads(t, set()), t
    for t in ("The federal government fired two controllers.", "The lawsuit against Acme was dropped.", "Acme said no."):
        assert summary.leads(t, set()), t


def test_one_outlet_takes_a_line_from_another():
    s = build(reply((1, VOTE), (4, "The pool opened in 1962.")))
    assert {x["o"] for x in s["lines"]} == {"a", "b"} and s["sentences"][-1]["by"] == "outlet"
    assert build(reply((1, VOTE), (2, LINES[3]["t"])), [LINES[0], LINES[3]])["lines"] == []  # no other outlet: no card


def test_a_line_may_tell_a_second_fact_but_not_the_same_one():
    both = L("Acme will move How to Fly to May 21, replacing the romcom Hooked, which has no date now.", "a", "matched")
    pool = lines(both, LINES[4])
    s = build(reply((1, "Acme will move How to Fly to May 21."), (1, "Hooked, the romcom, has no date now."),
                    (2, LINES[4]["t"])), pool, title="Acme moves How to Fly")
    assert len(s["sentences"]) == 3
    s = build(reply((1, "Acme will move How to Fly to May 21."), (1, "Acme will move How to Fly."), (2, LINES[4]["t"])), pool)
    assert s["dropped"][0]["fail"] == "line used twice"


def test_a_headline_shortened_as_prose_is_never_written():
    headline = {**L("Council votes to close the Elm Street pool", "a"), "f": "title"}
    pool = lines(headline, *LINES[1:])
    s = build(reply((1, "Council votes to close the pool."), (2, LINES[1]["t"]), (5, LINES[4]["t"])), pool)
    assert s["dropped"][0]["fail"] == "headline used as prose" and "Council votes to close the pool." not in texts(s)
    assert texts(build(reply((1, headline["t"]), (2, LINES[1]["t"])), pool))[0] == headline["t"]  # whole: the outlet's own


def test_a_malformed_draft_never_generates_a_card_from_unselected_lines():
    for data in (None, [], {"summary": "x"}, {"summary": [1, None]}, {"summary": [{"lines": [True, 99], "text": "x"}]},
                 {"summary": [{"lines": "1", "text": "x"}]}):
        s = build(data)
        assert s["lines"] == [] and s["error"]


# ── the list the model chooses from ─────────────────────────────────────────

def test_no_outlet_fills_the_list_the_model_chooses_from():
    arts = [SimpleNamespace(id=n, title="", at=datetime(2026, 12, 1, tzinfo=UTC) + timedelta(hours=n)) for n in range(1, 41)]
    unique = [{"lines": [{"o": "a", "a": n, "f": "text", "s": 0, "e": 9, "t": f"A says {n}.", "q": "x"}]}
              for n in range(1, 9)]
    unique += [{"lines": [{"o": "b", "a": 20 + n, "f": "text", "s": 0, "e": 9, "t": f"B says {n}.", "q": "x"}]}
               for n in range(1, 3)]
    got = summary.lines_of({"shared": [], "unique": unique, "claims": []}, arts)
    assert sorted(x["o"] for x in got) == ["a"] * summary.PER_OUTLET + ["b"] * 2
    assert [x["t"] for x in got if x["o"] == "a"] == ["A says 1.", "A says 2.", "A says 3."]  # the earliest


def test_a_match_is_shown_to_the_model_by_its_clearest_sentence():
    arts = [SimpleNamespace(id=n, title="", at=datetime(2026, 12, n, tzinfo=UTC)) for n in (1, 2, 3)]
    title = {**L("Council votes", "a"), "f": "title"}
    leaning = L("But it voted to close the pool.", "b", a=2)
    clear = L("The council voted to close the pool.", "c", a=3)
    got = summary.lines_of({"shared": [{"lines": [title, leaning, clear]}]}, arts)
    assert [x["t"] for x in got] == [clear["t"]] and [x["t"] for x in got[0]["others"]] == [title["t"], leaning["t"]]


# ── the repeat check ─────────────────────────────────────────────────────────

class Judge:
    """Lists the sentences in `listed` as one fact, and answers "same news" by the first sentence given."""

    def __init__(self, listed: set[str], same: dict[str, bool]):
        self.listed, self.same, self.calls = listed, same, 0

    async def chat(self, messages, **kw):
        self.calls += 1
        rows = [ln.split(". ", 1)[1] for ln in messages[1]["content"].splitlines()]
        if messages[0]["content"] == groupcheck.PROMPT:
            return SimpleNamespace(data={"fact": "x", "state_it": [n for n, t in enumerate(rows, 1) if t in self.listed]})
        return SimpleNamespace(data={"first": "x", "second": "x", "same": self.same[rows[0]]})


def test_a_repeat_needs_every_answer_to_agree():
    a, b, c = "Acme sold its stores.", "Acme has sold the stores.", "Prices rose."
    for listed, same, want, calls in (({a, b}, {a: True, b: True}, (0, 1), 4), ({a, b}, {a: True, b: False}, None, 4),
                                      ({a, b}, {a: False, b: True}, None, 3), ({a}, {}, None, 1)):
        judge = Judge(listed, same)
        asked: dict = {}
        check = summary.repeat_check(judge, asyncio.Semaphore(1), asked)
        assert asyncio.run(check([a, b, c])) == want and judge.calls == calls
        assert asyncio.run(check([a, b, c])) == want and judge.calls == calls  # the answers are kept


# ── the call, and the page ───────────────────────────────────────────────────

# The three outlets' lines are one match, which the group check has not approved, so each is a voice of its own.
TWO = reply((1, "The river dam broke on Sunday."), (2, "A dam on the river broke Sunday."))


class Model:
    def __init__(self, data=None, fail=False):
        self.data, self.fail, self.calls = data, fail, []

    async def chat(self, messages, **kw):
        self.calls.append((messages, kw))
        if self.fail:
            raise LLMError("down")
        if messages[0]["content"] == groupcheck.PROMPT:  # the repeat check: no two sentences state one fact
            return SimpleNamespace(data={"fact": "x", "state_it": [1]})
        return SimpleNamespace(data=self.data)


def make(model, saved=lambda key: None) -> dict:
    return asyncio.run(summary.make(model, built(), ARTS, "Dam breaks", {"a": "A", "b": "B", "c": "C"},
                                    asyncio.Semaphore(1), "m", saved))[0]


def test_the_same_lines_reuse_the_saved_reply():
    m = Model(TWO)
    first, new = asyncio.run(summary.make(m, built(), ARTS, "Dam breaks", {"a": "A", "b": "B", "c": "C"},
                                          asyncio.Semaphore(1), "m"))
    store = {new[0]: {"data": new[2]}}
    again = make(Model(fail=True), saved=store.get)
    assert again == first and len(m.calls) == 2  # the draft and one question of the repeat check


def test_an_old_cache_reuses_the_draft_but_checks_the_verdict_again():
    first, new = asyncio.run(summary.make(Model(TWO), built(), ARTS, "Dam breaks", {"a": "A", "b": "B", "c": "C"},
                                          asyncio.Semaphore(1), "m"))
    legacy = {"draft": new[2]["draft"], "asked": new[2]["checked"]}
    model = Model(fail=False)
    assert make(model, saved={new[0]: {"data": legacy}}.get) == first
    assert [messages[0]["content"] for messages, _ in model.calls] == [groupcheck.PROMPT]


def test_the_model_gets_the_cards_lines_and_nothing_else():
    m = Model(TWO)
    s = make(m)
    user = m.calls[0][0][1]["content"]
    assert user.splitlines()[0] == "Story: Dam breaks"
    assert "1. A · published" in user and "The river dam broke on Sunday." in user
    assert "900 people" not in user  # article text that is not a line
    assert m.calls[0][1]["no_think"] is True and m.calls[0][1]["temperature"] == 0.0
    assert s["form"] == "written"


def test_drafting_first_and_finishing_later_gives_the_same_card():
    names = {"a": "A", "b": "B", "c": "C"}

    async def halves():  # as a run does it: every draft, then every repeat check
        m, sem = Model(TWO), asyncio.Semaphore(1)
        drafts = [await summary.draft(m, built(), ARTS, "Dam breaks", names, sem, "m") for _ in range(2)]
        return [(await summary.finish(m, d, sem))[0] for d in drafts]
    assert asyncio.run(halves()) == [make(Model(TWO))] * 2


async def test_malformed_replies_are_never_cached_or_used_to_drop_a_sentence():
    class BadReply(Model):
        async def chat(self, messages, **kw):
            return SimpleNamespace(data=self.data[messages[0]["content"]])

    both = {"fact": "dam broke", "state_it": [1, 2]}
    for draft, group, verdict in (({}, both, {}), (TWO, {}, {}), (TWO, both, {}),
                                  (TWO, both, {"first": "a", "second": "b", "same": "false"}),
                                  (TWO, both, {"first": "a", "second": " ", "same": True}),
                                  (TWO, {**both, "fact": ""}, {"first": "a", "second": "b", "same": True})):
        chat = BadReply({summary.PROMPT: draft, groupcheck.PROMPT: group, summary.NEWS_PROMPT: verdict})
        s, save = await summary.make(chat, built(), ARTS, "Dam breaks", {}, asyncio.Semaphore(1))
        assert s["lines"] == [] and s["error"] and save is None


async def test_a_clear_no_match_still_keeps_both_sentences():
    class NoMatch:
        async def chat(self, messages, **kw):
            assert messages[0]["content"] == groupcheck.PROMPT
            return SimpleNamespace(data={"fact": "", "state_it": []})

    asked = {}
    check = summary.repeat_check(NoMatch(), asyncio.Semaphore(1), asked)
    assert await check(["The dam broke.", "A new bridge opened."]) is None
    assert list(asked.values()) == [{"listed": []}]


def test_a_failed_call_is_no_card():
    s = make(Model(fail=True))
    assert s["lines"] == [] and "down" in s["error"]


def checked(f: dict) -> dict:
    f = check_lines(copy.deepcopy(f), ARTS, require_check=True, verify_rows=False)
    summary.recheck(f)
    return f


def test_the_page_keeps_a_summary_whose_lines_it_still_shows():
    f = built()
    f["summary"] = make(Model(TWO))
    out = checked(f)["summary"]
    assert out["form"] == "written" and len(out["lines"]) == 2
    assert set(out) == {"form", "lines", "sentences"}  # nothing for checking reaches the page
    assert all(x["m"] == [x["o"]] for x in out["lines"])


def test_the_page_drops_a_line_it_no_longer_shows():
    f = built()
    f["summary"] = make(Model(TWO))
    f["summary"]["lines"][1] = {**f["summary"]["lines"][1], "t": "A dam on the river broke on Monday."}
    assert "summary" not in checked(f)  # one line left: no card


def test_the_page_does_not_keep_a_summary_citation_to_a_different_article():
    f = built()
    f["summary"] = make(Model(TWO))
    f["summary"]["lines"][0]["a"] += 1000
    assert "summary" not in checked(f)


def test_an_old_or_missing_summary_shows_nothing():
    f = built()
    f["summary"] = {"v": "old", "lines": [{"o": "a"}]}
    assert "summary" not in checked(f)
    assert "summary" not in checked(built())


def test_a_card_of_the_first_design_stays_on_the_page():
    f = built()
    f["summary"] = make(Model(TWO))
    f["summary"] = {**f["summary"], "v": "sum1", "sentences": [{"text": x["text"], "from": x["from"]}
                                                               for x in f["summary"]["sentences"]]}
    out = checked(f)["summary"]
    assert out["form"] == "written" and "api" not in out


def test_a_card_remembers_that_an_api_server_wrote_it():
    class Api(Model, ApiChat):  # answers as the stand-in does
        pass
    f = built()
    f["summary"] = make(Api(TWO))
    assert checked(f)["summary"]["api"] is True


def test_the_prompts_are_the_ones_that_were_tested():
    # change them only with a new test on new stories (docs/research/SUMMARY.md)
    assert [hashlib.sha256(p.encode()).hexdigest()[:16] for p in (summary.PROMPT, summary.NEWS_PROMPT)] == \
        ["6f2205f40cf6f6c8", "d249206e4f576072"]


def test_summary_inventory_excludes_whole_locked_and_used_stories(empty_db, tmp_path):
    before = "2026-12-01T23:00:00Z"
    cutoff = "2026-12-02T06:00:00Z"
    folder = "f"
    run = tmp_path / "summary-test" / "test1"
    run.mkdir(parents=True)
    (run / "run.json").write_text('{"stories": [{"story": "used", "title": "old test"}]}')
    (run / "stories.json").write_text('["interrupted"]')
    used = prior_stories(tmp_path, [])
    assert used == {"used", "interrupted"}
    with empty_db.tx() as c:
        c.execute("INSERT INTO folders(id,name) VALUES (?,?)", (folder, "News"))
        c.executemany("INSERT INTO feeds(id,folder_id,name) VALUES (?,?,?)", ((f, folder, f) for f in ("a", "b")))
        for i, sid in enumerate(("eligible", "boundary", "used", "interrupted", "corpus", "cached")):
            c.execute("INSERT INTO stories(id,folder_id,created_at,last_at,seq) VALUES (?,?,?,?,?)",
                      (sid, folder, before, before, i))
            for f in ("a", "b"):
                seen = cutoff if sid == "boundary" and f == "b" else before
                aid = c.execute("INSERT INTO articles(feed_id,url,title,text,published_at,first_seen_at) "
                                "VALUES (?,?,?,?,?,?)", (f, f"{sid}/{f}", "Title", "Article", before, seen)).lastrowid
                c.execute("INSERT INTO story_articles(story_id,article_id,joined_at) VALUES (?,?,?)", (sid, aid, seen))
            if sid == "cached":
                c.execute("INSERT INTO model_outputs(key,article_id,data,at) VALUES (?,?,?,?)", ("old", aid, "{}", before))
    c = empty_db.conn

    def authorize(op, table, column, *_):
        return sqlite3.SQLITE_DENY if op == sqlite3.SQLITE_READ and table == "articles" and column in {
            "title", "summary", "text",
        } else sqlite3.SQLITE_OK

    c.set_authorizer(authorize)
    try:
        assert (pool := metadata_pool(c, used, {"corpus/a"}, 72, 2)) == {"eligible"}
    finally:
        c.set_authorizer(None)
    with sqlite3.connect(":memory:") as copied:
        c.backup(copied)
        keep_pool(copied, pool)
        assert list(copied.execute("SELECT id FROM stories")) == [("eligible",)]
        assert list(copied.execute("SELECT first_seen_at FROM articles")) == [(before,), (before,)]
    assert c.execute("SELECT count(*) FROM stories").fetchone()[0] == 6
