"""Extraction prompt, version 17: v16 with v4's 160-character quote limit (see v16)."""
from __future__ import annotations

from . import v4, v16

VERSION = "v17"
MAX_FACTS = v16.MAX_FACTS
MAX_QUOTE_CHARS = v4.MAX_QUOTE_CHARS
MAX_TEXT_CHARS = v16.MAX_TEXT_CHARS
FIELDS = v16.FIELDS
EXAMPLE_ARTICLE = v16.EXAMPLE_ARTICLE
EXAMPLE_FACTS = v16.EXAMPLE_FACTS
SYSTEM = v16.build_system(MAX_QUOTE_CHARS)
user_message = v16.user_message


def messages(outlet: str, title: str, text: str) -> list[dict]:
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user_message(outlet, title, text)}]
