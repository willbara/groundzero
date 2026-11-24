"""Extraction prompt, version 3: the v2 instructions, example and guidance with v1's field order.

An ablation. v2 changed four things at once (quote-first order, importance guidance, the number rule, a worked
example) and verified fewer facts than v1, with quotes that were close but not verbatim ("also" or "a" left
out). v3 puts the fields back in v1's order, kind, text, quote, and keeps everything else of v2, so a bench
shows how much of v2's change came from the field order.
"""
from __future__ import annotations

from . import v1, v2

VERSION = "v3"
MAX_FACTS = v1.MAX_FACTS
MAX_QUOTE_CHARS = v1.MAX_QUOTE_CHARS
MAX_TEXT_CHARS = v1.MAX_TEXT_CHARS
FIELDS = v1.FIELDS
EXAMPLE_ARTICLE = v2.EXAMPLE_ARTICLE
EXAMPLE_FACTS = v2.EXAMPLE_FACTS
SYSTEM = v2.build_system(FIELDS)

user_message = v2.user_message


def messages(outlet: str, title: str, text: str) -> list[dict]:
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user_message(outlet, title, text)}]
