"""Extraction prompt, version 13: v11 (named speakers, the article's own words) with v12's count wording."""
from __future__ import annotations

from . import v11, v12

VERSION = "v13"
MAX_FACTS = v11.MAX_FACTS
MAX_QUOTE_CHARS = v11.MAX_QUOTE_CHARS
MAX_TEXT_CHARS = v11.MAX_TEXT_CHARS
FIELDS = v11.FIELDS
EXAMPLE_ARTICLE = v11.EXAMPLE_ARTICLE
EXAMPLE_FACTS = v11.EXAMPLE_FACTS
SYSTEM = v12.build_system(v11.SYSTEM)
user_message = v11.user_message


def messages(outlet: str, title: str, text: str) -> list[dict]:
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user_message(outlet, title, text)}]
