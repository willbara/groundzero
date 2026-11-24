"""Extraction prompt, version 5: v4 with one change, to the stand-alone rule.

v4 asked every fact to stand alone. On the GPU seed matrix that met its shape goals (no pronoun-led facts, one
date used as a figure) but its facts were dropped more often (6.1% against v3's 3.6%), nearly all by the
numbers rule: to name its subject, a fact also pulled in a number or date from elsewhere in the article
("the five baobabs", "on Nov. 12") that its quote did not carry. v5 allows names for context but not numbers
or dates, which is what the gate checks.
"""
from __future__ import annotations

from . import v1, v4

VERSION = "v5"
MAX_FACTS = v4.MAX_FACTS
MAX_QUOTE_CHARS = v4.MAX_QUOTE_CHARS
MAX_TEXT_CHARS = v4.MAX_TEXT_CHARS
FIELDS = v1.FIELDS
EXAMPLE_ARTICLE = v4.EXAMPLE_ARTICLE
EXAMPLE_FACTS = v4.EXAMPLE_FACTS

_OLD = ('- Stand alone: name who or what it is about. Never start with "he", "she", "it", "they", "this", '
        '"the company" or "the incident".')
_NEW = ('- Stand alone: name who or what it is about. Never start with "he", "she", "it", "they", "this", '
        '"the company" or "the incident". You may add a name for context, but never a number or a date that '
        'the quote does not contain.')
_SYSTEM = v4.build_system(FIELDS)
assert _SYSTEM.count(_OLD) == 1, "v4's stand-alone line changed; update v5"
SYSTEM = _SYSTEM.replace(_OLD, _NEW)

user_message = v4.user_message


def messages(outlet: str, title: str, text: str) -> list[dict]:
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user_message(outlet, title, text)}]
