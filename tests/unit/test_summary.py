"""The story summary (summary.py): a written sentence is shown only if plain code finds everything in it in the one
line it shortens; otherwise the card falls back to the lines themselves, or shows nothing. Cases are from the tuning
set. The model is a stand-in."""
from __future__ import annotations

import asyncio
import copy
import sqlite3
from types import SimpleNamespace

import numpy as np
from test_groupcheck import ARTS, built

from gz.llm.client import LLMError
from gz.pipeline import summary
from gz.pipeline.verify import check_lines
from scripts.summary_test import keep_pool, metadata_pool, prior_stories


def L(t: str, o: str = "a", k: str = "voice", who: str | None = None, a: int = 1) -> dict:
    x = {"o": o, "a": a, "f": "text", "s": 0, "e": len(t), "t": t, "k": k}
    return {**x, "who": who} if who else x


def fails(text: str, line: dict) -> str:
    return summary.sentence_fails(text, line)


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
    assert not summary._keeps_speaker("Miguel Reyes said Mayor Ana Ruiz of Springfield knew about the repairs.", line)
    assert not summary._keeps_speaker("Mayor Ana Ruiz of Springfield said Reyes knew, but Miguel Reyes denied it.", line)
    assert not summary._keeps_speaker("Springfield said Reyes knew about the repairs.", line)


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


# ── the card ─────────────────────────────────────────────────────────────────

LINES = [L("The council voted 5-2 on Tuesday to close the Elm Street pool.", "a"),
         L("The council said the site could reopen as a park next year.", "b", a=2),
         L("Repairs would have cost $1.2 million, Mayor Ana Ruiz said.", "b", "claim", "Ana Ruiz", a=2),
         L("The pool opened in 1962.", "a")]


def reply(*items) -> dict:
    return {"summary": [{"from": n, "text": t} for n, t in items]}


def test_a_card_that_passes_is_written():
    s = summary.build(reply((1, "The council voted 5-2 on Tuesday to close the Elm Street pool."),
                            (3, "Mayor Ana Ruiz said repairs would have cost $1.2 million.")), LINES)
    assert s["form"] == "written" and s["fail"] == ""
    assert [x["from"] for x in s["sentences"]] == [0, 1]
    assert [x["o"] for x in s["lines"]] == ["a", "b"]


def test_a_failed_later_sentence_is_left_out():
    s = summary.build(reply((1, "The council voted 5-2 on Tuesday to close the Elm Street pool."),
                            (3, "Mayor Ana Ruiz said repairs would have cost $1.2 million."),
                            (2, "The council said the site will reopen as a park.")), LINES)  # hedge dropped
    assert s["form"] == "written" and len(s["sentences"]) == 2
    assert s["dropped"][0]["fail"] == "hedge dropped"


def test_a_failed_first_sentence_falls_back_to_the_lines():
    s = summary.build(reply((1, "The council voted 6-1 to close the pool."),
                            (3, "Mayor Ana Ruiz said repairs would have cost $1.2 million.")), LINES)
    assert s["form"] == "picked" and s["fail"].startswith("sentence 1")
    assert [x["t"] for x in s["lines"]] == [LINES[0]["t"], LINES[2]["t"]]  # word for word, in the model's order


def test_one_outlet_is_a_picked_card_with_a_line_from_another():
    s = summary.build(reply((1, "The council voted 5-2 on Tuesday to close the Elm Street pool."),
                            (4, "The pool opened in 1962.")), LINES)
    assert s["form"] == "picked" and s["fail"] == "fewer than 2 outlets" and s["sentences"] == []
    assert [x["t"] for x in s["lines"]] == [LINES[0]["t"], LINES[3]["t"], LINES[1]["t"]]


def test_bad_numbers_and_a_line_used_twice_are_left_out():
    s = summary.build({"summary": [{"from": True, "text": "x"}, {"from": 99, "text": "x"}]}, LINES)
    assert s["lines"] == []
    s = summary.build(reply((1, "The council voted 5-2 on Tuesday to close the Elm Street pool."),
                            (3, "Mayor Ana Ruiz said repairs would have cost $1.2 million."),
                            (1, "The council voted 5-2 to close the pool.")), LINES)
    assert len(s["sentences"]) == 2 and s["dropped"][0]["fail"] == "line used twice"


def test_the_same_point_twice_is_left_out():
    lines = [L("Rafe Collins, a founding member of the Harbor Four, has died at age 85.", "a"),
             L("Rafe Collins died on Saturday aged 85, his publicist Dana Whitlock said.", "b", "claim", "Dana Whitlock"),
             L("No cause of death was given.", "c")]
    s = summary.build(reply((1, "Rafe Collins, a founding member of the Harbor Four, has died at age 85."),
                            (2, "His publicist Dana Whitlock said Rafe Collins died on Saturday aged 85."),
                            (3, "No cause of death was given.")), lines)
    assert [x["text"] for x in s["sentences"]][1] == "No cause of death was given."
    assert s["dropped"][0]["fail"] == "repeats sentence 1"


def test_one_outlets_lines_alone_take_a_line_from_another_outlet():
    # the live case: a story of many outlets, the model's three sentences all from one (s15408, 2026-12-02)
    pool = [L("Caine died.", "a", "matched", a=1), L("He died at home.", "a", "voice", a=1),
            L("He retired in 2023.", "a", "voice", a=1), L("Caine was 93.", "b", "matched", a=2),
            L("Tributes poured in.", "c", "voice", a=3)]
    s = summary.build(reply((1, "Caine died."), (2, "He died at home."), (3, "He retired in 2023.")), pool)
    assert s["fail"] == "fewer than 2 outlets" and s["form"] == "picked"
    assert [x["t"] for x in s["lines"]] == ["Caine died.", "He died at home.", "He retired in 2023.", "Caine was 93."]
    assert {x["o"] for x in s["lines"]} == {"a", "b"}  # the matched line of the other outlet, not "c"'s voice


def test_the_added_line_takes_the_last_place_of_four():
    pool = [L(f"Line {n} of the story.", "a", a=n) for n in range(1, 6)] + [L("Seen by outlet b.", "b", a=9)]
    s = summary.build(reply(*[(n, f"Line {n} of the story.") for n in range(1, 5)]), pool)
    assert [x["t"] for x in s["lines"]] == ["Line 1 of the story.", "Line 2 of the story.", "Line 3 of the story.",
                                            "Seen by outlet b."]


def test_no_other_outlet_in_the_list_is_no_card():
    pool = [L("Caine died.", "a", a=1), L("He died at home.", "a", a=1)]
    assert summary.build(reply((1, "Caine died."), (2, "He died at home.")), pool)["lines"] == []


def test_garbage_is_no_card():
    for data in (None, [], {"summary": "x"}, {"summary": [1, None]}):
        assert summary.build(data, LINES)["lines"] == []


# ── the list the model chooses from ─────────────────────────────────────────

def test_no_outlet_fills_the_list_the_model_chooses_from():
    arts = [SimpleNamespace(id=n, at=n) for n in range(1, 41)]  # time is the article's number
    unique = [{"lines": [{"o": "a", "a": n, "f": "text", "s": 0, "e": 9, "t": f"A says {n}.", "q": "x"}]}
              for n in range(1, 9)]
    unique += [{"lines": [{"o": "b", "a": 20 + n, "f": "text", "s": 0, "e": 9, "t": f"B says {n}.", "q": "x"}]}
               for n in range(1, 3)]
    lines = summary.lines_of({"shared": [], "unique": unique, "claims": []}, arts)
    assert sorted(x["o"] for x in lines) == ["a"] * summary.PER_OUTLET + ["b"] * 2
    assert [x["t"] for x in lines if x["o"] == "a"] == ["A says 1.", "A says 2.", "A says 3."]  # the earliest


def test_candidate_spreads_matches_across_the_outlets_that_reported_each_point():
    arts = [SimpleNamespace(id=1, at=1), SimpleNamespace(id=2, at=2)]
    groups = [{"lines": [L(f"Point {n} as A wrote it.", "a"), L(f"Point {n} as B wrote it.", "b", a=2)]}
              for n in range(5)]
    lines = summary.lines_of({"shared": groups}, arts, summary.CANDIDATE)
    assert [(x["o"], x["t"]) for x in lines] == [
        ("a", "Point 0 as A wrote it."), ("a", "Point 2 as A wrote it."), ("a", "Point 4 as A wrote it."),
        ("b", "Point 1 as B wrote it."), ("b", "Point 3 as B wrote it."),
    ]


def test_a_headline_shortened_as_prose_is_never_written():
    headline = {**L("Council votes to close the Elm Street pool", "a"), "f": "title"}
    body = L("The council voted 5-2 on Tuesday to shut the park.", "b", a=2)
    card = summary.build(reply((1, "Council votes to close the pool."), (2, body["t"])), [headline, body])
    assert card["form"] == "picked" and card["dropped"][0]["fail"] == "headline used as prose"
    assert card["lines"] == [headline, body]
    # a headline shown whole is the outlet's own text, so it may be a sentence
    whole = summary.build(reply((1, headline["t"]), (2, body["t"])), [headline, body])
    assert whole["form"] == "written"


def test_a_repeated_quotation_is_left_out():
    first = L("The boss said “Nobody is forcing anybody to join the plan.”", "a")
    second = L("The boss insisted “Nobody is forcing anybody to join the plan” after the layoffs.", "b", a=2)
    other = L("The studio will announce a new game next year.", "c", a=3)
    card = summary.build(reply((1, first["t"]), (2, second["t"]), (3, other["t"])), [first, second, other])
    assert [x["text"] for x in card["sentences"]] == [first["t"], other["t"]]
    assert card["dropped"][0]["fail"] == "repeats sentence 1"


def test_one_statement_reported_twice_by_the_same_speaker_is_left_out():
    first = L("Kwan said he and Brandt were on the same wavelength on Iran.", "a", "claim", "Daniel Kwan")
    second = L("Kwan said in particular that he and Brandt held similar views on Iran.", "b", "claim",
               "Daniel Kwan")
    other = L("The two leaders met in Jerusalem.", "c", a=3)
    card = summary.build(reply((1, first["t"]), (2, second["t"]), (3, other["t"])), [first, second, other])
    assert [x["text"] for x in card["sentences"]] == [first["t"], other["t"]]
    assert card["dropped"][0]["fail"] == "repeats sentence 1"


def test_a_pronoun_after_a_claim_is_left_out():
    claim = L("President Kwan said he and Joel Brandt were on the same wavelength.", "a", "claim", "Daniel Kwan")
    pronoun = L("He hopes to hold a Assembly vote on Thursday.", "b", a=2)
    other = L("The vote would be the first since 2022.", "c", a=3)
    card = summary.build(reply((1, claim["t"]), (2, pronoun["t"]), (3, other["t"])), [claim, pronoun, other])
    assert [x["text"] for x in card["sentences"]] == [claim["t"], other["t"]]
    assert card["dropped"][0]["fail"] == "dangling pronoun"
    # after a plain line the pronoun has only one person it can mean, so it is kept
    plain = L("Edmund Caine was a British actor.", "a")
    after = L("He retired from acting in 2023.", "b", a=2)
    more = L("Tributes poured in.", "c", a=3)
    card = summary.build(reply((1, plain["t"]), (2, after["t"]), (3, more["t"])), [plain, after, more])
    assert [x["text"] for x in card["sentences"]] == [plain["t"], after["t"], more["t"]]
    # "it" is not a person: a sentence that starts with it is not refused for this reason
    thing = L("It opened in 1962.", "d")
    assert summary.sentence_fails(thing["t"], thing) == ""


def test_a_picked_card_does_not_readd_a_line_its_repeat_dropped():
    lines = [L("Caine died at 93.", "a", "matched"),
             L("He was 93.", "a", "voice"),
             L("Caine has died, aged 93.", "b", "voice")]
    card = summary.build(reply((1, "Caine died at 93."), (2, "He was 93."),
                               (3, "Caine has died, aged 93.")), lines)
    assert card["lines"] == []  # no second outlet is left once the repeated line is left out
    lines.append(L("Tributes poured in.", "c", "voice"))
    card = summary.build(reply((1, "Caine died at 93."), (2, "He was 93."),
                               (3, "Caine has died, aged 93.")), lines)
    assert [x["t"] for x in card["lines"]] == ["Caine died at 93.", "He was 93.", "Tributes poured in."]


def test_sum2_uses_the_body_of_a_matched_story_when_the_first_line_is_a_headline():
    arts = [SimpleNamespace(id=n, at=n) for n in range(1, 4)]
    headline = {**L("Council votes", "a"), "f": "title"}
    body = L("Councillors voted on Monday.", "b", a=2)
    voice = L("The decision takes effect in June.", "c", a=3)
    shown = {"shared": [{"lines": [headline, body]}], "unique": [{"lines": [voice]}]}
    assert summary.lines_of(shown, arts, summary.CANDIDATE) == [
        {**body, "k": "matched"}, voice,
    ]
    card = summary.build(reply((1, headline["t"]), (2, body["t"])), [headline, body], summary.CANDIDATE)
    assert card["form"] == "picked"
    assert card["lines"] == [headline, body]
    assert card["dropped"][0]["fail"] == "headline used as prose"


def test_sum2_drops_a_semantic_repeat_and_keeps_citations_aligned():
    lines = [
        L("The council approved the park.", "a"),
        L("Councillors voted to approve the park.", "b"),
        L("The park will open in June.", "c"),
    ]
    texts = [line["t"] for line in lines]
    result = summary.build(reply(*enumerate(texts, 1)), lines, summary.CANDIDATE)

    async def embed(args):
        assert args == texts
        return np.array([[1., 0.], [.97, np.sqrt(1 - .97**2)], [.85, np.sqrt(1 - .85**2)]])

    card = asyncio.run(summary.remove_repeated_sentences(result, embed))
    assert card["lines"] == [lines[0], lines[2]]
    assert card["sentences"] == [{"text": texts[0], "from": 0}, {"text": texts[2], "from": 1}]
    assert card["dropped"] == [{"text": texts[1], "line": texts[1], "fail": "repeats sentence 1"}]


def test_sum2_removes_a_picked_repeat_without_rewriting_the_source():
    lines = [L("The council approved the park.", "a"), L("The council approved the park.", "b"),
             L("The park opens in June.", "c")]
    result = summary.build(reply((1, "The city opposed the park."), (2, lines[1]["t"]), (3, lines[2]["t"])),
                           lines, summary.CANDIDATE)

    async def embed(texts):
        assert texts == [line["t"] for line in lines]
        return np.array([[1., 0.], [1., 0.], [0., 1.]])

    card = asyncio.run(summary.remove_repeated_sentences(result, embed))
    assert card["form"] == "picked"
    assert card["lines"] == [lines[0], lines[2]]
    assert card["sentences"] == []


# ── the call, and the page ───────────────────────────────────────────────────

class Model:
    def __init__(self, data=None, fail=False):
        self.data, self.fail, self.calls = data, fail, []

    async def chat(self, messages, **kw):
        self.calls.append((messages, kw))
        if self.fail:
            raise LLMError("down")
        return SimpleNamespace(data=self.data)


def make(model, saved=lambda key: None) -> dict:
    return asyncio.run(summary.make(model, built(), ARTS, "Dam breaks", {"a": "A", "b": "B", "c": "C"},
                                    asyncio.Semaphore(1), "m", saved))[0]


def test_the_same_lines_reuse_the_saved_reply():
    m = Model(reply((1, "The river dam broke on Sunday."), (2, "A dam on the river broke Sunday.")))
    first, new = asyncio.run(summary.make(m, built(), ARTS, "Dam breaks", {"a": "A", "b": "B", "c": "C"},
                                          asyncio.Semaphore(1), "m"))
    store = {new[0]: {"data": new[2]}}
    again = make(Model(fail=True), saved=store.get)
    assert again == first and len(m.calls) == 1


def test_the_model_gets_the_cards_lines_and_nothing_else():
    m = Model(reply((1, "The river dam broke on Sunday."), (2, "A dam on the river broke Sunday.")))
    s = make(m)
    user = m.calls[0][0][1]["content"]
    assert user.splitlines()[0] == "Story: Dam breaks"
    assert "1. A · published" in user and "The river dam broke on Sunday." in user
    assert "900 people" not in user  # article text that is not a line
    assert m.calls[0][1]["no_think"] is True and m.calls[0][1]["temperature"] == 0.0
    assert s["form"] == "written"


def test_a_failed_call_is_no_card():
    s = make(Model(fail=True))
    assert s["lines"] == [] and "down" in s["error"]


def test_sum2_reuses_the_checked_card_without_a_chat_or_embedding_call():
    calls = []

    async def embed(texts):
        calls.append(texts)
        return np.eye(len(texts))

    candidate = SimpleNamespace(model="embed", embed_texts=embed)
    model = Model(reply((1, "The river dam broke on Sunday."), (2, "A dam on the river broke Sunday.")))

    async def make_candidate(saved):
        return await summary.make(model, built(), ARTS, "Dam breaks", {"a": "A", "b": "B", "c": "C"},
                                  asyncio.Semaphore(1), "m", saved, version=summary.CANDIDATE, embedder=candidate)

    card, new = asyncio.run(make_candidate(lambda key: None))
    saved = {new[0]: {"data": new[2]}}
    again, extra = asyncio.run(make_candidate(saved.get))
    assert again == card and extra is None
    assert len(model.calls) == len(calls) == 1


def checked(f: dict) -> dict:
    f = check_lines(copy.deepcopy(f), ARTS, require_check=True, verify_rows=False)
    summary.recheck(f)
    return f


def test_the_page_keeps_a_summary_whose_lines_it_still_shows():
    f = built()
    f["summary"] = make(Model(reply((1, "The river dam broke on Sunday."), (2, "A dam on the river broke Sunday."))))
    out = checked(f)["summary"]
    assert out["form"] == "written" and len(out["lines"]) == 2
    assert set(out) == {"form", "lines", "sentences"}  # nothing for checking reaches the page
    assert all(x["m"] == [x["o"]] for x in out["lines"])


def test_the_page_drops_a_line_it_no_longer_shows():
    f = built()
    f["summary"] = make(Model(reply((1, "The river dam broke on Sunday."), (2, "A dam on the river broke Sunday."))))
    f["summary"]["lines"][1] = {**f["summary"]["lines"][1], "t": "A dam on the river broke on Monday."}
    assert "summary" not in checked(f)  # one line left: no card


def test_the_page_does_not_keep_a_summary_citation_to_a_different_article():
    f = built()
    f["summary"] = make(Model(reply((1, "The river dam broke on Sunday."), (2, "A dam on the river broke Sunday."))))
    f["summary"]["lines"][0]["a"] += 1000
    assert "summary" not in checked(f)


def test_an_old_or_missing_summary_shows_nothing():
    f = built()
    f["summary"] = {"v": "old", "lines": [{"o": "a"}]}
    assert "summary" not in checked(f)
    assert "summary" not in checked(built())


def test_the_same_run_of_words_in_another_sentence_is_left_out():
    first = L("The council voted to close the Elm Street pool on Tuesday.", "a")
    second = L("Officials said the council voted to close the Elm Street pool on Tuesday night.", "b", a=2)
    other = L("Repairs would have cost $1.2 million.", "c", a=3)
    card = summary.build(reply((1, first["t"]), (2, second["t"]), (3, other["t"])), [first, second, other])
    assert [x["text"] for x in card["sentences"]] == [first["t"], other["t"]]
    assert card["dropped"][0]["fail"] == "repeats sentence 1"


def test_they_after_a_claim_is_kept_it_may_mean_two_people():
    claim = L("Kwan said in a proclamation that gratitude still matters.", "a", "claim", "Daniel Kwan")
    they = L("They are set to begin their calls at around 5:30 p.m.", "b", a=2)
    other = L("Service members will receive the calls.", "c", a=3)
    card = summary.build(reply((1, claim["t"]), (2, they["t"]), (3, other["t"])), [claim, they, other])
    assert [x["text"] for x in card["sentences"]] == [claim["t"], they["t"], other["t"]]


def test_a_shared_name_alone_is_not_a_repeat():
    first = L("All eight episodes of Lantern Warden 2099 are streaming on Prime Video.", "a")
    second = L("In the first episode we follow one of the new Lantern Wardens, Olwen, who has eight days to live.", "b", a=2)
    assert not summary._same_point(first["t"], second["t"])


def test_a_headline_is_not_compared_with_the_body():
    headline = {**L("The Tidal Kingdoms: The Silver Tide renewed for Season 4 at Prime Video", "a"), "f": "title"}
    body = L("Today the last two episodes of The Tidal Kingdoms: The Silver Tide's third season began streaming.",
             "b", a=2)
    other = L("Season 4 will begin filming in Spring 2027.", "c", a=3)
    card = summary.build(reply((1, headline["t"]), (2, body["t"]), (3, other["t"])), [headline, body, other])
    assert card["form"] == "written" and len(card["sentences"]) == 3


def test_the_prompt_is_the_one_frozen_for_the_test():
    # change it only with a new test on new stories (docs/research/SUMMARY.md)
    import hashlib
    assert hashlib.sha256(summary.PROMPT.encode()).hexdigest() == \
        "302eff4667b09f7093e8dd6d749aa25a6b1bdb4f3691602270ee3049a3afb737"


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
