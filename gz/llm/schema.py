"""The JSON schema sent to llama-server as the output constraint (response_format json_schema).

Bounded on purpose: on CPU, generation is slow and unbounded output is the main way a job runs long.
llama.cpp turns this into a grammar; it guarantees the shape only.
"""
from __future__ import annotations

from .prompts import v1

FACTS_SCHEMA = {
    "type": "object",
    "properties": {
        "facts": {
            "type": "array",
            "maxItems": v1.MAX_FACTS,
            "items": {
                "type": "object",
                "properties": {
                    "kind": {"type": "string", "enum": ["fact", "claim", "figure"]},
                    "text": {"type": "string", "maxLength": v1.MAX_TEXT_CHARS},
                    "quote": {"type": "string", "maxLength": v1.MAX_QUOTE_CHARS},
                    "who": {"type": "string", "maxLength": 80},
                    "label": {"type": "string", "maxLength": 60},
                    "value": {"type": "string", "maxLength": 40},
                },
                "required": ["kind", "text", "quote", "who", "label", "value"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["facts"],
    "additionalProperties": False,
}


def clean_items(data: dict) -> list[dict]:
    """Defensive normalization of what came back (the grammar should already guarantee most of this)."""
    out = []
    for f in (data or {}).get("facts", [])[: v1.MAX_FACTS]:
        if not isinstance(f, dict):
            continue
        kind = f.get("kind") if f.get("kind") in ("fact", "claim", "figure") else "fact"
        text, quote = str(f.get("text", "")).strip(), str(f.get("quote", "")).strip().strip('"“”')
        if not text or not quote:
            continue
        item = {"kind": kind, "text": text[: v1.MAX_TEXT_CHARS], "quote": quote[: v1.MAX_QUOTE_CHARS],
                "who": str(f.get("who", "")).strip()[:80], "label": str(f.get("label", "")).strip()[:60],
                "value": str(f.get("value", "")).strip()[:40]}
        if kind == "figure" and not (item["label"] and item["value"]):
            item["kind"] = "fact"
        if kind == "claim" and not item["who"]:
            item["who"] = "Unnamed source"
        out.append(item)
    return out
