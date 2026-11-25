"""text_quality: how much article text we hold, which decides whether facts can be extracted.

  F  full text   extracted article body of at least FULL_MIN characters
  P  partial     no full text, but a feed summary of at least PART_MIN characters (a summary paragraph)
  T  teaser      a headline plus a line or two

PART_MIN was chosen on the demo fixture: summaries labelled teaser are at most 159 characters, partial
ones have a median of 198; 160 agrees with 133 of the 152 P/T labels. F cannot be judged from a
summary at all (the fixture's F items store short summaries), so it requires extracted full text.
"""
from __future__ import annotations

import re

FULL_MIN = 1200
PART_MIN = 160
WALL_NOTES = ("subscribe wall", "HTTP 401", "HTTP 402")  # fulltext_note of a page that stopped at a paywall
_WS = re.compile(r"\s+")


def classify(text: str, full_text: bool) -> str:
    n = len(_WS.sub(" ", text or "").strip())
    if full_text and n >= FULL_MIN:
        return "F"
    return "P" if n >= PART_MIN else "T"
