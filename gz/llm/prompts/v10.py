"""Extraction prompt, version 10: v4 plus two fields, in the same single call. An experiment.

  * status: how the article presents what the fact reports: happened, planned, denied or opinion (grammar-limited).
  * actor: who or what does or says it, copied from the article, so plain code can check that it is there.
Both are written last, so the model writes v4's fields first and in v4's order. scripts/status_eval.py measures it.
"""
from __future__ import annotations

import json

from . import v4

VERSION = "v10"
MAX_FACTS = v4.MAX_FACTS
MAX_QUOTE_CHARS = v4.MAX_QUOTE_CHARS
MAX_TEXT_CHARS = v4.MAX_TEXT_CHARS
FIELDS = (*v4.FIELDS, "status", "actor")

NEW_HELP = (
    '- "status": how the article presents the main thing in "text": "happened" (it took place, or is so now), '
    '"planned" (not yet: scheduled, expected, proposed or predicted), "denied" (someone denies or rejects it, or the '
    'article says it did not happen or is not so), "opinion" (a view or judgement). Someone saying a thing does not '
    'make it opinion.\n'
    '- "actor": who or what does or says it, copied exactly from the article. "" if the article names none.'
)
_EXAMPLE_EXTRA = [("happened", "The Lakeview city council"), ("happened", "Mayor Dana Ortiz"),
                  ("happened", "2,000 residents"), ("planned", "Residents")]
EXAMPLE_ARTICLE = v4.EXAMPLE_ARTICLE
EXAMPLE_FACTS = [{**item, "status": status, "actor": actor}
                 for item, (status, actor) in zip(v4.EXAMPLE_FACTS, _EXAMPLE_EXTRA, strict=True)]


def _swap(text: str, old: str, new: str) -> str:
    if text.count(old) != 1:  # v4 changed under this prompt
        raise ValueError("v10 can't be built from v4's prompt")
    return text.replace(old, new)


def _example(facts: list[dict], fields: tuple[str, ...]) -> str:
    return json.dumps({"facts": [{f: item[f] for f in fields} for item in facts]}, ensure_ascii=False)


_last_help = v4.field_help()[v4.FIELDS[-1]]
SYSTEM = _swap(_swap(v4.SYSTEM, _last_help, f"{_last_help}\n{NEW_HELP}"),
               _example(v4.EXAMPLE_FACTS, v4.FIELDS), _example(EXAMPLE_FACTS, FIELDS))
user_message = v4.user_message


def messages(outlet: str, title: str, text: str) -> list[dict]:
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user_message(outlet, title, text)}]
