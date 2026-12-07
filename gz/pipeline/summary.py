"""The story summary: a few sentences at the top of a story, written by the loaded chat model from the
lines the Facts card shows. Each written sentence shortens exactly one of those lines, and names it.

Nothing the model writes is shown on its say-so (rule 11). Plain code checks every written sentence against the one
line it shortens (`sentence_fails`): every number, name, quoted word and content word must be in that line, a hedge
("could", "reportedly") or a negation in the line must stay, and a claim must keep its speaker. A sentence may not
join facts from two lines: on the tuning set, joined facts were where the model distorted. A failed
sentence after the first is left out; if the first fails, or fewer than two sentences or two outlets are left, the
card shows the lines themselves instead, word for word with their outlets ("picked"); if those are all from one
outlet, one line from another outlet is added. Fewer than two lines or two outlets: no card.

One call per extracted story (a rule 7 exception, approved 2026-11-30), made in `facts_job.do_diff` after the group
check. Fails closed: a failed call saves no lines and the page shows no card. The page re-checks the saved lines
against the lines it shows (`recheck`) on every build.
"""
from __future__ import annotations

import asyncio
import copy
import hashlib
import json
import re
from collections.abc import Awaitable, Callable, Sequence
from datetime import datetime

import numpy as np

from ..llm.embed import Embedder
from ..time import DEFAULT_TZ

# The dates the summary model reads. Fixed on purpose: Settings → Time zone does not change them, so the frozen summary
# design and its saved cards stay as tested.
MODEL_TZ = DEFAULT_TZ
from . import related
from .verify import _fold, _lacking, check_lines, other_speaker, says

VERSION = "sum1"
CANDIDATE = "sum2"
REPEAT_SIMILARITY = 0.95
MAX_LINES, CLIP, MAX_SENTENCES, MAX_WORDS = 12, 500, 4, 40
PER_OUTLET = 3  # lines one outlet may put in the model's list: a story's first outlet cannot fill all 12
MAX_TOKENS, TEMPERATURE, SEED = 300, 0.0, 42

PROMPT = (
    'You write a short summary of one news story from the numbered sentences below.\n'
    'Each numbered sentence is from one outlet, with its outlet and publication time.\n'
    'Choose 2 to 4 of them, in the order a reader should read them:\n'
    '1. the newest development: what happened, who did it, where;\n'
    '2. what led to it, or what it means, only if a sentence says it;\n'
    '3. what happens next, only if a sentence says it.\n'
    'Shorten each one you choose into one short, plain sentence: keep its main fact with the same names, numbers '
    'and dates, and drop side details. Use only that sentence\'s own words; do not join facts from two sentences, '
    'and add nothing, not even a name the sentence leaves to "he" or "there". Keep words like "could", "may", '
    '"reportedly" and "not". When a sentence is a claim, write that '
    'the speaker said it. Do not write the outlet names or publication times. Leave out background and opinion. '
    'Each sentence must tell the reader something the earlier ones did not: two outlets often report the same point, '
    'so choose it once.\n'
    'Return JSON: {"summary": [{"from": 3, "text": "..."}]}.\n\n'
    'Examples.\n'
    'Story: Council votes to close pool\n'
    '1. City Times · published Nov 3, 9:10 AM — The council voted 5-2 on Tuesday to close the Elm Street pool, which '
    'has served the east side since 1962.\n'
    '2. Metro News · published Nov 3, 10:02 AM — After the 5-2 vote, the council said the site could reopen as a '
    'park next year.\n'
    '3. Metro News · published Nov 3, 10:02 AM (claim by Ana Ruiz) — Repairs would have cost $1.2 million, '
    'Mayor Ana Ruiz said.\n'
    '4. City Times · published Nov 3, 9:10 AM — The pool opened in 1962.\n'
    '{"summary": [{"from": 1, "text": "The council voted 5-2 on Tuesday to close the Elm Street pool."}, '
    '{"from": 3, "text": "Mayor Ana Ruiz said repairs would have cost $1.2 million."}, '
    '{"from": 2, "text": "The council said the site could reopen as a park next year."}]}\n'
    'Story: Storm cuts power\n'
    '1. Coast Daily · published Jan 8, 6:00 AM — About 40,000 homes lost power overnight as the storm, the third this '
    'month, hit the coast.\n'
    '2. Bay Wire · published Jan 8, 7:15 AM — The storm left about 40,000 homes without power.\n'
    '3. Bay Wire · published Jan 8, 7:15 AM — Crews expect to restore most power by Friday.\n'
    '{"summary": [{"from": 1, "text": "About 40,000 homes lost power overnight as the storm hit the coast."}, '
    '{"from": 3, "text": "Crews expect to restore most power by Friday."}]}')
SCHEMA = {"type": "object", "properties": {"summary": {
    "type": "array", "maxItems": MAX_SENTENCES, "items": {
        "type": "object", "properties": {"from": {"type": "integer"}, "text": {"type": "string"}},
        "required": ["from", "text"], "additionalProperties": False}}},
    "required": ["summary"], "additionalProperties": False}

CANDIDATE_PROMPT = (
    "Use the story title only to identify the story. Copy names exactly from the numbered line you cite, "
    "including a surname on its own. Use lines from at least two different outlets.\n\n" + PROMPT
)


# ── the lines the model may cite ────────────────────────────────────────────

def _line(x: dict, kind: str, who: str | None = None) -> dict:
    out = {k: x[k] for k in ("o", "a", "f", "s", "e", "t")}
    out["k"] = kind
    if who:
        out["who"] = who
    return out


def lines_of(shown: dict, arts: Sequence, version: str = VERSION) -> list[dict]:
    """The story's lines as its Facts card shows them (`shown` has been through `check_lines`), in article-time
    order: one line per matched group, each individual voice, and each claim whose sentence shows its speaker.
    At most MAX_LINES, and PER_OUTLET from any one outlet (a 12-line list was once 7 from one outlet, the model took
    its three sentences from that outlet, and the card failed on outlets): every matched line first, then the others
    in article-time order."""
    original = _lines_of(shown, arts, version)
    if version == CANDIDATE:
        balanced = _lines_of(shown, arts, version, balance=True)
        if _outlets(balanced) >= _outlets(original):
            return balanced
    return original


def _lines_of(shown: dict, arts: Sequence, version: str, *, balance: bool = False) -> list[dict]:
    at = {a.id: a.at for a in arts}
    out: list[dict] = []
    seen: set[tuple[str, str]] = set()
    matched_per_outlet: dict[str, int] = {}

    def add(x: dict, kind: str, who: str | None = None) -> None:
        if x.get("again") or (version == CANDIDATE and x["f"] == "title") or related.seen_as(x) in seen:
            return
        seen.add(related.seen_as(x))
        out.append(_line(x, kind, who))

    for row in shown.get("shared", []):
        candidates = row.get("lines", [])
        if version == CANDIDATE:
            candidates = [x for x in candidates if x["f"] != "title" and not x.get("again")]
        if balance:
            candidates = [x for x in candidates
                          if related.seen_as(x) not in seen and matched_per_outlet.get(x["o"], 0) < PER_OUTLET]
        if candidates:
            line = min(candidates, key=lambda x: (matched_per_outlet.get(x["o"], 0), at.get(x["a"]),
                                                  x["f"] != "title", x["s"]))
            add(line, "matched")
            if balance:
                matched_per_outlet[line["o"]] = matched_per_outlet.get(line["o"], 0) + 1
    for row in shown.get("unique", []):
        if row.get("lines"):
            add(row["lines"][0], "voice")
    for row in shown.get("claims", []):
        if row.get("lines") and row.get("who"):
            add(row["lines"][0], "claim", row["who"])
    key = lambda x: (at.get(x["a"]) or datetime.min, x["a"], x["f"] != "title", x["s"])  # noqa: E731
    matched = [x for x in out if x["k"] == "matched"]
    rest = sorted((x for x in out if x["k"] != "matched"), key=key)
    kept: list[dict] = []
    per: dict[str, int] = {}
    for x in matched + rest:
        if len(kept) < MAX_LINES and per.get(x["o"], 0) < PER_OUTLET:
            kept.append(x)
            per[x["o"]] = per.get(x["o"], 0) + 1
    return sorted(kept, key=key)


def _when(dt) -> str:
    try:
        from zoneinfo import ZoneInfo
        d = dt.astimezone(ZoneInfo(MODEL_TZ))
        return f"{d:%b} {d.day}, {d.hour % 12 or 12}:{d:%M} {'AM' if d.hour < 12 else 'PM'}"
    except (AttributeError, ValueError, TypeError):
        return str(dt)


def prompt_text(title: str, lines: Sequence[dict], names: dict[str, str], arts: Sequence) -> str:
    at = {a.id: a.at for a in arts}
    rows = [f"Story: {' '.join(title.split())}"]
    for n, x in enumerate(lines, 1):
        claim = f" (claim by {x['who']})" if x["k"] == "claim" else ""
        rows.append(f"{n}. {names.get(x['o'], x['o'])} · published {_when(at.get(x['a']))}{claim} — "
                    f"{' '.join(x['t'].split())[:CLIP]}")
    return "\n".join(rows)


# ── the code check ──────────────────────────────────────────────────────────

_WORD = re.compile(r"[A-Za-z][A-Za-z'’\-]*")
# Words that join facts, not facts: a sentence may use them though its line does not. Hedges and negations are
# here too; their own rule (_HEDGE, _NEG) decides them.
JOINERS = frozenset("""
a an the and or but nor so yet for of to in on at by from with without into onto over under after before during
while as than then that this these those there here it its it's they them their he him his she her we our you your
i is are was were be been being has have had do does did will would can could may might must shall should also
not no never who whom whose which what when where why how all any both each more most some such only just about
up out off again once said says say saying told tell according claimed claims alleged added adds stated
states noted announced reported report reports though although however including like other
""".split())
_ATTRIB = re.compile(r"\b(?:said|says|say|told|tells|according to|per|claimed|claims|claim|claiming|alleged|alleges|"
                     r"alleging|accused|accuses|accusing|stated|states|announced|announces|added|adds|noted|notes|"
                     r"argued|argues|warned|warns|insisted|insists|denied|denies|wrote|writes|reported|reports|stating|"
                     r"saying|called|calling|calls|urged|urges|urging)\b", re.I)
_NEG = re.compile(r"\b(?:not|no|never|none|nobody|neither|nor|without|declined|denied|denies)\b|n[’']t\b", re.I)
_HEDGE = re.compile(r"\b(?:could|may|might|reportedly|allegedly|alleged|believed|likely|possibly|possible|suspected|"
                    r"expected|would|if|unconfirmed|appears?|apparently|potential|potentially)\b", re.I)
# The line says where its fact comes from; a sentence that keeps the fact must keep that it was said or reported.
_SOURCED = re.compile(r"\b(?:according to|said|says|told|reported|reports|reportedly)\b", re.I)
_QUOTED = re.compile(r"[“\"]([^“”\"]{3,})[”\"]")
# A written sentence that opens with a person as its subject ("He hopes…") and follows a claim by a named speaker
# reads as that speaker ("Trump said … He hopes …"). Shortened prose must not guess who "he" is, so such a sentence
# is left out. A source line shown whole (the picked form) is exact and keeps the pronoun. A claim by the same
# speaker, or a sentence after a plain line, is not refused: the pronoun then has only one person it can mean.
# Possessives ("His publicist said…") and "it" are left alone.
_DANGLING = re.compile(r"^(?:he|she)\b", re.I)
_SUFFIX = re.compile(r"(?:'s|’s|ies|es|s|ed|ing|ly)$")


def _stem(w: str) -> str:
    w = w.lower().replace("’", "'").strip("'-")
    cut = _SUFFIX.sub("", w)
    return (cut if len(cut) >= 3 else w).rstrip("e")


def _words(t: str) -> list[str]:
    return [w.strip("'-") for w in _WORD.findall(t.replace("’", "'")) if w.strip("'-")]


def _names(t: str) -> list[str]:
    """Capitalised words and acronyms, each part of a hyphenated name on its own, minus a possessive. The first
    word counts too, unless it is a joining word ("The", "After")."""
    out = []
    for i, w in enumerate(_words(t)):
        for part in w.split("-"):
            part = re.sub(r"['’]s?$", "", part)
            if not part or not part[0].isupper():
                continue
            if i == 0 and part.lower() in JOINERS:
                continue
            out.append(part)
    return out


def uncovered(text: str, source: str) -> list[str]:
    """The content words of `text` whose stem is not in `source`."""
    have = {_stem(w) for w in _words(source)} | {_stem(p) for w in _words(source) for p in w.split("-")}
    return [w for w in _words(text) if w.lower() not in JOINERS and _stem(w) not in have
            and not all(_stem(p) in have for p in w.split("-"))]


def sentence_fails(text: str, line: dict) -> str:
    """Why this written sentence may not be shown as a shortening of `line`, or "" if it may."""
    t = " ".join(text.split())
    if not t:
        return "empty"
    if len(t.split()) > MAX_WORDS:
        return "too long"
    src = line["t"]
    source = src + (f"\n{line['who']}" if line.get("who") else "")  # a claim's speaker, as the model was shown it
    if _lacking(t, src, False):
        return "number not in its line"
    low = {w.lower() for w in _words(source)} | {p.lower() for w in _words(source) for p in w.split("-")}
    low |= {re.sub(r"['’]s?$", "", w) for w in low}
    if any(n.lower() not in low and not _starts_one(n.lower(), low) for n in _names(t)):
        return "name not in its line"
    if any(_fold(q.strip())[0].strip(" .,;:") not in _fold(src)[0] for q in _QUOTED.findall(t)):
        return "quote not in its line"
    if uncovered(t, source):
        return "word not in its line"
    if _NEG.search(t) and not _NEG.search(src):
        return "negation added"
    if _HEDGE.search(t) and not _HEDGE.search(src):
        return "hedge added"
    if _kept_without(_NEG, src, t):
        return "negation dropped"
    if _kept_without(_HEDGE, src, t):
        return "hedge dropped"
    if line.get("k") == "claim" and not _keeps_speaker(t, line):
        return "claim written as fact"
    if _SOURCED.search(src) and not (_ATTRIB.search(t) or re.search(r"\breportedly\b", t, re.I)):
        return "attribution dropped"
    return ""


def verbatim(text: str, line_text: str) -> bool:
    """The sentence is the line's own words, ignoring case, punctuation and quote marks. A headline shown whole is
    the outlet's text; one that is shortened or rewritten as prose is refused ("headline used as prose")."""
    norm = lambda t: re.sub(r"[^0-9a-z]", "", t.lower().replace("\u2019", "'").replace("\u201c", '"')  # noqa: E731
                            .replace("\u201d", '"'))
    return bool(norm(text)) and norm(text) == norm(line_text)


REPEAT_RUN = 5  # words in the same order that make two sentences one point (docs/research/SUMMARY.md)


def body_point(a: dict | None, b: dict | None) -> bool:
    """Both are the story's body lines: a headline is not a point of its own, so it is never compared."""
    return bool(a and b and a.get("f") != "title" and b.get("f") != "title")


def _tokens(t: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", t.lower().replace("\u2019", "'").replace("'", ""))


def _same_point(a: str, b: str) -> bool:
    """Two sentences make one point when they share a run of REPEAT_RUN words in the same order, and that run has at
    least two words which are not joining words ("and", "the"). A shared name alone is not enough."""
    from difflib import SequenceMatcher
    ta, tb = _tokens(a), _tokens(b)
    m = SequenceMatcher(None, ta, tb, autojunk=False).find_longest_match(0, len(ta), 0, len(tb))
    run = ta[m.a:m.a + m.size]
    return m.size >= REPEAT_RUN and sum(w not in JOINERS for w in run) >= 2


def _kept_without(rx: re.Pattern, src: str, t: str) -> bool:
    """Whether the sentence keeps a word the line negates or hedges ("not due", "could threaten") but none of the
    line's negations or hedges: the first content word after each one in the line is what it governs. A sentence
    that leaves out the whole negated or hedged part passes."""
    if rx.search(t):
        return False
    mine = {_stem(w) for w in _words(t)}
    for m in rx.finditer(src):
        after = [w for w in _words(src[m.end():]) if w.lower() not in JOINERS][:1]
        if after and _stem(after[0]) in mine:
            return True
    return False


def _starts_one(name: str, words: set[str]) -> bool:
    """"Iran" for "Iranian": a name of four letters or more that a word of the line starts with."""
    return len(name) >= 4 and any(w.startswith(name) for w in words)


def _keeps_speaker(text: str, line: dict) -> bool:
    if not _ATTRIB.search(text):
        return False
    for who in filter(None, line.get("who", "").split(" · ")):
        if says(who, text):
            return True
        # A place qualifier can belong to the subject. Require the full qualified speaker in both sentences.
        qualified = rf"(?<![\w'-]){re.escape(who)} of [A-Z][\w'’-]*(?: [A-Z][\w'’-]*){{0,3}}"
        for name in re.findall(qualified, line["t"]):
            if (says(name, line["t"], allow_surname=False) and says(name, text, allow_surname=False)
                    and not other_speaker(name, text)):
                return True
    return False


# ── the call, and what is kept ──────────────────────────────────────────────

def _outlets(lines: Sequence[dict]) -> int:
    return len({x["o"] for x in lines})


_FREE_NUM = re.compile(r"(?<![\w.])\d[\d,.]*\d(?![\w])")


def _repeats(a: str, b: str) -> bool:
    """Two sentences that report the same statement: they quote the same words (four or more), or they share a
    figure of two digits or more, standing alone (not "G20"), and a name. On the tuning set, the first caught a
    quotation repeated in two outlets' lines (with a headline line it was the same "Nobody's forcing anybody"
    sentence), and the second caught "died at 85" and "died on Saturday aged 85"."""
    quote = lambda t: [_fold(q.strip())[0].strip(" .,;:!?") for q in _QUOTED.findall(t)]  # noqa: E731
    if any(q and r and len(q.split()) >= 4 and (q in r or r in q) for q in quote(a) for r in quote(b)):
        return True
    figs = lambda t: {n.replace(",", "") for n in _FREE_NUM.findall(t)}  # noqa: E731
    return bool(figs(a) & figs(b)) and bool({n.lower() for n in _names(a)} & {n.lower() for n in _names(b)})


def _speaker_key(who: str) -> str:
    """A claims speaker's surname, for comparing "President Trump" with "Donald Trump"."""
    parts = [w for w in _words(who or "") if w[0].isupper()]
    return parts[-1].lower() if len(parts) >= 2 else ""


def _same_statement(a: str, ia: dict, b: str, ib: dict) -> bool:
    """Two claims from different outlets, by the same speaker, that name the same two other people or places: on the
    tuning set, that was one statement reported twice in different words ("on the same wavelength" and "held similar
    views"). The speaker's own name does not count as one of the two; a second claim about a different subject does
    not qualify."""
    if ia.get("k") != "claim" or ib.get("k") != "claim" or ia.get("o") == ib.get("o"):
        return False
    key = _speaker_key(ia.get("who", ""))
    if not key or key != _speaker_key(ib.get("who", "")):
        return False
    speaker = {n.lower() for n in _names(ia.get("who", ""))} | {n.lower() for n in _names(ib.get("who", ""))}
    shared = {n.lower() for n in _names(a)} & {n.lower() for n in _names(b)}
    return len(shared - speaker) >= 2


def build(data, lines: Sequence[dict], version: str = VERSION) -> dict:
    """The saved summary from the model's reply: {v, form, sentences: [{text, from}], lines, dropped, fail}. `from`
    is an index into `lines`, the lines shortened, in reading order. A sentence after the first that fails the check
    is left out (`dropped`, kept for checking), as is a second sentence from a line already used, one that quotes
    the same words, shares a figure and name, or reports one statement the same speaker made twice, and a voice
    sentence that opens with a person pronoun after a claim by a named speaker. The card falls back to the picked
    form when the first sentence fails, or fewer than two sentences or two outlets are left.
    No card: `lines` is empty."""
    items = data.get("summary") if isinstance(data, dict) else None
    tried: list[tuple[str, dict | None, str]] = []
    used: set[int] = set()
    for item in (items if isinstance(items, list) else [])[:MAX_SENTENCES]:
        if not isinstance(item, dict):
            continue
        n = item.get("from")
        text = " ".join(str(item.get("text") or "").split())
        if not isinstance(n, int) or isinstance(n, bool) or not 1 <= n <= len(lines):
            tried.append((text, None, "no line named"))
            continue
        line = lines[n - 1]
        if n in used:
            why = "line used twice"
        elif line["f"] == "title" and (version == CANDIDATE or not verbatim(text, line["t"])):
            why = "headline used as prose"
        else:
            why = sentence_fails(text, line)
        tried.append((text, line, why))
        used.add(n)
    for i, (t, x, why) in enumerate(tried):  # a later sentence making an earlier one's point again
        if not why and (k := next((j for j, (u, xu, w) in enumerate(tried[:i])
                                   if not w and (_repeats(u, t) or (x and xu and _same_statement(u, xu, t, x))
                                                 or (version != CANDIDATE and body_point(xu, x) and _same_point(u, t)))), None)) is not None:
            tried[i] = (t, x, f"repeats sentence {k + 1}")
    # A sentence that opens with a person pronoun and follows a claim by a named speaker reads as that speaker
    # ("Trump said … He hopes …"), so a voice sentence written that way is left out. A claim by the same speaker,
    # or a sentence after a plain line, is not refused: the pronoun then has only one person it can mean.
    prev: dict | None = None
    for i, (t, x, why) in enumerate(tried):
        if why:
            continue
        if _DANGLING.match(t) and prev and prev.get("k") == "claim" and (x is None or x.get("k") != "claim"):
            tried[i] = (t, x, "dangling pronoun")
            continue
        prev = x
    kept = [(t, x) for t, x, why in tried if not why]
    cited = [x for _, x in kept]
    dropped = [{"text": t, "line": x["t"] if x else "", "fail": why} for t, x, why in tried if why]
    fail = ("no sentences" if not tried else f"sentence 1: {tried[0][2]}" if tried[0][2]
            else "fewer than 2 sentences" if len(kept) < 2 else "fewer than 2 outlets" if _outlets(cited) < 2 else "")
    if fail:
        # A card that fell back only because a repeat or a dangling pronoun was removed must not show that line
        # again word for word: the picked form would repeat the same fault. Any other fallback keeps the cited
        # lines as they are; those are exact outlet sentences even when the model's shortening of one failed.
        drop = {id(x) for _, x, why in tried if x and why.startswith(("repeats sentence", "dangling pronoun"))}
        named = [i for i in dict.fromkeys(id(x) for _, x, _ in tried if x) if i not in drop]
        by_id = {id(x): x for _, x, _ in tried if x}
        shown: list[dict] = []  # a line making a point already shown is left out, as a sentence would be
        for i in named:
            if version == CANDIDATE or not any(body_point(y, by_id[i]) and _same_point(by_id[i]["t"], y["t"]) for y in shown):
                shown.append(by_id[i])
        pool = [x for x in lines if id(x) not in drop]
        return as_picked({"v": version, "form": "written", "sentences": [], "lines": shown,
                          "dropped": dropped, "fail": fail}, pool)
    return {"v": version, "form": "written", "lines": cited, "dropped": dropped, "fail": "",
            "sentences": [{"text": t, "from": i} for i, (t, _) in enumerate(kept)]}


def as_picked(s: dict, pool: Sequence[dict] = ()) -> dict:
    """The fallback: the cited lines word for word, at most MAX_SENTENCES of them, in the order first cited. When
    the model cited lines from one outlet only, one line from another outlet (`pool` is the list it chose from; a
    matched line first, then reading order) takes the last place, so a story many outlets told still gets a card.
    Nothing the model cited is needed for that line to be shown: it is an outlet's own sentence, as every picked
    line is. No lines cited: no card."""
    lines = list(s["lines"])
    if lines and _outlets(lines) < 2:
        have = {x["o"] for x in lines}
        more = next((x for x in sorted(pool, key=lambda x: x["k"] != "matched") if x["o"] not in have
                     and (s.get("v") == CANDIDATE or not any(body_point(y, x) and _same_point(x["t"], y["t"]) for y in lines))), None)
        if more:
            lines = lines[:MAX_SENTENCES - 1] + [more]
    lines = lines[:MAX_SENTENCES]
    if len(lines) < 2 or _outlets(lines) < 2:
        lines = []
    return {**s, "form": "picked", "lines": lines}


async def remove_repeated_sentences(result: dict, embed: Callable[[list[str]], Awaitable[np.ndarray]]) -> dict:
    """Keep the earliest of near-identical sentences, using normalized vectors for the words shown."""
    lines, sentences = result["lines"], result["sentences"]
    texts = [s["text"] for s in sentences] if result["form"] == "written" else [x["t"] for x in lines]
    if len(texts) < 2:
        return result
    vectors = await embed(texts)
    similarities = vectors @ vectors.T
    kept: list[int] = []
    dropped = list(result["dropped"])
    for index, line in enumerate(lines):
        previous = next((i for i in kept if similarities[i, index] >= REPEAT_SIMILARITY), None)
        if previous is None:
            kept.append(index)
        else:
            dropped.append({"text": texts[index], "line": line["t"], "fail": f"repeats sentence {previous + 1}"})
    selected = [lines[i] for i in kept]
    if len(selected) < 2 or _outlets(selected) < 2:
        return {**result, "lines": [], "sentences": [], "dropped": dropped,
                "fail": "fewer than 2 distinct lines or outlets"}
    return {**result, "lines": selected, "dropped": dropped,
            "sentences": [{"text": sentences[i]["text"], "from": j} for j, i in enumerate(kept)] if sentences else []}


def prompt_for(version: str) -> str:
    return CANDIDATE_PROMPT if version == CANDIDATE else PROMPT


def request_key(model: str, messages: list[dict], embed_model: str = "") -> str:
    sent = [model, messages, SCHEMA, MAX_TOKENS, TEMPERATURE, SEED, True]
    if embed_model:
        sent.extend((CANDIDATE, embed_model, REPEAT_SIMILARITY))
    return hashlib.sha256(json.dumps(sent, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


async def make(chat, facts: dict, arts: Sequence, title: str, names: dict[str, str], sem: asyncio.Semaphore,
               model: str = "", saved: Callable[[str], dict | None] = lambda key: None,
               *, version: str = VERSION, embedder: Embedder | None = None
               ) -> tuple[dict, tuple[str, int, dict] | None]:
    """(the summary for one checked pipeline result, the new reply to save as (key, article id, data) or None).
    The same lines asked of the same model again reuse the saved reply (`saved`), so an unchanged story costs no
    call. Any failure saves no lines."""
    try:
        shown = check_lines(copy.deepcopy(facts), arts, require_check=True, verify_rows=False)
        lines = lines_of(shown, arts, version)
        if len(lines) < 2 or _outlets(lines) < 2:
            return {"v": version, "lines": [], "error": "", "fail": "fewer than 2 lines or outlets to choose from"}, None
        msgs = [{"role": "system", "content": prompt_for(version)},
                {"role": "user", "content": prompt_text(title, lines, names, arts)}]
        candidate = version == CANDIDATE
        if candidate and embedder is None:
            return {"v": version, "lines": [], "error": "summary embedding service is required"}, None
        key = request_key(model, msgs, embedder.model if candidate else "")
        if (before := saved(key)) is not None:
            return (before["data"] if candidate else build(before["data"], lines)), None
        async with sem:
            res = await chat.chat(msgs, schema=SCHEMA, max_tokens=MAX_TOKENS, temperature=TEMPERATURE, seed=SEED,
                                  no_think=True)
        data = res.data if isinstance(res.data, dict) else {}
        result = build(data, lines, version)
        if candidate:
            result = await remove_repeated_sentences(result, embedder.embed_texts)
        return result, (key, lines[0]["a"], result if candidate else data)
    except Exception as e:  # noqa: BLE001  a failed summary must never lose the run's extraction
        return {"v": version, "lines": [], "error": f"{type(e).__name__}: {e}"[:200]}, None


def recheck(f: dict) -> None:
    """Keep the saved summary on the page only while its lines are still lines the Facts card shows (`f` has been
    through `check_lines`). A written card that lost a citation or misattributes a claim shows its source lines instead. Each line
    gets `m`, the outlets of the match it shows (itself alone for a voice or a claim). Drops what the page doesn't
    need, and the summary itself below two lines or two outlets. Mutates `f`."""
    s = f.pop("summary", None)
    if not isinstance(s, dict) or s.get("v") not in {VERSION, CANDIDATE} or not s.get("lines"):
        return
    shown: dict[tuple[str, int, str, str], tuple[dict, list[str]]] = {}

    def cite(x: dict) -> tuple[str, int, str, str]:
        return x["o"], x["a"], x["f"], x["t"]

    for row in f.get("shared", []):
        sources = list(dict.fromkeys(y["o"] for y in row["lines"]))
        for x in row.get("lines", []):
            shown.setdefault(cite(x), (x, sources))
    for key in ("unique", "claims"):
        for row in f.get(key, []):
            for x in row.get("lines", [])[:1]:
                shown.setdefault(cite(x), (x, [x["o"]]))
    lines = []
    for x in s["lines"]:
        if valid := shown.get(cite(x)):
            line, sources = valid
            lines.append({**{k: line[k] for k in ("o", "a", "f", "s", "e", "t")}, "m": sources})
    if s.get("form") == "written":
        lost_speaker = any(x.get("k") == "claim" and not _keeps_speaker(sentence["text"], x)
                           for x, sentence in zip(s["lines"], s["sentences"], strict=False))
        headline_prose = any(x.get("f") == "title" and not verbatim(sentence["text"], x["t"])
                             for x, sentence in zip(s["lines"], s["sentences"], strict=False))
        if len(lines) != len(s["lines"]) or lost_speaker or headline_prose:
            s = {**s, "form": "picked"}
    if s.get("form") == "picked":
        lines = lines[:MAX_SENTENCES]
    if len(lines) < 2 or _outlets(lines) < 2:
        return
    out = {"form": s["form"], "lines": lines}
    if s["form"] == "written":
        out["sentences"] = [{"text": x["text"], "from": x["from"]} for x in s.get("sentences", [])]
    f["summary"] = out
