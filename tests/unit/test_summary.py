"""The story summary (summary.py): a written sentence is shown only if plain code finds everything in it in the one
line it shortens; otherwise the card falls back to the lines themselves, or shows nothing. Cases are from the tuning
set. The model is a stand-in."""
from __future__ import annotations

import asyncio
import copy
from types import SimpleNamespace

from test_groupcheck import ARTS, built

from gz.llm.client import LLMError
from gz.pipeline import summary
from gz.pipeline.verify import check_lines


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


def test_one_outlet_is_no_card():
    s = summary.build(reply((1, "The council voted 5-2 on Tuesday to close the Elm Street pool."),
                            (4, "The pool opened in 1962.")), LINES)
    assert s["lines"] == []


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


def test_garbage_is_no_card():
    for data in (None, [], {"summary": "x"}, {"summary": [1, None]}):
        assert summary.build(data, LINES)["lines"] == []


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


def test_an_old_or_missing_summary_shows_nothing():
    f = built()
    f["summary"] = {"v": "old", "lines": [{"o": "a"}]}
    assert "summary" not in checked(f)
    assert "summary" not in checked(built())


def test_the_prompt_is_the_one_frozen_for_the_test():
    # change it only with a new test on new stories (docs/SUMMARY.md)
    import hashlib
    assert hashlib.sha256(summary.PROMPT.encode()).hexdigest() == \
        "302eff4667b09f7093e8dd6d749aa25a6b1bdb4f3691602270ee3049a3afb737"
