"""Extraction prompt, version 7: roomy. Experiment: v4's instructions with looser limits.

v4 allows 5 facts of at most 160-character quotes. Models average about 4.4 facts, so the cap may be binding,
and a short quote is the usual reason a number is not in the quote. v7 allows up to 8 facts and quotes of up to
240 characters, and asks for as many as the article warrants, most important first. The cost is output length
(about 60% more tokens at the cap), which matters on the CPU target; benchmark with --max-tokens 960.
"""
from __future__ import annotations

from . import v4

VERSION = "v7"
MAX_FACTS = 8
MAX_QUOTE_CHARS = 240
MAX_TEXT_CHARS = v4.MAX_TEXT_CHARS
FIELDS = v4.FIELDS
EXAMPLE_ARTICLE = v4.EXAMPLE_ARTICLE
EXAMPLE_FACTS = v4.EXAMPLE_FACTS

_OLD = f"with at most {MAX_FACTS} items, most important first. Each item"
_NEW = (f"with at most {MAX_FACTS} items, most important first: include as many as the article warrants, and "
        "stop when what is left is minor. Each item")
_SYSTEM = v4.build_system(FIELDS, MAX_FACTS, MAX_QUOTE_CHARS)
assert _SYSTEM.count(_OLD) == 1, "v4's item-count sentence changed; update v7"
SYSTEM = _SYSTEM.replace(_OLD, _NEW)
user_message = v4.user_message


def messages(outlet: str, title: str, text: str) -> list[dict]:
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user_message(outlet, title, text)}]
