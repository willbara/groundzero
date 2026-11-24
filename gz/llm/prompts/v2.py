"""Extraction prompt, version 2. Stored as `prompt_version` on every run and shown in run history.

What changed from v1, and why (each is a hypothesis; scripts/bench.py --prompt v2 tests them):
  * quote first, then text. The output grammar makes the model write fields in schema order. In v1 it wrote
    the fact and then went looking for words to back it, which is where paraphrased quotes and numbers that
    weren't in the quote came from. Here it copies first and states the fact from what it copied.
  * importance. v1 asked for "checkable facts"; v2 asks for what a reader needs first, most important first,
    and newest development first in breaking news.
  * the number rule is its own line, with the consequence and the fix (widen the quote).
  * one worked example. Small models follow an example far better than a list of rules.
The static text comes first and never changes between calls, so llama-server's prompt cache reuses it.
"""
from __future__ import annotations

import json

from . import v1

VERSION = "v2"
MAX_FACTS = v1.MAX_FACTS
MAX_QUOTE_CHARS = v1.MAX_QUOTE_CHARS
MAX_TEXT_CHARS = v1.MAX_TEXT_CHARS

FIELDS = ("quote", "text", "kind", "who", "label", "value")

EXAMPLE_ARTICLE = (
    "The Lakeview city council voted 5-2 on Tuesday to close the Elm Street pool by June. "
    "Mayor Dana Ortiz said the pool needs $1.2 million in repairs the city cannot afford. "
    "Residents have 30 days to appeal the decision."
)
EXAMPLE_FACTS = [
    {"quote": "voted 5-2 on Tuesday to close the Elm Street pool by June",
     "text": "The Lakeview council voted 5-2 on Tuesday to close the Elm Street pool by June.",
     "kind": "fact", "who": "", "label": "", "value": ""},
    {"quote": "Mayor Dana Ortiz said the pool needs $1.2 million in repairs",
     "text": "Mayor Dana Ortiz says the pool needs $1.2 million in repairs.",
     "kind": "claim", "who": "Mayor Dana Ortiz", "label": "", "value": ""},
    {"quote": "Residents have 30 days to appeal the decision",
     "text": "Residents have 30 days to appeal the decision.",
     "kind": "figure", "who": "", "label": "appeal period", "value": "30 days"},
]

_FIELD_HELP = {
    "quote": f'- "quote": words copied EXACTLY from the article, under {MAX_QUOTE_CHARS} characters. Copy, never paraphrase, and never join two sentences.',
    "text": '- "text": the fact as one short plain sentence, stated only from what the quote says.',
    "kind": '- "kind": "fact" for something the article states as true, "claim" for something a person or group says, "figure" for a number.',
    "who": '- "who": for a claim, who said it, as the article names them. Otherwise "".',
    "label": '- "label": for a figure, what is counted or measured, in 2 to 6 words. Otherwise "".',
    "value": '- "value": for a figure, the number with its unit as the article gives it. Otherwise "".',
}


def build_system(fields: tuple[str, ...]) -> str:
    """The v2 instructions with the item fields described, and the example shown, in the given order."""
    example = [{f: item[f] for f in fields} for item in EXAMPLE_FACTS]
    bullets = "\n".join(_FIELD_HELP[f] for f in fields)
    return f"""You extract the key checkable facts from one news article.

Return JSON: {{"facts": [...]}} with at most {MAX_FACTS} items, most important first. Each item has these fields, written in this order:
{bullets}

Choose what a reader needs first: what happened, who did it or decided it, where and when, and the key numbers (counts, amounts, dates, deadlines). Skip background, history, reactions and scene-setting. If the article reports a new development, lead with it.

Numbers: every number in "text" must also be written in "quote", or the fact is thrown away. If the number is in the next clause, make the quote longer to include it.

Rules: only use this article. If someone says it, it is a claim, never a fact. Skip opinions, questions and anything you are unsure of. Fewer good facts are better than many weak ones.

Example.
Article: {EXAMPLE_ARTICLE}
Output: {json.dumps({"facts": example}, ensure_ascii=False)}"""


SYSTEM = build_system(FIELDS)


def user_message(outlet: str, title: str, text: str) -> str:
    return f"Outlet: {outlet}\nHeadline: {title}\n\nArticle:\n{text}"


def messages(outlet: str, title: str, text: str) -> list[dict]:
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user_message(outlet, title, text)}]
