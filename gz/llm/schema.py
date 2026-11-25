"""The JSON schema sent to llama-server as the output constraint (response_format json_schema).

Bounded on purpose: on CPU, generation is slow and unbounded output is the main way a job runs long.
llama.cpp turns this into a grammar; it guarantees the shape only.

No `maxLength` on strings. A grammar-enforced length makes sampling pick whatever token still fits when a
quote nears the limit, which corrupted quote tails ("one ofRussia", English quotes ending in CJK characters)
and got them dropped as "missing". Lengths are enforced afterwards by `clip` at a word boundary, which
keeps a clipped quote a verbatim prefix. The output length is bounded by `max_tokens` and `maxItems`.
"""
from __future__ import annotations

from .prompts import v1

STATUSES = ("happened", "planned", "denied", "opinion")
_FIELD = {"kind": {"type": "string", "enum": ["fact", "claim", "figure"]},
          "status": {"type": "string", "enum": list(STATUSES)}}  # asked for by v10 only


def facts_schema(fields: tuple[str, ...] = v1.FIELDS, max_facts: int = v1.MAX_FACTS) -> dict:
    """The output schema with item fields in the given order. llama.cpp's grammar writes properties in the
    order listed, so this is also the order the model writes them in (a prompt version chooses it)."""
    return {
        "type": "object",
        "properties": {
            "facts": {
                "type": "array",
                "maxItems": max_facts,
                "items": {
                    "type": "object",
                    "properties": {f: _FIELD.get(f, {"type": "string"}) for f in fields},
                    "required": list(fields),
                    "additionalProperties": False,
                },
            }
        },
        "required": ["facts"],
        "additionalProperties": False,
    }


FACTS_SCHEMA = facts_schema()


def clip(s: str, n: int) -> str:
    """At most n characters, cut at a word boundary so a clipped quote is still a verbatim prefix."""
    if len(s) <= n:
        return s
    cut = s[:n]
    if not s[n].isspace() and " " in cut:
        cut = cut[: cut.rfind(" ")]
    return cut.rstrip()


def clean_items(data: dict, max_facts: int = v1.MAX_FACTS, max_quote: int = v1.MAX_QUOTE_CHARS,
                max_text: int = v1.MAX_TEXT_CHARS) -> list[dict]:
    """Defensive normalization of what came back (the grammar guarantees the shape, not the lengths).
    Small models sometimes repeat a fact; a repeated quote adds nothing, so the first one wins."""
    out, seen = [], set()
    for f in (data or {}).get("facts", []):
        if not isinstance(f, dict):
            continue
        kind = f.get("kind") if f.get("kind") in ("fact", "claim", "figure") else "fact"
        text, quote = str(f.get("text", "")).strip(), str(f.get("quote", "")).strip().strip('"“”')
        if not text or not quote:
            continue
        key = " ".join(quote.lower().split())
        if key in seen:
            continue
        seen.add(key)
        if len(out) >= max_facts:
            break
        item = {"kind": kind, "text": clip(text, max_text), "quote": clip(quote, max_quote),
                "who": clip(str(f.get("who", "")).strip(), 80), "label": clip(str(f.get("label", "")).strip(), 60),
                "value": clip(str(f.get("value", "")).strip(), 40)}
        for extra in ("status", "actor"):  # present only when the prompt asked for them (v10)
            if extra in f:
                item[extra] = clip(str(f[extra]).strip(), 80)
        if kind == "figure" and not (item["label"] and item["value"]):
            item["kind"] = "fact"
        if kind == "claim" and not item["who"]:
            item["who"] = "Unnamed source"
        out.append(item)
    return out
