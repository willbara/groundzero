"""Extraction prompt, version 11: v4l8 with a hard named-speaker rule and the article's own words.

v10's status and actor fields gave no coverage gain on Qwen (73.0% vs v4's 73.3% on the 117 must-haves) and left 3 to
10 claims per run with no named speaker, so v11 drops the fields and keeps the two ideas the item names:
  * a claim names its speaker in "who" and in "text", or it is left out;
  * the key subject and action use the article's own nouns and verbs (no synonyms), so the support check and the
    cross-outlet match see the article's words.
Everything else is v4l8's text, changed by exact swaps so a change to v4 breaks the build instead of drifting.
"""
from __future__ import annotations

from . import v4l8

VERSION = "v11"
MAX_FACTS = v4l8.MAX_FACTS
MAX_QUOTE_CHARS = v4l8.MAX_QUOTE_CHARS
MAX_TEXT_CHARS = v4l8.MAX_TEXT_CHARS
FIELDS = v4l8.FIELDS
EXAMPLE_ARTICLE = v4l8.EXAMPLE_ARTICLE
EXAMPLE_FACTS = v4l8.EXAMPLE_FACTS

WHO_OLD = '- "who": for a claim, who said it, as the article names them. Otherwise "".'
WHO_NEW = ('- "who": for a claim, the person or organisation that said it, as the article names them. Never empty for a '
           'claim. Otherwise "".')
MUST_OLD = "- Say one thing, and no more than its quote supports."
MUST_NEW = ("- Use the article's own words for who did what: its names and its verb for the main action, not synonyms.\n"
            "- Say one thing, and no more than its quote supports.")
RULE_OLD = "If someone says it, it is a claim, never a fact."
RULE_NEW = ("If someone says it, it is a claim, never a fact. A claim always names who said it, in \"who\" and in "
            "\"text\"; if the article does not say who, leave the claim out.")


def _swap(text: str, old: str, new: str) -> str:
    if text.count(old) != 1:  # v4 changed under this prompt
        raise ValueError(f"v11 can't be built from v4l8's prompt: {old[:40]!r}")
    return text.replace(old, new)


def build_system(base: str = v4l8.SYSTEM) -> str:
    return _swap(_swap(_swap(base, WHO_OLD, WHO_NEW), MUST_OLD, MUST_NEW), RULE_OLD, RULE_NEW)


SYSTEM = build_system()
user_message = v4l8.user_message


def messages(outlet: str, title: str, text: str) -> list[dict]:
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user_message(outlet, title, text)}]
