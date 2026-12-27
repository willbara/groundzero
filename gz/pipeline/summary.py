"""The story summary: two or three sentences at the top of a story, made by the loaded chat model from the lines the
Facts card shows. Each sentence shortens exactly one of those lines, or is an outlet's own sentence, and names it.

The model names the story's facts one by one and, for each, every line that reports it, so a line it has counted under
one fact is not told again as another. Nothing it writes is shown on its say-so (rule 11): plain code checks every
sentence against the one line it shortens (`shorten.fails`). A sentence that fails is given another line of the same
fact that does support it, or replaced by an outlet's own sentence of that fact, or left out. The first sentence must
stand by itself and name what the story is about.

Then the repeat check: the group check's question over the sentences to be shown, asked in both orders, and for a pair
it lists both times, whether a reader learns different news from the second, also asked both ways. If not, the later
one goes, and a spare fact may take its place. It only takes sentences out (rule 12). A card has sentences from two outlets or is not shown.

One call for the draft and one to six short ones for the repeat check, per extracted story (a rule 7 exception), made
in `facts_job.do_diff` after the group check. Fails closed: a failed call saves no lines and the page shows no card. The
page re-checks the saved lines against the lines it shows (`recheck`) on every build. How it was tested:
docs/research/SUMMARY.md.
"""
from __future__ import annotations

import asyncio
import copy
import hashlib
import itertools
import json
import re
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import cache

from ..llm.api import ApiChat
from ..time import DEFAULT_TZ
from . import groupcheck, related, shorten
from .shorten import JOINERS, keeps_speaker, key, norm, verbatim
from .verify import check_lines

# The dates the summary model reads. Fixed on purpose: Settings → Time zone does not change them, so the frozen summary
# design and its saved cards stay as tested.
MODEL_TZ = DEFAULT_TZ

VERSION = "sum4"
SHOWN_VERSIONS = {"sum1", VERSION}  # a card saved by the first design stays until its story is read again
MAX_LINES, PER_OUTLET, CLIP = 12, 3, 500  # lines the model reads, from one outlet, and characters of each
MAX_FACTS, SHOW = 4, 3  # facts drafted and sentences shown: the fourth is a spare
OWN_WORDS = 35  # the longest sentence of an outlet's own the card shows
SAME_ORDER = 0.8  # a sentence moves to another line only if that line has this share of its words in the same order
MAX_TOKENS, TEMPERATURE, SEED = 450, 0.0, 42

PROMPT = (
    'You write a short summary of one news story from the numbered sentences below.\n'
    'Each numbered sentence is from one outlet, with its outlet and publication time.\n'
    'Tell the story in 2 to 4 different facts, in the order a reader should read them:\n'
    '1. the newest development: what happened, who did it, where;\n'
    '2. what led to it, or what it means, only if a sentence says it;\n'
    '3. what happens next, only if a sentence says it.\n'
    'For each fact give:\n'
    '"fact": what it tells the reader, in at most ten words. If two facts would make the same headline they '
    'are one fact: give it once.\n'
    '"lines": the numbers of all the sentences that report it. Put first the one that is clearest by itself: '
    'it names who or what it is about. Outlets often report one thing in different words, or one adds '
    'details: list them all here, and do not use them for a later fact.\n'
    '"text": the first of those sentences shortened into one short, plain sentence. Keep its main fact with '
    "the same names, numbers and dates, and drop side details. Use only that sentence's own words; do not "
    'join facts from two sentences, and add nothing, not even a name the sentence leaves to "he" or "there". '
    'Keep words like "could", "may", "reportedly" and "not". When the sentence is a claim, write that the '
    'speaker said it.\n'
    'Do not write the outlet names or publication times. Leave out background and opinion. Three facts are '
    'usual. Two are enough when the rest would repeat them or are side details.\n'
    'Return JSON: {"summary": [{"fact": "...", "lines": [3, 5], "text": "..."}]}.\n'
    '\n'
    'Examples.\n'
    'Story: Council votes to close pool\n'
    '1. City Times · published Nov 3, 9:10 AM — The council voted 5-2 on Tuesday to close the Elm Street '
    'pool, which has served the east side since 1962.\n'
    '2. Metro News · published Nov 3, 10:02 AM — After the 5-2 vote, the council said the site could reopen '
    'as a park next year.\n'
    '3. Metro News · published Nov 3, 10:02 AM (claim by Ana Ruiz) — Repairs would have cost $1.2 million, '
    'Mayor Ana Ruiz said.\n'
    "4. East Side Blog · published Nov 3, 11:30 AM — Swimmers will lose the Elm Street pool after Tuesday's "
    'decision by the council.\n'
    '{"summary": [{"fact": "council votes to close the pool", "lines": [1, 4], "text": "The council voted 5-2'
    ' on Tuesday to close the Elm Street pool."}, {"fact": "what repairs would have cost", "lines": [3], '
    '"text": "Mayor Ana Ruiz said repairs would have cost $1.2 million."}, {"fact": "site could become a '
    'park", "lines": [2], "text": "The council said the site could reopen as a park next year."}]}\n'
    'Story: Storm cuts power\n'
    '1. Coast Daily · published Jan 8, 6:00 AM — About 40,000 homes lost power overnight as the storm, the '
    'third this month, hit the coast.\n'
    '2. Bay Wire · published Jan 8, 7:15 AM — The storm left about 40,000 homes without power.\n'
    '3. Bay Wire · published Jan 8, 7:15 AM — Crews expect to restore most power by Friday.\n'
    '4. Harbor Post · published Jan 8, 8:00 AM — Tens of thousands on the coast woke up in the dark on '
    'Thursday.\n'
    '{"summary": [{"fact": "storm leaves 40,000 homes without power", "lines": [1, 2, 4], "text": "About '
    '40,000 homes lost power overnight as the storm hit the coast."}, {"fact": "when power should be back", '
    '"lines": [3], "text": "Crews expect to restore most power by Friday."}]}')
SCHEMA = {"type": "object", "properties": {"summary": {
    "type": "array", "maxItems": MAX_FACTS, "items": {
        "type": "object", "properties": {
            "fact": {"type": "string", "maxLength": 90},
            "lines": {"type": "array", "minItems": 1, "maxItems": 8, "items": {"type": "integer"}},
            "text": {"type": "string"}},
        "required": ["fact", "lines", "text"], "additionalProperties": False}}},
    "required": ["summary"], "additionalProperties": False}

NEWS_PROMPT = (
    'You get two sentences from a news summary. Would a reader who has read the first learn a different piece'
    ' of news from the second? Two sentences are the same news when they report the same event, decision, '
    'plan or statement, even if one gives more names or details. They are different news when the second is '
    'about another event, another figure, a cause, a reaction, or what comes next.\n'
    'Name the news in each in at most eight words, then answer. Return JSON: {"first": "...", "second": '
    '"...", "same": true}.\n'
    '\n'
    'Examples.\n'
    '1. The council voted 5-2 to close the Elm Street pool.\n'
    '2. Swimmers will lose the Elm Street pool after a council vote.\n'
    '{"first": "council closes the pool", "second": "council closes the pool", "same": true}\n'
    '1. The council voted 5-2 to close the Elm Street pool.\n'
    '2. Repairs to the pool would have cost $1.2 million.\n'
    '{"first": "council closes the pool", "second": "what repairs would have cost", "same": false}\n'
    '1. Sales fell to their lowest since 2010.\n'
    '2. Sales dropped 14% from a year earlier.\n'
    '{"first": "sales at lowest since 2010", "second": "size of the yearly drop", "same": false}')
NEWS_SCHEMA = {"type": "object", "properties": {"first": {"type": "string", "maxLength": 90},
                                                "second": {"type": "string", "maxLength": 90}, "same": {"type": "boolean"}},
               "required": ["first", "second", "same"], "additionalProperties": False}
NEWS_TOKENS = 120


# ── an outlet's sentence that can stand by itself ───────────────────────────

_DATELINE = re.compile(r"^(?:[A-Z][A-Z .,'-]{2,40}(?:\([A-Z]+\))?\s*[—–-]+\s*|[-•·]\s+|(?:WATCH|UPDATE|BREAKING|NEW):\s*)")
# Openings that lean on the sentence before.
_OPENS = re.compile(
    r"^[\"'“‘(\s-]*(?:that|this|these|those|it|its|he|she|they|his|her|their|we|our|but|and|or|so|also|however|still|"
    r"yet|meanwhile|instead|then|though|although|moreover|furthermore|additionally|in addition|as a result|as such|"
    r"as part|for example|for instance|in fact|be warned|here|there|both|such|other|another|to be|not only|even so|"
    r"according to (?:him|her|them|it|its|his)|with (?:that|this|the arrival)|since then|after that|before that|"
    r"at the (?:same )?time|unlike|while|what|why|how|if you|you|one of|in (?:each|both|either) cases?|the (?:former|latter)|as for|"
    r"as a refresher|at the heart of)\b", re.I)
_LEANS = re.compile(r"^(?:[^,\"“]{2,60}, ){0,2}(?:it|he|she|they|we|i)(?:['’]\w+)?\b|\bhowever\b,?|"
                    r"^(?:in|on) (?:that|this|the same)\b|, too[,.]|"
                    r"^the (?:statement|letter|memo|e-?mail|message|post|report|document|article|complaint|lawsuit|filing|"
                    r"order|ruling) (?:also|continue[sd]|adds?|added|goes on|went on to)\b", re.I)
_PRONOUN = re.compile(r"^(?:he|she|they|it|his|her|their|its|this|that|these|those)\b", re.I)
_TITLES = re.compile(r"\b(?:Mr|Mrs|Ms|Dr|Sen|Rep|Gov|St|Jr|Sr|Inc|Corp|Co|Ltd|vs|No|Jan|Feb|Mar|Apr|Aug|Sept?|Oct|Nov|Dec|"
                     r"Gen|Lt|Prof)\.")
_NEXT = re.compile(r"[a-z0-9”\"')][.!?][”\"')]*\s*(?=[A-Z“\"][a-z’' ])")
_UNNAMED = re.compile(r"^(?:The|Two|Both|Three|Four|Five) "
                      r"(?!federal government|government|military|police|world|economy|country)")
_VERB = re.compile(r"^(?:is|are|was|were|has|have|had|will|would|can|could|may|went|came|took|made|got|won|lost|said|"
                   r"says|[a-z]{3,}ed)$")
_TIES = set("of for against in at by from between to on who that with behind about over".split())


def clean(t: str) -> str:
    """An outlet's sentence without its dateline or bullet."""
    return _DATELINE.sub("", " ".join(t.split()))


def alone(x: dict) -> bool:
    """Whether an outlet's sentence can be shown by itself: one whole sentence, not long, not leaning on another."""
    t = clean(x["t"])
    several = _NEXT.search(_TITLES.sub("", t).rstrip(".!?”\"' ") + " ")
    return (x["f"] != "title" and 8 <= len(t.split()) <= OWN_WORDS and not several and not shorten.broken(t)
            and t[:1] not in "“\"" and not shorten.first_person(t) and not _OPENS.match(t)
            and not _LEANS.search(t) and not re.search(r"\b(?:it|them|him|her|this|that|there)[.!?]$", t))


def _unnamed(t: str) -> bool:
    """Opens on something not named yet: "The firings were announced", "Two are expected"."""
    if not _UNNAMED.match(t):
        return False
    for w in re.findall(r"[\w'-]+", t)[1:7]:
        if w[:1].isupper() or w in _TIES:
            return False
        if _VERB.match(w):
            return True
    return False


def subject(title: str, lines: Sequence[dict]) -> set[str]:
    """The names a story is about: in its title, and written as a name inside a sentence by an outlet."""
    in_title = {key(w) for w in shorten.words(norm(title))}
    return {key(n) for x in lines if x["f"] != "title" for n in shorten.names(" x " + norm(x["t"]))
            if n.lower() not in shorten.CALENDAR and key(n) in in_title}


def leads(text: str, about: set[str]) -> bool:
    """Whether a sentence can open the card: it leans on nothing before it and names what the story is about."""
    return not (_LEANS.search(text) or _OPENS.match(text) or _unnamed(text)
                or re.search(r"[“\"][^”\"]*\b(?:I|we|our|my)\b", text)) \
        and (not about or any(key(n) in about for n in shorten.names(" x " + norm(text))))


# ── the lines the model may cite ────────────────────────────────────────────

def _line(x: dict, kind: str, who: str | None = None) -> dict:
    out = {k: x[k] for k in ("o", "a", "f", "s", "e", "t")}
    out["k"] = kind
    if who:
        out["who"] = who
    return out


def _outlets(lines: Sequence[dict]) -> int:
    return len({x["o"] for x in lines})


def lines_of(shown: dict, arts: Sequence) -> list[dict]:
    """The story's lines as its Facts card shows them (`shown` has been through `check_lines`), in article-time
    order: one line per matched group, each individual voice, and each claim whose sentence shows its speaker. A
    matched line carries the group's others (`others`): each outlet's sentence of the same fact. At most MAX_LINES, and
    PER_OUTLET from any one outlet (a 12-line list was once 7 from one outlet, and the card failed on outlets): every
    matched line first, then the voices that stand by themselves, then the rest. A line the story has moved on from
    (`shorten.overtaken`) is left out."""
    never = datetime.min.replace(tzinfo=UTC)
    at = {a.id: a.at or never for a in arts}
    told = [(at[a.id], a.title) for a in arts] + [(at.get(x["a"], never), x["t"]) for row in shown.get("shared", [])
                                                  for x in row.get("lines", [])]

    @cache
    def old(a: int, t: str) -> bool:  # the story has moved on since this line was written
        return shorten.overtaken(clean(t), [h for when, h in told if when >= at.get(a, never) and h != t])
    out: list[dict] = []
    seen: set[tuple[str, str]] = set()
    per: dict[str, int] = {}

    def add(x: dict, kind: str, who: str | None = None, others: Sequence[dict] = ()) -> None:
        if x.get("again") or related.seen_as(x) in seen:
            return
        seen.add(related.seen_as(x))
        out.append({**_line(x, kind, who), "others": [_line(y, kind) for y in others if y is not x]})

    for row in shown.get("shared", []):
        group = [x for x in row.get("lines", []) if not x.get("again")]
        fresh = [x for x in group if related.seen_as(x) not in seen and not old(x["a"], x["t"])]
        if fresh:
            x = min(fresh, key=lambda x: (x["f"] == "title", bool(_OPENS.match(clean(x["t"]))), len(x["t"].split()) > 45,
                                          per.get(x["o"], 0), at.get(x["a"], never), x["s"]))
            add(x, "matched", others=fresh)
            per[x["o"]] = per.get(x["o"], 0) + 1
    for row in shown.get("unique", []):
        if row.get("lines") and not old(row["lines"][0]["a"], row["lines"][0]["t"]):
            add(row["lines"][0], "voice")
    for row in shown.get("claims", []):
        if row.get("lines") and row.get("who") and not old(row["lines"][0]["a"], row["lines"][0]["t"]):
            add(row["lines"][0], "claim", row["who"])

    def order(x: dict) -> tuple:
        return at.get(x["a"], never), x["a"], x["f"] != "title", x["s"]

    rest = sorted((x for x in out if x["k"] != "matched"),
                  key=lambda x: (x["k"] == "voice" and bool(_OPENS.match(clean(x["t"]))), order(x)))
    kept: list[dict] = []
    per = {}
    for x in [x for x in out if x["k"] == "matched"] + rest:
        if len(kept) < MAX_LINES and per.get(x["o"], 0) < PER_OUTLET:
            kept.append(x)
            per[x["o"]] = per.get(x["o"], 0) + 1
    return sorted(kept, key=order)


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
        rows.append(f"{n}. {names.get(x['o'], x['o'])} · published {_when(at.get(x['a']))}{claim} — {clean(x['t'])[:CLIP]}")
    return "\n".join(rows)


# ── from the draft to the card ──────────────────────────────────────────────

Repeats = Callable[[list[str]], Awaitable[tuple[int, int] | None]]


class _Card:
    """The sentences so far, each with the line it is from and whether the model or the outlet wrote it."""

    def __init__(self, lines: Sequence[dict], title: str):
        self.lines, self.about = lines, subject(title, lines)
        self.near, self.nouns = shorten.full_names(lines), shorten.shared_nouns(lines)
        self.kept: list[tuple[str, dict, str]] = []
        self.dropped: list[dict] = []
        self.used: set[int] = set()  # id() of each line whose fact is told
        self.cut_lines: set[tuple[str, str]] = set()

    def free(self, x: dict) -> bool:
        return id(x) not in self.used

    def fails(self, text: str, x: dict) -> str:
        if x["f"] == "title":  # a headline is shown whole or not at all: shortened, it was misread
            return "" if verbatim(text, x["t"]) else "headline used as prose"
        return shorten.fails(text, x, self.near, self.nouns)

    def _adds_enough(self, text: str, x: dict) -> bool:
        """A line may tell a second fact when at least half the sentence's words, and three, are new to the card."""
        content = lambda t: {key(w) for w in shorten.words(norm(t)) if w.lower() not in JOINERS}  # noqa: E731
        mine, told = content(text), set().union(*(content(t) for t, _, _ in self.kept)) if self.kept else set()
        return len(mine - told) >= max(3, len(mine) / 2) and sum(y is x for _, y, _ in self.kept) < 2

    def add(self, item: dict) -> None:
        """One drafted fact: the model's sentence if a line supports it, or an outlet's own sentence of that fact."""
        text = " ".join(item["text"].split())
        cited = [self.lines[n - 1] for n in item["lines"]]
        x, again = cited[0], not self.free(cited[0])
        if again and not self._adds_enough(text, x):
            self.dropped.append({"text": text, "line": x["t"], "fail": "line used twice"})
            return
        if x["f"] != "title":
            text = shorten.with_limits(text, x)
        why = "opens on a pronoun" if _PRONOUN.match(text) and not self.kept else self.fails(text, x)
        if why in ("attribution dropped", "claim written as fact"):
            if (whole := shorten.credited(text, x)) and not shorten.fails(whole, x, self.near, self.nouns):
                text, why = whole, ""
        if why:
            self.dropped.append({"text": text, "line": x["t"], "fail": why})
        line = x if not why else None
        if why and why != "opens on a pronoun":  # another line may say just this: one of the same fact first
            line = next((y for y in [*cited[1:], *x["others"], *self.lines] if y is not x and self.free(y)
                         and not self.fails(text, y) and shorten.in_order(text, y["t"]) >= SAME_ORDER), None)
        self.used.update(id(y) for y in cited)
        own = [y for z in cited for y in [z, *z["others"]] if alone(y) and not (y is x and why == shorten.OPEN)]
        if line and not self.kept and not leads(text, self.about):
            if best := next((y for y in own if leads(clean(y["t"]), self.about)), None):
                self.kept.append((clean(best["t"]), best, "outlet"))
                return
        if line:
            self.used.add(id(line))
            self.kept.append((shorten.with_commas(text, line), line, "model"))
        elif own and not again:
            self.kept.append((clean(own[0]["t"]), own[0], "outlet"))

    def order(self) -> None:
        """A sentence that can open the card comes first, if there is one."""
        if self.kept and not leads(self.kept[0][0], self.about):
            if n := next((n for n, (t, _, _) in enumerate(self.kept) if leads(t, self.about)), None):
                self.kept.insert(0, self.kept.pop(n))

    def shown(self) -> list[str]:
        return [t for t, _, _ in self.kept[:SHOW]]

    def one_outlet(self) -> bool:
        return _outlets([x for _, x, _ in self.kept[:SHOW]]) < 2

    def cut(self, pair: tuple[int, int]) -> None:
        text, line, _ = self.kept.pop(pair[1])
        self.cut_lines.add(related.seen_as(line))
        self.dropped.append({"text": text, "line": line["t"], "fail": f"repeats: {self.kept[pair[0]][0]}"})


def _valid_draft(data, count: int) -> bool:
    items = data.get("summary") if isinstance(data, dict) else None
    if not isinstance(items, list) or not 1 <= len(items) <= MAX_FACTS:
        return False
    for item in items:
        if not isinstance(item, dict) or not all(isinstance(item.get(k), str) and item[k].strip() for k in ("fact", "text")):
            return False
        refs = item.get("lines")
        if not isinstance(refs, list) or not 1 <= len(refs) <= 8 or any(type(n) is not int or not 1 <= n <= count for n in refs):
            return False
    return True


async def build(data, lines: Sequence[dict], title: str, repeats: Repeats) -> dict:
    """The saved summary from the model's reply: {v, form, sentences: [{text, from, by}], lines, dropped, fail}. `from` is
    an index into `lines`, `by` is "model" for a shortened line and "outlet" for the outlet's own sentence. `repeats`
    is given the sentences to be shown and names a pair that tells one piece of news twice, or None. No card: `lines`
    is empty."""
    if not _valid_draft(data, len(lines)):
        return _failed(ValueError("invalid summary draft"))
    card = _Card(lines, title)
    for item in data["summary"]:
        card.add(item)
    card.order()
    while pair := await repeats(card.shown()):
        card.cut(pair)
    if len(card.kept) > SHOW and card.one_outlet():  # a spare from another outlet, before a line is added
        n = next((n for n in range(SHOW, len(card.kept)) if card.kept[n][1]["o"] != card.kept[0][1]["o"]), None)
        if n is not None:
            card.kept.insert(SHOW - 1, card.kept.pop(n))
            if pair := await repeats(card.shown()):
                card.cut(pair)
    kept = card.kept[:SHOW]
    told = {related.seen_as(x) for _, x, _ in kept} | card.cut_lines  # a sentence cut as a repeat does not come back
    pool = [y for x in lines if card.free(x) for y in [x, *x["others"]] if alone(y) and related.seen_as(y) not in told]
    pool.sort(key=lambda y: y["k"] != "matched")
    for _ in range(MAX_FACTS):  # too short, or from one outlet: an outlet's own sentence of a fact not told yet
        only = {x["o"] for _, x, _ in kept}
        if len(kept) >= 2 and len(only) >= 2:
            break
        y = next((y for y in pool if len(only) != 1 or y["o"] not in only), None)
        if y is None:
            break
        pool.remove(y)
        base = kept[:SHOW - 1]
        pair = await repeats([*(t for t, _, _ in base), clean(y["t"])]) if base else None
        if not pair or pair[1] != len(base):
            kept = [*base, (clean(y["t"]), y, "outlet")]
    if len(kept) < 2 or _outlets([x for _, x, _ in kept]) < 2:
        return {"v": VERSION, "form": "written", "sentences": [], "lines": [], "dropped": card.dropped,
                "fail": "fewer than 2 sentences or outlets"}
    written = any(by == "model" for _, _, by in kept)
    return {"v": VERSION, "form": "written" if written else "picked", "dropped": card.dropped, "fail": "",
            "lines": [{k: v for k, v in x.items() if k != "others"} for _, x, _ in kept],
            "sentences": [{"text": t, "from": n, "by": by} for n, (t, _, by) in enumerate(kept)] if written else []}


# ── the calls ───────────────────────────────────────────────────────────────

def repeat_check(chat, sem: asyncio.Semaphore, asked: dict[str, dict]) -> Repeats:
    """Asks the model which of the sentences tell one piece of news twice. `asked` holds the answers already given, by
    question, and gets the new ones."""
    async def listed(texts: list[str], order: list[int]) -> set[int]:
        q = json.dumps([groupcheck.VERSION, [texts[i] for i in order]], ensure_ascii=False)
        if q not in asked:
            got = await groupcheck.ask(chat, [{"t": t} for t in texts], order, sem)
            asked[q] = {"listed": [order.index(i) for i in got["listed"]]}
        return {order[n] for n in asked[q]["listed"]}

    async def same_news(first: str, second: str) -> bool:
        q = json.dumps(["news", first, second], ensure_ascii=False)
        if q not in asked:
            async with sem:
                res = await chat.chat([{"role": "system", "content": NEWS_PROMPT},
                                       {"role": "user", "content": f"1. {first}\n2. {second}"}],
                                      schema=NEWS_SCHEMA, max_tokens=NEWS_TOKENS, temperature=TEMPERATURE, seed=SEED,
                                      no_think=True)
            data = res.data if isinstance(res.data, dict) else {}
            if (not isinstance(data.get("same"), bool)
                    or not all(isinstance(data.get(k), str) for k in ("first", "second"))
                    or (data["same"] and not (data["first"].strip() and data["second"].strip()))):
                raise ValueError("invalid repeat verdict")
            asked[q] = {"same": data["same"]}
        return asked[q]["same"]

    async def repeats(texts: list[str]) -> tuple[int, int] | None:
        if len(texts) < 2:
            return None
        order = list(range(len(texts)))
        both = await listed(texts, order)
        if len(both) >= 2:  # the second ask can only take sentences out
            both &= await listed(texts, order[::-1])
        for i, j in itertools.combinations(sorted(both), 2):
            if await same_news(texts[i], texts[j]) and await same_news(texts[j], texts[i]):
                return i, j
        return None

    return repeats


def request_key(model: str, messages: list[dict]) -> str:
    sent = [model, messages, SCHEMA, MAX_TOKENS, TEMPERATURE, SEED, True]
    return hashlib.sha256(json.dumps(sent, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


@dataclass
class Draft:
    """One story's summary after the model's draft, before the repeat check. `result`: it already ended here."""
    title: str = ""
    lines: list[dict] = field(default_factory=list)
    key: str = ""
    data: dict = field(default_factory=dict)
    before: dict = field(default_factory=dict)  # the replies saved earlier for the same lines
    result: dict | None = None


def _failed(e: Exception) -> dict:
    return {"v": VERSION, "lines": [], "error": f"{type(e).__name__}: {e}"[:200]}


async def draft(chat, facts: dict, arts: Sequence, title: str, names: dict[str, str], sem: asyncio.Semaphore,
                model: str = "", saved: Callable[[str], dict | None] = lambda key: None) -> Draft:
    """The first half of `make`. A run drafts several stories in a row, so the server keeps the instructions loaded."""
    try:
        shown = check_lines(copy.deepcopy(facts), arts, require_check=True, verify_rows=False)
        lines = lines_of(shown, arts)
        if len(lines) < 2 or _outlets(lines) < 2:
            return Draft(result={"v": VERSION, "lines": [], "error": "",
                                 "fail": "fewer than 2 lines or outlets to choose from"})
        msgs = [{"role": "system", "content": PROMPT},
                {"role": "user", "content": prompt_text(title, lines, names, arts)}]
        k = request_key(model, msgs)
        before = (saved(k) or {}).get("data") or {}
        data = before.get("draft")
        if not _valid_draft(data, len(lines)):
            async with sem:
                res = await chat.chat(msgs, schema=SCHEMA, max_tokens=MAX_TOKENS, temperature=TEMPERATURE, seed=SEED,
                                      no_think=True)
            data = res.data if isinstance(res.data, dict) else {}
        return Draft(title, lines, k, data, before)
    except Exception as e:  # noqa: BLE001  a failed summary must never lose the run's extraction
        return Draft(result=_failed(e))


async def finish(chat, d: Draft, sem: asyncio.Semaphore) -> tuple[dict, tuple[str, int, dict] | None]:
    """The second half: check the draft's sentences, ask about repeats and build the card. Returns what `make` does."""
    if d.result is not None:
        return d.result, None
    try:
        # Earlier caches coerced malformed verdicts to True. Reuse the draft but ask again in that case.
        asked = dict(d.before.get("checked") or {})
        result = await build(d.data, d.lines, d.title, repeat_check(chat, sem, asked))
        if result.get("error"):
            return result, None
        if isinstance(chat, ApiChat):  # saved with the card: the setting may change after it is written
            result["api"] = True
        now = {"draft": d.data, "checked": asked}
        return result, (d.key, d.lines[0]["a"], now) if now != d.before else None
    except Exception as e:  # noqa: BLE001  as above
        return _failed(e), None


async def make(chat, facts: dict, arts: Sequence, title: str, names: dict[str, str], sem: asyncio.Semaphore,
               model: str = "", saved: Callable[[str], dict | None] = lambda key: None
               ) -> tuple[dict, tuple[str, int, dict] | None]:
    """(the summary for one checked pipeline result, the new replies to save as (key, article id, data) or None).
    The same lines asked of the same model again reuse the saved replies (`saved`), the repeat check's too, so an
    unchanged story costs no call. Any failure saves no lines."""
    return await finish(chat, await draft(chat, facts, arts, title, names, sem, model, saved), sem)


def recheck(f: dict) -> None:
    """Keep the saved summary on the page only while its lines are still lines the Facts card shows (`f` has been
    through `check_lines`). A written card that lost a citation or misattributes a claim shows its source lines instead. Each line
    gets `m`, the outlets of the match it shows (itself alone for a voice or a claim). Drops what the page doesn't
    need, and the summary itself below two lines or two outlets. Mutates `f`."""
    s = f.pop("summary", None)
    if not isinstance(s, dict) or s.get("v") not in SHOWN_VERSIONS or not s.get("lines"):
        return
    shown: dict[tuple[str, int, str, str], tuple[dict, list[str]]] = {}

    def cite(x: dict) -> tuple[str, int, str, str]:
        return x["o"], x["a"], x["f"], x["t"]

    for row in f.get("shared", []):
        sources = list(dict.fromkeys(y["o"] for y in row["lines"]))
        for x in row.get("lines", []):
            shown.setdefault(cite(x), (x, sources))
    for kind in ("unique", "claims"):
        for row in f.get(kind, []):
            for x in row.get("lines", [])[:1]:
                shown.setdefault(cite(x), (x, [x["o"]]))
    lines = []
    for x in s["lines"]:
        if valid := shown.get(cite(x)):
            line, sources = valid
            lines.append({**{k: line[k] for k in ("o", "a", "f", "s", "e", "t")}, "m": sources})
    if s.get("form") == "written":
        pairs = list(zip(s["lines"], s["sentences"], strict=False))
        lost_speaker = any(x.get("k") == "claim" and y.get("by") != "outlet" and not keeps_speaker(y["text"], x)
                           for x, y in pairs)
        headline_prose = any(x.get("f") == "title" and not verbatim(y["text"], x["t"]) for x, y in pairs)
        changed_bound = any(shorten.changed_time_bound(y["text"], x["t"]) for x, y in pairs)
        if len(lines) != len(s["lines"]) or lost_speaker or headline_prose or changed_bound:
            s = {**s, "form": "picked"}
    if len(lines) < 2 or _outlets(lines) < 2:
        return
    out = {"form": s["form"], "lines": lines}
    if s["form"] == "written":
        out["sentences"] = [{"text": y["text"], "from": y["from"]} for y in s.get("sentences", [])]
        if s.get("api"):
            out["api"] = True
    f["summary"] = out
