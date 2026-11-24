"""Extraction prompt, version 9: v8 with v7's roomy limits (8 facts, 240-character quotes).

The question it answers: does the extra room still pay for itself once the prompt is lean and keeps the shape
rules? The cost is output length, about 45% more tokens at the cap; benchmark with --max-tokens 960.
"""
from __future__ import annotations

from . import v8

VERSION = "v9"
MAX_FACTS = 8
MAX_QUOTE_CHARS = 240
MAX_TEXT_CHARS = v8.MAX_TEXT_CHARS
FIELDS = v8.FIELDS
EXAMPLE_ARTICLE = v8.EXAMPLE_ARTICLE
EXAMPLE_FACTS = v8.EXAMPLE_FACTS
SYSTEM = v8.build_system(FIELDS, MAX_FACTS, MAX_QUOTE_CHARS, roomy=True)
user_message = v8.user_message


def messages(outlet: str, title: str, text: str) -> list[dict]:
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user_message(outlet, title, text)}]
