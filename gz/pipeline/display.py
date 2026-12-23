"""The last touch before a pipeline result is shown: labels and repeats on the Facts card. Rules only.

It runs on the page's copy, after the source-line check, the group check and the summary have used the lines
(digest.py), so none of them changes. It never changes a line's words, and never adds, removes or joins a match.
"""
from __future__ import annotations

import re

from . import related
from .verify import _outside_quotes

# Words that report speech, wider than the support check's cues: here they only decide whether a claim with no
# confirmed speaker is labelled "Attributed", so a wrong yes keeps a label and a wrong no leaves one off. Forms that are
# mostly nouns ("reports", "state", "post") are left out.
_REPORTS = re.compile(r"\b(?:according to|point(?:s|ed|ing) out|" + "|".join("""
    say says said saying tell tells told telling write writes wrote writing accuse accuses accused accusing acknowledges
    acknowledged admits admitted alleges alleged alleging announces announced announcing argue argues argued arguing asserts
    asserted cites cited citing claims claimed claiming concedes conceded concludes concluded confirms confirmed confirming
    contends contended criticised criticising criticized criticizing declared declares declaring denies denied denying
    describes described describing disclosed discloses estimated estimates explains explained explaining hailed hails hailing
    indicates indicated insists insisted insisting noted notes noting posted praised praises praising predicted predicts
    promised promises recalled recalls replied replies reported responded reveals revealed stated stating stressed stresses
    suggest suggests suggested suggesting teased teases testified testifies urged urges urging vowed vows warned warns warning
    """.split()) + r")\b", re.I)
_ASIDE = re.compile(r"\b(?:that|this|having|being) (?:being )?said,", re.I)  # "That said, ..." reports nobody's words
_QUOTATION = re.compile(r"[“\"]([^“”\"]+)")
_TRANSCRIPT = re.compile(r"^\W*[A-Z][A-Z.'’ -]{2,40}: ")  # "ORTIZ: Bring the boats in."
_QUOTED_WORDS = 5  # shorter ones are titles, nicknames and scare quotes


def speaks(text: str) -> bool:
    """Whether a sentence itself shows someone speaking: a word that reports speech, a quotation, or a transcript."""
    return bool(_REPORTS.search(_ASIDE.sub(" ", _outside_quotes(text))) or _TRANSCRIPT.match(text)
                or any(len(m[1].split()) >= _QUOTED_WORDS for m in _QUOTATION.finditer(text)))


def tidy(f: dict) -> dict:
    """Mutates and returns facts that have been through `check_lines`:
      * a line whose words an earlier line of the same outlet already shows is folded, as an exact repeat is; a
        longer line that adds words is left whole
      * a voice that is only such a repeat, or that a claim shows inside a longer quotation, is left out
      * a claim with no confirmed speaker gets `speaks` False when its sentence shows nobody speaking: it has no
        label then, and is left out if it was also only a repeat"""
    groups = {"matched": f["shared"], "voices": f["unique"], "claims": f["claims"]}
    earlier: list[tuple[str, dict]] = []
    for name, rows in groups.items():
        for row in rows:
            for x in row["lines"]:
                if not x.get("again"):
                    x["again"] = next((where for where, y in earlier if related.holds(y, x)), False)
            earlier += [(name, x) for x in row["lines"]]
    for row in f["claims"]:
        if not row.get("who") and not any(speaks(x["t"]) for x in row["lines"]):
            row["speaks"] = False
    claimed = [x for row in f["claims"] for x in row["lines"] if not x["again"]]

    def adds(row: dict) -> bool:
        return any(not x["again"] and not any(x["t"] != y["t"] and related.holds(y, x) for y in claimed) for x in row["lines"])

    f["unique"] = [r for r in f["unique"] if adds(r)]
    f["claims"] = [r for r in f["claims"] if r.get("moved") or r.get("speaks", True) or not all(x["again"] for x in r["lines"])]
    return f
