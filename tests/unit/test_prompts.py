from __future__ import annotations

import json
from dataclasses import dataclass

import pytest

from gz.config import get_config
from gz.llm import prompts
from gz.llm.prompts import v1, v2, v4
from gz.llm.schema import FACTS_SCHEMA, clean_items, facts_schema
from gz.pipeline import verify


@dataclass
class A:
    id: int
    feed: str
    title: str
    text: str
    at: int = 0


def test_default_is_v14_and_unknown_version_is_an_error(monkeypatch):
    from gz.llm.prompts import v14
    assert get_config().chat.prompt == "v14" and prompts.active() is v14
    monkeypatch.setattr(get_config().chat, "prompt", "v2")
    assert prompts.active() is v2
    with pytest.raises(ValueError, match="unknown prompt version 'v99'"):
        prompts.get("v99")


def test_schema_field_order_is_the_prompts_order():
    """llama.cpp writes properties in the order listed; v2 needs the quote written before the text."""
    props = lambda s: list(s["properties"]["facts"]["items"]["properties"])  # noqa: E731
    assert props(FACTS_SCHEMA) == list(v1.FIELDS) == ["kind", "text", "quote", "who", "label", "value"]
    s2 = facts_schema(v2.FIELDS)
    assert props(s2)[:2] == ["quote", "text"] and set(props(s2)) == set(v1.FIELDS)
    assert s2["properties"]["facts"]["items"]["required"] == list(v2.FIELDS)
    assert s2["properties"]["facts"]["items"]["properties"]["kind"]["enum"] == ["fact", "claim", "figure"]


def test_v2_prompt_mentions_every_field_and_the_limits():
    for f in v2.FIELDS:
        assert f'"{f}"' in v2.SYSTEM
    assert str(v2.MAX_FACTS) in v2.SYSTEM and str(v2.MAX_QUOTE_CHARS) in v2.SYSTEM
    m = v2.messages("NPR", "Head", "Body")
    assert [x["role"] for x in m] == ["system", "user"] and "Outlet: NPR" in m[1]["content"]


def test_v2_example_in_the_prompt_survives_cleaning_and_the_gate():
    """The worked example teaches by being copied. If it would not pass the gate, it teaches drops."""
    shown = json.loads(v2.SYSTEM.split("Output: ", 1)[1])
    assert shown == {"facts": v2.EXAMPLE_FACTS}
    items = clean_items(shown)
    assert len(items) == len(v2.EXAMPLE_FACTS) == 3
    assert list(v2.EXAMPLE_FACTS[0]) == list(v2.FIELDS)  # shown in the order the model must write
    arts = [A(1, "x", "Headline", v2.EXAMPLE_ARTICLE)]
    for it in items:
        row = {"t": it["text"] if it["kind"] != "figure" else f"{it['label']}: {it['value']}",
               "o": ["x"], "q": {"o": "x", "t": it["quote"]}}
        verdict, info = verify.check_row(row, {"fact": "unique", "claim": "claim", "figure": "fig"}[it["kind"]], arts)
        assert verdict == "ok", (it, info)


def test_v3_is_v2_with_v1_field_order():
    from gz.llm.prompts import v3
    assert v3.FIELDS == v1.FIELDS and v2.FIELDS != v1.FIELDS
    shown = json.loads(v3.SYSTEM.split("Output: ", 1)[1])["facts"]
    assert [list(f) for f in shown] == [list(v1.FIELDS)] * 3
    same = [a == b for a, b in zip(v2.SYSTEM.splitlines(), v3.SYSTEM.splitlines(), strict=True)]
    assert same.count(False) == 3  # the "quote" and "kind" field lines swap places, plus the example output line


def test_v4_example_passes_the_gate_and_its_own_standard():
    """v4's example must be what the baseline asks for: verbatim quotes, self-contained, a figure that is not a date."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("coverage_script", __import__("pathlib").Path(__file__).resolve().parents[2] / "scripts" / "coverage.py")
    cov = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cov)
    from gz.llm.prompts import v4
    shown = json.loads(v4.SYSTEM.split("Output: ", 1)[1])
    assert shown == {"facts": [{f: x[f] for f in v4.FIELDS} for x in v4.EXAMPLE_FACTS]}
    items = clean_items(shown)
    assert len(items) == 4 and v4.FIELDS == v1.FIELDS
    arts = [A(1, "x", "Headline", v4.EXAMPLE_ARTICLE)]
    for it in items:
        row = {"t": it["text"] if it["kind"] != "figure" else f"{it['label']}: {it['value']}",
               "o": ["x"], "q": {"o": "x", "t": it["quote"]}}
        verdict, info = verify.check_row(row, {"fact": "unique", "claim": "claim", "figure": "fig"}[it["kind"]], arts)
        assert verdict == "ok", (it, info)
        assert not cov._PRONOUN.match(it["text"]), it["text"]          # stands alone
        assert it["kind"] != "figure" or not cov.is_date_only(it["value"])  # a figure is not a date
    for phrase in ("1. The event:", "Stand alone:", "A date is never a figure", "page furniture", "What happens next"):
        assert phrase in v4.SYSTEM, phrase


def test_v4l8_is_v4_with_only_the_limit_changed():
    """The adopted prompt is exactly what scripts/limit_test.py measured."""
    from gz.llm.prompts import v4l8
    assert v4l8.MAX_FACTS == 8 and v4l8.FIELDS == v4.FIELDS and v4l8.SYSTEM == v4.build_system(max_facts=8)
    changed = [(a, b) for a, b in zip(v4.SYSTEM.splitlines(), v4l8.SYSTEM.splitlines(), strict=True) if a != b]
    assert changed == [(a, a.replace("at most 5 items", "at most 8 items")) for a, _ in changed] and len(changed) == 1
    assert v4l8.messages("O", "T", "x")[0]["content"] is v4l8.SYSTEM
    assert get_config().chat.max_tokens >= 1024


def test_v5_is_v4_with_only_the_stand_alone_line_changed():
    from gz.llm.prompts import v4, v5
    assert v5.FIELDS == v4.FIELDS and v5.EXAMPLE_FACTS == v4.EXAMPLE_FACTS
    changed = [(a, b) for a, b in zip(v4.SYSTEM.splitlines(), v5.SYSTEM.splitlines(), strict=True) if a != b]
    assert len(changed) == 1 and changed[0][1].startswith(changed[0][0])
    assert "never a number or a date" in changed[0][1]


@pytest.mark.parametrize("version", ["v4", "v6", "v7", "v8", "v9"])
def test_example_in_each_current_prompt_passes_gate_and_shape(version):
    """Whatever the prompt says to do, its worked example must do it: a verbatim quote, standing alone, a figure
    that is not a date."""
    import importlib.util
    from pathlib import Path
    spec = importlib.util.spec_from_file_location("coverage_script", Path(__file__).resolve().parents[2] / "scripts" / "coverage.py")
    cov = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cov)
    pv = prompts.get(version)
    shown = json.loads(pv.SYSTEM.split("Output: ", 1)[1])
    assert [list(f) for f in shown["facts"]] == [list(pv.FIELDS)] * len(pv.EXAMPLE_FACTS)
    items = clean_items(shown, pv.MAX_FACTS, pv.MAX_QUOTE_CHARS, pv.MAX_TEXT_CHARS)
    assert len(items) == len(pv.EXAMPLE_FACTS)
    arts = [A(1, "x", "Headline", pv.EXAMPLE_ARTICLE)]
    for it in items:
        row = {"t": it["text"] if it["kind"] != "figure" else f"{it['label']}: {it['value']}",
               "o": ["x"], "q": {"o": "x", "t": it["quote"]}}
        verdict, info = verify.check_row(row, {"fact": "unique", "claim": "claim", "figure": "fig"}[it["kind"]], arts)
        assert verdict == "ok", (it, info)
        assert not cov._PRONOUN.match(it["text"]) and not (it["kind"] == "figure" and cov.is_date_only(it["value"]))


def test_v6_is_shorter_and_v7_only_loosens_limits():
    from gz.llm.prompts import v4, v6, v7
    assert len(v6.SYSTEM) < 0.75 * len(v4.SYSTEM) and "What to extract" not in v6.SYSTEM
    assert "at most 8 items" in v7.SYSTEM and "under 240 characters" in v7.SYSTEM
    assert (v7.MAX_FACTS, v7.MAX_QUOTE_CHARS) == (8, 240) and v7.FIELDS == v4.FIELDS


def test_limits_come_from_the_prompt_not_from_v1():
    many = {"facts": [{"kind": "fact", "text": f"t{i}", "quote": "q" * 200 + f" {i}", "who": "", "label": "", "value": ""}
                      for i in range(9)]}
    assert len(clean_items(many)) == v1.MAX_FACTS                                   # default: v1's limits
    out = clean_items(many, max_facts=8, max_quote=240, max_text=200)
    assert len(out) == 8 and all(len(i["quote"]) > v1.MAX_QUOTE_CHARS for i in out)  # a roomy prompt keeps more
    assert facts_schema(v2.FIELDS, 8)["properties"]["facts"]["maxItems"] == 8


def test_v8_restores_the_shape_rules_v6_lacked_and_v9_only_loosens_limits():
    from gz.llm.prompts import v4, v6, v8, v9
    for phrase in ("stand alone", "A date is never a figure", "A claim always names who said it"):
        assert phrase in v8.SYSTEM and phrase not in v6.SYSTEM, phrase
    assert len(v8.SYSTEM) < len(v4.SYSTEM)
    assert (v9.MAX_FACTS, v9.MAX_QUOTE_CHARS) == (8, 240) and "at most 8, as many as the article warrants" in v9.SYSTEM
    assert v9.FIELDS == v8.FIELDS and v9.EXAMPLE_FACTS == v8.EXAMPLE_FACTS


def test_v10_adds_status_and_actor_last_and_changes_nothing_else():
    v10 = prompts.get("v10")
    assert v10.FIELDS == (*v4.FIELDS, "status", "actor")  # v4's fields are still written first, in v4's order
    props = facts_schema(v10.FIELDS)["properties"]["facts"]["items"]["properties"]
    assert list(props) == list(v10.FIELDS) and props["status"]["enum"] == ["happened", "planned", "denied", "opinion"]
    # the prompt is v4's with two lines added and the two fields in the example
    added = set(v10.SYSTEM.splitlines()) - set(v4.SYSTEM.splitlines())
    assert len(added) == 3 and sum(line.startswith(('- "status"', '- "actor"')) for line in added) == 2
    for item in v10.EXAMPLE_FACTS:  # the example obeys the rule it teaches
        assert item["actor"] in v10.EXAMPLE_ARTICLE and item["status"] in props["status"]["enum"]


def test_status_and_actor_are_kept_only_when_the_model_was_asked():
    item = {"kind": "fact", "text": "The pool will close.", "quote": "will close in June", "who": "", "label": "", "value": ""}
    assert not {"status", "actor"} & set(clean_items({"facts": [item]})[0])  # v4's items are as before
    got = clean_items({"facts": [{**item, "status": "planned", "actor": " the council " + "x" * 200}]})[0]
    assert got["status"] == "planned" and got["actor"].startswith("the council") and len(got["actor"]) <= 80


def test_v11_to_v13_change_only_their_named_lines():
    """Each candidate is v4l8 with exact swaps; a change to v4 must break the build, not drift."""
    from gz.llm.prompts import v4l8, v11, v12, v13, v14, v15
    assert v15.SYSTEM == v14.SYSTEM.replace(v15.FIG_OLD, v15.FIG_NEW) != v14.SYSTEM
    assert v14.SYSTEM == v11.SYSTEM.replace(v14.VALUE_OLD, v14.VALUE_NEW) != v11.SYSTEM
    for m in (v11, v12, v13, v14, v15):
        assert m.MAX_FACTS == 8 and m.FIELDS == v4l8.FIELDS and m.messages("O", "T", "x")[0]["content"] is m.SYSTEM
    assert v11.WHO_NEW in v11.SYSTEM and v11.MUST_NEW in v11.SYSTEM and v11.RULE_NEW in v11.SYSTEM
    assert v12.SYSTEM == v4l8.SYSTEM.replace(v12.COUNT_OLD, v12.COUNT_NEW) != v4l8.SYSTEM
    assert v13.SYSTEM == v11.SYSTEM.replace(v12.COUNT_OLD, v12.COUNT_NEW) != v11.SYSTEM
    with pytest.raises(ValueError):
        v11.build_system("a prompt without the lines")


def test_v16_and_v17_are_v9_with_v14s_fixes():
    import difflib

    from gz.llm.prompts import v9, v16, v17
    changed = [x for x in difflib.ndiff(v9.SYSTEM.splitlines(), v16.SYSTEM.splitlines()) if x[:2] in ("- ", "+ ")]
    assert len(changed) == 6  # the who and value lines, and the stand-alone paragraph
    assert v16.MAX_QUOTE_CHARS == 240 and v17.MAX_QUOTE_CHARS == 160 and v16.MAX_FACTS == v17.MAX_FACTS == 8
    assert v17.SYSTEM == v16.SYSTEM.replace("under 240 characters", "under 160 characters")
