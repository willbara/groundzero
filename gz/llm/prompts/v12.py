"""Extraction prompt, version 12: v4l8 asking for as many facts as the article warrants, up to 8 (v9's wording).

v9 (v8's lean prompt with that wording at limit 8) covered 86% of the must-haves on Qwen against v4's 73% at limit 5.
v12 tests whether the count wording alone carries that gain onto v4's text, now that v4l8 also allows 8.
"""
from __future__ import annotations

from . import v4l8
from .v11 import _swap

VERSION = "v12"
MAX_FACTS = v4l8.MAX_FACTS
MAX_QUOTE_CHARS = v4l8.MAX_QUOTE_CHARS
MAX_TEXT_CHARS = v4l8.MAX_TEXT_CHARS
FIELDS = v4l8.FIELDS
EXAMPLE_ARTICLE = v4l8.EXAMPLE_ARTICLE
EXAMPLE_FACTS = v4l8.EXAMPLE_FACTS

COUNT_OLD = f"with at most {MAX_FACTS} items, most important first."
COUNT_NEW = f"with at most {MAX_FACTS} items, as many as the article warrants, most important first."


def build_system(base: str = v4l8.SYSTEM) -> str:
    return _swap(base, COUNT_OLD, COUNT_NEW)


SYSTEM = build_system()
user_message = v4l8.user_message


def messages(outlet: str, title: str, text: str) -> list[dict]:
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user_message(outlet, title, text)}]
