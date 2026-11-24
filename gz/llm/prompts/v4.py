"""Extraction prompt, version 4: written from docs/EXTRACTION.md, the agreed baseline.

What it adds over v1/v2 (each is a line in the baseline; scripts/coverage.py measures them):
  * what to extract, in priority order: the event first, then decisions, quantities, attributed claims,
    what happens next.
  * "stand alone": every fact names its subject (no "he", "the company", "the incident"), so it reads
    correctly alone and matches the same fact in another outlet.
  * a figure is a counted or measured quantity. A date is never a figure; it stays in its sentence.
  * skip page furniture (bylines, publish and update times, copyright lines, captions, subscribe prompts).
  * keep hedges; a thin or opinion article may yield only one or two facts.
The static text comes first and never changes between calls, so llama-server's prompt cache reuses it.
"""
from __future__ import annotations

import json

from . import v1

VERSION = "v4"
MAX_FACTS = v1.MAX_FACTS
MAX_QUOTE_CHARS = v1.MAX_QUOTE_CHARS
MAX_TEXT_CHARS = v1.MAX_TEXT_CHARS

FIELDS = v1.FIELDS  # kind, text, quote, who, label, value (see v3 for why not quote first)

EXAMPLE_ARTICLE = (
    "The Lakeview city council voted 5-2 on Tuesday to close the Elm Street pool by June. "
    "The vote followed a petition signed by 2,000 residents. "
    "Mayor Dana Ortiz said the pool needs $1.2 million in repairs the city cannot afford. "
    "Residents have 30 days to appeal the decision."
)
EXAMPLE_FACTS = [
    {"quote": "voted 5-2 on Tuesday to close the Elm Street pool by June",
     "text": "The Lakeview city council voted 5-2 on Tuesday to close the Elm Street pool by June.",
     "kind": "fact", "who": "", "label": "", "value": ""},
    {"quote": "Mayor Dana Ortiz said the pool needs $1.2 million in repairs",
     "text": "Lakeview Mayor Dana Ortiz says the Elm Street pool needs $1.2 million in repairs.",
     "kind": "claim", "who": "Mayor Dana Ortiz", "label": "", "value": ""},
    {"quote": "a petition signed by 2,000 residents",
     "text": "Lakeview residents delivered a petition signed by 2,000 people before the vote.",
     "kind": "figure", "who": "", "label": "petition signatures", "value": "2,000"},
    {"quote": "Residents have 30 days to appeal the decision",
     "text": "Lakeview residents have 30 days to appeal the council's decision to close the pool.",
     "kind": "fact", "who": "", "label": "", "value": ""},
]


def field_help(max_quote: int = MAX_QUOTE_CHARS) -> dict[str, str]:
    """The one-line description of each item field, as the prompt states it."""
    return {
        "quote": f'- "quote": words copied EXACTLY from the article, under {max_quote} characters. Copy, never paraphrase, and never join two sentences.',
        "text": '- "text": the fact as one short plain sentence that stands alone (see below).',
        "kind": '- "kind": "fact" for something the article states as true, "claim" for something a person or group says, "figure" for a counted or measured quantity.',
        "who": '- "who": for a claim, who said it, as the article names them. Otherwise "".',
        "label": '- "label": for a figure, what is counted or measured, in 2 to 6 words. Otherwise "".',
        "value": '- "value": for a figure, the number with its unit as the article gives it. Otherwise "".',
    }


def build_system(fields: tuple[str, ...] = FIELDS, max_facts: int = MAX_FACTS, max_quote: int = MAX_QUOTE_CHARS) -> str:
    example = [{f: item[f] for f in fields} for item in EXAMPLE_FACTS]
    help_ = field_help(max_quote)
    bullets = "\n".join(help_[f] for f in fields)
    return f"""You extract the key facts from one news article, for a digest that compares how different outlets report the same story.

Return JSON: {{"facts": [...]}} with at most {max_facts} items, most important first. Each item has these fields, written in this order:
{bullets}

What to extract, most important first:
1. The event: what happened, who did it, where, and when it happened. This is always the first fact.
2. Decisions and outcomes by named people or organisations (votes, rulings, orders, arrests, launches, resignations, deals) and what resulted.
3. Counted or measured quantities (people, money, percentages, rates, sizes) as figures. A date is never a figure: keep it in the sentence it belongs to.
4. What named people or organisations say, allege, predict or deny. These are claims, never facts.
5. What happens next: deadlines, scheduled dates, pending decisions.
Skip background and history, opinion without a named source, scene-setting, and page furniture such as bylines, publish or update times, copyright lines, captions, "read more" and subscribe prompts.

Every fact must:
- Stand alone: name who or what it is about. Never start with "he", "she", "it", "they", "this", "the company" or "the incident".
- Say one thing, and no more than its quote supports. Keep words like "allegedly", "at least" and "could".
- Have every number in "text" also written in "quote", or the fact is thrown away. If the number is in the next clause, make the quote longer to include it.

Rules: only use this article. If someone says it, it is a claim, never a fact. Skip questions and anything you are unsure of. Fewer good facts are better than many weak ones; a thin article or an opinion piece may have only one or two.

Example.
Article: {EXAMPLE_ARTICLE}
Output: {json.dumps({"facts": example}, ensure_ascii=False)}"""


SYSTEM = build_system()


def user_message(outlet: str, title: str, text: str) -> str:
    return f"Outlet: {outlet}\nHeadline: {title}\n\nArticle:\n{text}"


def messages(outlet: str, title: str, text: str) -> list[dict]:
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user_message(outlet, title, text)}]
