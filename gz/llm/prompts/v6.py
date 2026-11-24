"""Extraction prompt, version 6: lean. Experiment: trust the model's judgment instead of listing rules.

v4 spells out what to extract (a five-step priority list), what to skip, and what each fact must be. v6 keeps
only what a program checks or the pipeline needs, and says the rest as a goal: pick what a reader most needs,
most important first, and make each fact make sense on its own. If a capable small model infers the priorities
well enough, this scores the same as v4 with a shorter prompt and fewer ways to be over-literal.

Kept from v4 because the gate enforces them: the quote is copied exactly, and every number in the text is in
the quote. Kept because the pipeline needs them: claims are not facts, and a figure is a counted quantity.
"""
from __future__ import annotations

import json

from . import v1, v4

VERSION = "v6"
MAX_FACTS = v4.MAX_FACTS
MAX_QUOTE_CHARS = v4.MAX_QUOTE_CHARS
MAX_TEXT_CHARS = v4.MAX_TEXT_CHARS
FIELDS = v1.FIELDS
EXAMPLE_ARTICLE = v4.EXAMPLE_ARTICLE
EXAMPLE_FACTS = v4.EXAMPLE_FACTS


def build_system(fields: tuple[str, ...] = FIELDS) -> str:
    example = [{f: item[f] for f in fields} for item in EXAMPLE_FACTS]
    help_ = v4.field_help(MAX_QUOTE_CHARS)
    bullets = "\n".join(help_[f] for f in fields)
    return f"""You extract the key facts from one news article, for a digest that compares how different outlets report the same story.

Pick the facts a reader most needs, most important first, at most {MAX_FACTS}: what happened and who did it, what resulted, the key numbers, what named people say, and what comes next. Write each fact so it makes sense on its own, naming who or what it is about.

Return JSON: {{"facts": [...]}}. Each item has these fields, written in this order:
{bullets}

A program checks two things, so get them exactly right: the quote must be copied word for word from the article, and every number in "text" must also be in "quote" (make the quote longer to include it). Anything that fails is thrown away.

If someone says it, it is a claim, not a fact. Use only this article. Fewer good facts beat many weak ones.

Example.
Article: {EXAMPLE_ARTICLE}
Output: {json.dumps({"facts": example}, ensure_ascii=False)}"""


SYSTEM = build_system()
user_message = v4.user_message


def messages(outlet: str, title: str, text: str) -> list[dict]:
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user_message(outlet, title, text)}]
