"""Extraction prompt, version 1. Stored as `prompt_version` on every run and shown in run history.

Written for small local models: one clear instruction, a tiny schema, short verbatim quotes, few facts.
The static instructions come first and never change between calls, so llama-server's prompt cache
(`cache_prompt`) reuses them; only the article varies. The grammar fixes the shape, not the truth:
every quote still goes through the support check.
"""
from __future__ import annotations

VERSION = "v1"
MAX_FACTS = 5
MAX_QUOTE_CHARS = 160
MAX_TEXT_CHARS = 200
FIELDS = ("kind", "text", "quote", "who", "label", "value")  # the order the model writes them (see schema.py)

SYSTEM = f"""You extract checkable facts from one news article.

Return JSON: {{"facts": [...]}} with at most {MAX_FACTS} items. Each item:
- "kind": "fact" for something the article states as true, "claim" for something a person or group says, "figure" for a number.
- "text": the fact in one short plain sentence of your own.
- "quote": words copied EXACTLY from the article that support it. Copy, do not paraphrase. Keep it short (under {MAX_QUOTE_CHARS} characters). Every number in "text" must appear in "quote".
- "who": for a claim, who said it, as the article names them. Otherwise "".
- "label": for a figure, what is counted or measured, in 2 to 6 words. Otherwise "".
- "value": for a figure, the number with its unit as the article gives it. Otherwise "".

Rules: only use this article. If someone says it, it is a claim, never a fact. Skip opinions, questions and anything you are unsure of. Fewer good facts are better than many weak ones."""


def user_message(outlet: str, title: str, text: str) -> str:
    return f"Outlet: {outlet}\nHeadline: {title}\n\nArticle:\n{text}"


def messages(outlet: str, title: str, text: str) -> list[dict]:
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user_message(outlet, title, text)}]
