"""Extraction prompt, version 14: v11 with the date rule moved onto the figure fields.

At limit 8, v4l8 and v11 both write 3 to 7 figures per run whose value is only a date ("2009", "May 2024", "August
8, 2028"), over the shape rule's 2. v4 says "A date is never a figure" once, in the priority list; v14 also says it
where the model writes the figure's fields, and says what to do instead.
"""
from __future__ import annotations

from . import v11
from .v11 import _swap

VERSION = "v14"
MAX_FACTS = v11.MAX_FACTS
MAX_QUOTE_CHARS = v11.MAX_QUOTE_CHARS
MAX_TEXT_CHARS = v11.MAX_TEXT_CHARS
FIELDS = v11.FIELDS
EXAMPLE_ARTICLE = v11.EXAMPLE_ARTICLE
EXAMPLE_FACTS = v11.EXAMPLE_FACTS

VALUE_OLD = '- "value": for a figure, the number with its unit as the article gives it. Otherwise "".'
VALUE_NEW = ('- "value": for a figure, the number with its unit as the article gives it. Otherwise "". A date or a year '
             'is never a value: a fact about when something happened has kind "fact".')


def build_system(base: str = v11.SYSTEM) -> str:
    return _swap(base, VALUE_OLD, VALUE_NEW)


SYSTEM = build_system()
user_message = v11.user_message


def messages(outlet: str, title: str, text: str) -> list[dict]:
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user_message(outlet, title, text)}]
