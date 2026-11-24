"""Extraction prompt, version 8: v6's lean prompt plus the three shape rules v6 lost.

v6 (lean) cut drops from v4's 4.1% to 2.4% but let the shape slip: 7 claims per run with no named speaker
(v4: 2) and some pronoun-led facts (v4: none). v8 keeps v6's structure and adds back only those rules, as one
short paragraph: facts stand alone, a date is never a figure, a claim names who said it.
`build_system` takes the limits so v9 can be the same prompt with roomier ones.
"""
from __future__ import annotations

import json

from . import v1, v4

VERSION = "v8"
MAX_FACTS = v4.MAX_FACTS
MAX_QUOTE_CHARS = v4.MAX_QUOTE_CHARS
MAX_TEXT_CHARS = v4.MAX_TEXT_CHARS
FIELDS = v1.FIELDS
EXAMPLE_ARTICLE = v4.EXAMPLE_ARTICLE
EXAMPLE_FACTS = v4.EXAMPLE_FACTS


def build_system(fields: tuple[str, ...] = FIELDS, max_facts: int = MAX_FACTS, max_quote: int = MAX_QUOTE_CHARS,
                 roomy: bool = False) -> str:
    example = [{f: item[f] for f in fields} for item in EXAMPLE_FACTS]
    help_ = v4.field_help(max_quote)
    bullets = "\n".join(help_[f] for f in fields)
    count = (f"at most {max_facts}, as many as the article warrants" if roomy else f"at most {max_facts}")
    return f"""You extract the key facts from one news article, for a digest that compares how different outlets report the same story.

Pick the facts a reader most needs, most important first, {count}: what happened and who did it, what resulted, the key numbers, what named people say, and what comes next.

Return JSON: {{"facts": [...]}}. Each item has these fields, written in this order:
{bullets}

Each fact must stand alone: name who or what it is about, and never start with "he", "she", "it", "they", "this", "the company" or "the incident". A date is never a figure; keep it in the sentence it belongs to. A claim always names who said it.

A program checks two things, so get them exactly right: the quote must be copied word for word from the article, and every number in "text" must also be in "quote" (make the quote longer to include it). Anything that fails is thrown away.

If someone says it, it is a claim, not a fact. Use only this article. Fewer good facts beat many weak ones.

Example.
Article: {EXAMPLE_ARTICLE}
Output: {json.dumps({"facts": example}, ensure_ascii=False)}"""


SYSTEM = build_system()
user_message = v4.user_message


def messages(outlet: str, title: str, text: str) -> list[dict]:
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user_message(outlet, title, text)}]
