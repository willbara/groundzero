"""Extraction prompt, version 16: v9 (v8's lean prompt, 8 facts, 240-character quotes) with v14's three fixes.

v9 covers the most must-haves at today's settings (85.1% against v4l8's 79.0%) but breaks the shape rule in 2 of 4
runs. v14 is the only prompt that met it on every run, through three lines: a claim's speaker is never empty, the
article's own words for who did what, and a date or year is never a figure's value. v16 adds those to v9.
v17 is the same with v4's 160-character quotes, to tell the quote length's share of v9's coverage apart.
"""
from __future__ import annotations

from . import v8, v9, v11, v14
from .v11 import _swap

VERSION = "v16"
MAX_FACTS = 8
MAX_QUOTE_CHARS = v9.MAX_QUOTE_CHARS
MAX_TEXT_CHARS = v9.MAX_TEXT_CHARS
FIELDS = v9.FIELDS
EXAMPLE_ARTICLE = v9.EXAMPLE_ARTICLE
EXAMPLE_FACTS = v9.EXAMPLE_FACTS

ALONE_OLD = "A claim always names who said it."
ALONE_NEW = ("A claim always names who said it, in \"who\" and in \"text\"; if the article does not say who, leave the "
             "claim out. Use the article's own words for who did what: its names and its verb for the main action, "
             "not synonyms.")


def build_system(max_quote: int = MAX_QUOTE_CHARS) -> str:
    base = v8.build_system(FIELDS, MAX_FACTS, max_quote, roomy=True)
    base = _swap(_swap(base, v11.WHO_OLD, v11.WHO_NEW), v14.VALUE_OLD, v14.VALUE_NEW)
    return _swap(base, ALONE_OLD, ALONE_NEW)


SYSTEM = build_system()
user_message = v9.user_message


def messages(outlet: str, title: str, text: str) -> list[dict]:
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user_message(outlet, title, text)}]
