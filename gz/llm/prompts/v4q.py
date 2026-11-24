"""Extraction prompt, version 4q: v4's instructions and example with the quote written first (v2's field order).

A variant, not a separate design: it exists to test whether quote-first order helps or hurts once the rest of
the prompt is v4's. v2 (quote first) verified fewer facts than v1; v3 (v2 text, v1 order) separates the order
from the instructions. Compare `v4` and `v4q` with scripts/coverage.py and the bench.
"""
from __future__ import annotations

from . import v2, v4

VERSION = "v4q"
MAX_FACTS = v4.MAX_FACTS
MAX_QUOTE_CHARS = v4.MAX_QUOTE_CHARS
MAX_TEXT_CHARS = v4.MAX_TEXT_CHARS
FIELDS = v2.FIELDS
EXAMPLE_ARTICLE = v4.EXAMPLE_ARTICLE
EXAMPLE_FACTS = v4.EXAMPLE_FACTS
SYSTEM = v4.build_system(FIELDS)
user_message = v4.user_message


def messages(outlet: str, title: str, text: str) -> list[dict]:
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user_message(outlet, title, text)}]
