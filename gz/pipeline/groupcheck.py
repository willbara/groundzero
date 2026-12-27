"""The group check: a match is shown only if the loaded chat model, reading the lines the page would show, finds
one fact they all state (rule 11: the whole group is judged).

Code proposes matches (diff.py, then the display rules in verify.check_lines). The model is then asked twice per
match, the second time with the lines in reverse order: name the specific fact the lines share, and list the lines
that report it. A line stays only if it was listed both times. A match left with one outlet is not shown and its
lines become individual voices. The fact the model names is saved, to check its work, and never shown. When the first
ask already leaves fewer than two outlets, the second is not sent, as it could not bring a line back.

"group3" (2026-12-23) reworded the question, because "group2" hid too many right matches, most of them of two outlets.
Both were asked about 276 matches from 100 stories, judged beforehand: with Qwen3.5-4B, 89% of right ones are shown
(82% before) and 3.0% of those shown are wrong (0.5% before). With Nemotron on the December 25 final set, 5.3% and
5.2% of shown matches were wrong, above the 5% limit in both runs (docs/research/GROUP_CHECK.md).
Change the prompt, schema or settings only with a new test.

It only takes lines out (rule 12), and fails closed: a match it has not approved (the call failed, or the result
was saved before the check existed) is not shown as a match.
"""
from __future__ import annotations

import asyncio
import copy
import hashlib
import json
from collections.abc import Sequence

VERSION = "group3"

PROMPT = (
    'You get numbered sentences from different news outlets covering one news story. Decide which of '
    'them report the same specific fact, action or statement.\n'
    'Two sentences report the same fact when a reader would learn that same thing from each of them. '
    'They still do when one is much shorter or longer, adds details the other lacks, puts the fact in a '
    'longer sentence, words it differently, or gives a different figure or date for the same thing.\n'
    'They do not when they only share a topic, a person or a number, and tell the reader different '
    'things.\n'
    'First write the shared fact in one short sentence, with only what the sentences have in common. '
    'Then list every sentence that reports it. Return JSON: {"fact": "...", "state_it": [1, 2]}.\n'
    '\n'
    'Examples.\n'
    '1. The council voted 5-2 to close the Elm Street pool.\n'
    "2. After Tuesday's 5-2 vote to close the Elm Street pool, swimmers say they will appeal.\n"
    '3. A petition about the Elm Street pool drew 900 names.\n'
    '{"fact": "The council voted 5-2 to close the Elm Street pool.", "state_it": [1, 2]}\n'
    '1. The bridge, built in 1931 and used by 40,000 cars a day, will shut in May for repairs, the state '
    'said.\n'
    '2. The bridge closes this spring.\n'
    '{"fact": "The bridge will close this spring.", "state_it": [1, 2]}\n'
    '1. Repairs to the pool would cost $1.2 million.\n'
    '2. The library will get $1.2 million for a new roof.\n'
    '{"fact": "Pool repairs would cost $1.2 million.", "state_it": [1]}')
SCHEMA = {"type": "object", "properties": {"fact": {"type": "string", "maxLength": 200},
                                           "state_it": {"type": "array", "items": {"type": "integer"}, "maxItems": 12}},
          "required": ["fact", "state_it"], "additionalProperties": False}
MAX_TOKENS, TEMPERATURE, SEED, CLIP = 200, 0.0, 42, 600


def seen(line: dict) -> tuple[str, str]:
    """What the reader sees as one line: an outlet and its sentence (as related.seen_as)."""
    return line["o"], line["t"]


def key(lines: Sequence[dict]) -> str:
    return hashlib.sha1(json.dumps(sorted(seen(x) for x in lines), ensure_ascii=False).encode()).hexdigest()[:16]


def _outlets(lines: Sequence[dict]) -> int:
    return len({x["o"] for x in lines})


def asked_about(f: dict, arts: Sequence) -> list[list[dict]]:
    """The matches the page would show before the check: what the check is asked about. Takes no lines out of `f`."""
    from .verify import check_lines
    unchecked = copy.deepcopy(f)
    unchecked.pop("group_check", None)
    return [r["lines"] for r in check_lines(unchecked, arts)["shared"]]


async def ask(chat, lines: Sequence[dict], order: list[int], sem: asyncio.Semaphore) -> dict:
    text = "\n".join(f"{n}. {' '.join(lines[i]['t'].split())[:CLIP]}" for n, i in enumerate(order, 1))
    async with sem:
        res = await chat.chat([{"role": "system", "content": PROMPT}, {"role": "user", "content": text}],
                              schema=SCHEMA, max_tokens=MAX_TOKENS, temperature=TEMPERATURE, seed=SEED, no_think=True)
    data = res.data if isinstance(res.data, dict) else {}
    nums = data.get("state_it")
    if (not isinstance(data.get("fact"), str) or not isinstance(nums, list)
            or any(type(n) is not int or not 1 <= n <= len(order) for n in nums)
            or (len(set(nums)) >= 2 and not data["fact"].strip())):
        raise ValueError("invalid group verdict")
    return {"fact": data["fact"], "listed": sorted({order[n - 1] for n in nums})}


def record(lines: Sequence[dict], kept: Sequence[dict], asks: list[dict] | None = None, error: str = "") -> dict:
    out = {"lines": [list(seen(x)) for x in lines], "kept": [list(seen(x)) for x in kept], "asks": asks or []}
    return {**out, "error": error} if error else out


async def check_one(chat, lines: Sequence[dict], sem: asyncio.Semaphore) -> dict:
    forward = list(range(len(lines)))
    asks = [await ask(chat, lines, forward, sem)]
    keep = set(asks[0]["listed"])
    if _outlets([lines[i] for i in keep]) >= 2:
        asks.append(await ask(chat, lines, forward[::-1], sem))
        keep &= set(asks[1]["listed"])
    kept = [x for i, x in enumerate(lines) if i in keep]
    return record(lines, kept if _outlets(kept) >= 2 else [], asks)


def needs(f: dict, groups: Sequence[Sequence[dict]]) -> bool:
    """Whether any of these matches lacks a verdict from this version of the check."""
    done = f.get("group_check") or {}
    have = done.get("groups", {}) if done.get("v") == VERSION else {}
    return any(key(g) not in have or have[key(g)].get("error") for g in groups)


async def check(chat, groups: Sequence[Sequence[dict]], sem: asyncio.Semaphore, saved: dict | None = None) -> dict:
    """{"v": VERSION, "groups": {key: verdict}} for these matches. A verdict saved for the same lines by this version
    is reused, so a page stays the same and nothing is asked twice. A failed call is a verdict that keeps nothing."""
    reuse = (saved or {}).get("groups", {}) if (saved or {}).get("v") == VERSION else {}
    out: dict[str, dict] = dict(reuse)  # an earlier approval still holds: those lines were judged together

    async def one(lines: Sequence[dict]) -> None:
        k = key(lines)
        if k in reuse and not reuse[k].get("error"):
            out[k] = reuse[k]
            return
        try:
            out[k] = await check_one(chat, lines, sem)
        except Exception as e:  # noqa: BLE001  any failure hides the match; it must never lose the run's extraction
            out[k] = record(lines, [], error=f"{type(e).__name__}: {e}"[:200])

    await asyncio.gather(*(one(g) for g in groups if _outlets(g) >= 2))
    return {"v": VERSION, "groups": out}


def approve(rows: list[dict], verdict: dict | None) -> tuple[list[dict], list[dict]]:
    """(the matched rows that may be shown, the lines taken out). A shown row holds only lines the check kept
    together in one match, from at least two outlets; with no verdict of this version nothing is shown."""
    sets = [frozenset(map(tuple, g["kept"])) for g in (verdict or {}).get("groups", {}).values() if g.get("kept")] \
        if (verdict or {}).get("v") == VERSION else []
    shown, out = [], []
    for r in rows:
        mine = frozenset(seen(x) for x in r["lines"])
        best = max((mine & s for s in sets), key=len, default=frozenset())
        keep = [x for x in r["lines"] if seen(x) in best]
        if _outlets(keep) >= 2:
            outlets = {x["o"] for x in keep}
            shown.append({**r, "o": [o for o in r["o"] if o in outlets], "lines": keep})
            out += [x for x in r["lines"] if seen(x) not in best]
        else:
            out += r["lines"]
    return shown, out


def summary(verdicts: Sequence[dict]) -> dict[str, int]:
    """Counts for the run log: matches asked about, approved, failed calls, and lines taken out."""
    gs = [g for v in verdicts for g in (v or {}).get("groups", {}).values()]
    return {"asked": len(gs), "shown": sum(bool(g["kept"]) for g in gs), "errors": sum(bool(g.get("error")) for g in gs),
            "out": sum(len(g["lines"]) - len(g["kept"]) for g in gs)}
