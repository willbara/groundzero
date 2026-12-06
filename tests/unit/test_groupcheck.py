"""The group check (groupcheck.py): only lines the model listed in both asks are shown together, and a match it
has not approved is never shown. The model here is a stand-in that answers from a table."""
from __future__ import annotations

import asyncio
import copy
import hashlib
from types import SimpleNamespace

import numpy as np
from test_diff import A, row, unit

from gz.llm.client import LLMError
from gz.pipeline import diff, groupcheck, related
from gz.pipeline.verify import check_lines

ARTS = [A(1, "a", "Dam breaks", "The river dam broke on Sunday. The town has 900 people.", 1),
        A(2, "b", "Dam fails", "A dam on the river broke Sunday. The mayor asked for help.", 2),
        A(3, "c", "Flood", "The dam broke on Sunday night. Schools are shut.", 3)]


def built() -> dict:
    rows = [row("unique", "MODEL a.", "a", "The river dam broke on Sunday"),
            row("unique", "MODEL b.", "b", "A dam on the river broke Sunday"),
            row("unique", "MODEL c.", "c", "The dam broke on Sunday night")]
    diff.verify_rows(rows, ARTS)
    return diff.build(rows, np.stack([unit(1), unit(1, 0.02), unit(1, 0.04)]), None, ARTS, ["a", "b", "c"])


class Model:
    """Answers by which outlet's line comes first: `answers[that outlet]` lists the outlets whose lines it states."""

    OUTLET = {"The river dam broke on Sunday.": "a", "A dam on the river broke Sunday.": "b",
              "The dam broke on Sunday night.": "c"}

    def __init__(self, answers: dict[str, list[str]] | None = None, fail: bool = False):
        self.answers, self.fail, self.calls = answers or {}, fail, []

    async def chat(self, messages, **kw):
        self.calls.append((messages, kw))
        if self.fail:
            raise LLMError("down")
        outlets = [self.OUTLET[ln.split(". ", 1)[1]] for ln in messages[1]["content"].splitlines()]
        want = self.answers.get(outlets[0], [])
        return SimpleNamespace(data={"fact": "The dam broke.",
                                     "state_it": [n for n, o in enumerate(outlets, 1) if o in want]})


def run(coro):
    return asyncio.run(coro)


def asked() -> list[list[dict]]:
    return groupcheck.asked_about(built(), ARTS)


def test_the_prompt_is_the_one_tested_on_new_stories():
    # change it only with a new test on new stories (docs/research/GROUP_CHECK.md)
    assert hashlib.sha256(groupcheck.PROMPT.encode()).hexdigest() == \
        "2440de7d21dd7b0ecdf1de67ab336d376b596391f70789d32e2df6c2a8e96839"


def test_a_result_the_check_has_not_seen_shows_no_match_on_the_page():
    out = check_lines(built(), ARTS, require_check=True)
    assert out["shared"] == []
    assert {x["o"] for r in out["unique"] for x in r["lines"]} == {"a", "b", "c"}  # every line is still shown


def test_a_line_stays_only_if_both_asks_list_it():
    # forward, a's line comes first and the model lists a and b; reversed, c's comes first and it lists a and c
    model = Model({"a": ["a", "b"], "c": ["a", "c"]})
    v = run(groupcheck.check(model, asked(), asyncio.Semaphore(1)))
    (g,) = v["groups"].values()
    assert len(model.calls) == 2 and [o for o, _ in g["kept"]] == []  # only a in both: one outlet is no match
    model = Model({"a": ["a", "b", "c"], "c": ["a", "c"]})
    v = run(groupcheck.check(model, asked(), asyncio.Semaphore(1)))
    (g,) = v["groups"].values()
    assert [o for o, _ in g["kept"]] == ["a", "c"] and g["asks"][0]["fact"] == "The dam broke."
    f = {**built(), "group_check": v}
    out = check_lines(f, ARTS, require_check=True)
    (shown,) = out["shared"]
    assert [x["o"] for x in shown["lines"]] == ["a", "c"] and shown["o"] == ["a", "c"]
    assert [x["o"] for r in out["unique"] for x in r["lines"]] == ["b"]  # taken out, still shown on its own


def test_the_check_is_sent_the_page_lines_and_its_request_settings():
    model = Model({"a": ["a", "b", "c"], "c": ["a", "b", "c"]})
    run(groupcheck.check(model, asked(), asyncio.Semaphore(1)))
    (first, kw), (second, _) = model.calls
    assert first[0] == {"role": "system", "content": groupcheck.PROMPT}
    assert first[1]["content"].splitlines()[0] == "1. The river dam broke on Sunday."
    assert second[1]["content"].splitlines() == [f"{n}. {t.split('. ', 1)[1]}" for n, t in
                                                 enumerate(first[1]["content"].splitlines()[::-1], 1)]
    assert kw == {"schema": groupcheck.SCHEMA, "max_tokens": 200, "temperature": 0.0, "seed": 42, "no_think": True}


def test_no_second_ask_when_the_first_leaves_one_outlet():
    model = Model({"a": ["a"]})
    v = run(groupcheck.check(model, asked(), asyncio.Semaphore(1)))
    assert len(model.calls) == 1 and all(g["kept"] == [] for g in v["groups"].values())


def test_a_failed_call_shows_no_match_and_is_asked_again_later():
    v = run(groupcheck.check(Model(fail=True), asked(), asyncio.Semaphore(1)))
    (g,) = v["groups"].values()
    assert g["kept"] == [] and g["error"]
    f = {**built(), "group_check": v}
    assert check_lines(copy.deepcopy(f), ARTS)["shared"] == [] and groupcheck.needs(f, asked())


def test_a_saved_verdict_on_the_same_lines_is_reused():
    first = run(groupcheck.check(Model({"a": ["a", "b", "c"], "c": ["a", "b", "c"]}), asked(), asyncio.Semaphore(1)))
    model = Model(fail=True)
    again = run(groupcheck.check(model, asked(), asyncio.Semaphore(1), saved=first))
    assert model.calls == [] and again == first and not groupcheck.needs({"group_check": again}, asked())
    old = {**first, "v": "group1"}  # another version's verdicts are not used
    assert groupcheck.needs({"group_check": old}, asked())
    assert check_lines({**built(), "group_check": old}, ARTS)["shared"] == []


def test_a_shown_match_never_holds_lines_the_check_did_not_keep_together():
    lines = asked()[0]
    a, b, c = lines
    verdict = {"v": groupcheck.VERSION, "groups": {"x": groupcheck.record([a, b], [a, b]),
                                                   "y": groupcheck.record([b, c], [b, c])}}
    shown, out = groupcheck.approve([{"t": "m", "o": ["a", "b", "c"], "lines": lines}], verdict)
    (r,) = shown
    assert [x["o"] for x in r["lines"]] == ["a", "b"] and [x["o"] for x in out] == ["c"]


def test_a_line_that_is_only_a_price_leaves_the_match():
    assert related.names_nothing("(save $100)") and related.names_nothing("$59.99")
    assert not related.names_nothing("Vantor’s Pico Buds Pro 3 have dropped to $149.")
    arts = [A(1, "a", "Deal", "Vantor’s Pico Buds Pro 3 have dropped to $149 at Best Buy.", 1),
            A(2, "b", "Deal", "Our pick of the week.\n(save $100)", 2),
            A(3, "c", "Deal", "Get the Pico Buds Pro 3 for $149 at Best Buy today.", 3)]
    rows = [row("unique", "MODEL a.", "a", "Vantor’s Pico Buds Pro 3 have dropped to $149 at Best Buy"),
            row("unique", "MODEL b.", "b", "(save $100)"),
            row("unique", "MODEL c.", "c", "Get the Pico Buds Pro 3 for $149 at Best Buy today")]
    diff.verify_rows(rows, arts)
    made = diff.build(rows, np.stack([unit(1), unit(1, 0.02), unit(1, 0.04)]), None, arts, ["a", "b", "c"])
    assert [len(r["lines"]) for r in made["shared"]] == [3]
    out = check_lines(made, arts)
    assert [[x["o"] for x in r["lines"]] for r in out["shared"]] == [["a", "c"]]
    assert ["(save $100)"] == [x["t"] for r in out["unique"] for x in r["lines"]]
