from __future__ import annotations

import json
from dataclasses import dataclass

import pytest

from gz.config import get_config
from gz.llm import prompts
from gz.llm.prompts import v1, v2
from gz.llm.schema import FACTS_SCHEMA, clean_items, facts_schema
from gz.pipeline import verify


@dataclass
class A:
    id: int
    feed: str
    title: str
    text: str
    at: int = 0


def test_default_is_v1_and_unknown_version_is_an_error(monkeypatch):
    assert get_config().chat.prompt == "v1" and prompts.active() is v1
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
