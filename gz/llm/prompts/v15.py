"""Extraction prompt, version 15: v14 with figures kept to the numbers the story is about.

On the corpus, v14 spends slots on background numbers written as bare figures (four in one Iran article: 81,000,
4,200, 7,068, 54,000) while it misses that article's dated event and a named claim. v15 changes the figures line
of the priority list only.
"""
from __future__ import annotations

from . import v14
from .v11 import _swap

VERSION = "v15"
MAX_FACTS = v14.MAX_FACTS
MAX_QUOTE_CHARS = v14.MAX_QUOTE_CHARS
MAX_TEXT_CHARS = v14.MAX_TEXT_CHARS
FIELDS = v14.FIELDS
EXAMPLE_ARTICLE = v14.EXAMPLE_ARTICLE
EXAMPLE_FACTS = v14.EXAMPLE_FACTS

FIG_OLD = "3. Counted or measured quantities (people, money, percentages, rates, sizes) as figures."
FIG_NEW = ("3. The counted or measured quantities the story is about (people, money, percentages, rates, sizes) as "
           "figures. Skip numbers that are only background.")


def build_system(base: str = v14.SYSTEM) -> str:
    return _swap(base, FIG_OLD, FIG_NEW)


SYSTEM = build_system()
user_message = v14.user_message


def messages(outlet: str, title: str, text: str) -> list[dict]:
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user_message(outlet, title, text)}]
