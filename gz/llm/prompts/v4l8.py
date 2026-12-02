"""Extraction prompt, version 4l8: v4's wording with an item limit of 8 instead of 5.

Adopted 2026-12-01. On 40 new stories, three GPU seeds, scored on the groups the page shows after
the group check: right groups shown 20-22 → 29-30, wrong 1.6% → 3.3%, about 7 items per article against 5, output
348 → 487 tokens, CPU about ×1.33 per article. Needs `chat.max_tokens` 1024 (no answer was cut at that cap).
`scripts/limit_test.py`, results in `data/limit-test/run1/`.
"""
from __future__ import annotations

from . import v4

VERSION = "v4l8"
MAX_FACTS = 8
MAX_QUOTE_CHARS = v4.MAX_QUOTE_CHARS
MAX_TEXT_CHARS = v4.MAX_TEXT_CHARS
FIELDS = v4.FIELDS
EXAMPLE_ARTICLE = v4.EXAMPLE_ARTICLE
EXAMPLE_FACTS = v4.EXAMPLE_FACTS
SYSTEM = v4.build_system(FIELDS, MAX_FACTS)
user_message = v4.user_message


def messages(outlet: str, title: str, text: str) -> list[dict]:
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user_message(outlet, title, text)}]
