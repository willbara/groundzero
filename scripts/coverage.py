"""Score extraction runs against docs/EXTRACTION.md: coverage of hand-labelled must-haves, plus shape checks.

The bench (scripts/bench.py) says whether a quote is real. This says whether the facts that survived are the
right ones. It reads the fact dumps the bench writes (data/bench/facts-<model>[-<prompt>].json), so any past
run can be re-scored with no model and no server.

    uv run python scripts/coverage.py                       # every dump
    uv run python scripts/coverage.py qwen3.5-4b-q4_k_m-v2  # named dumps
    uv run python scripts/coverage.py --misses qwen3.5-4b-q4_k_m   # also list what each run missed

Coverage: a must-have in tests/golden/coverage/gold.json is covered if some kept (verified or moved) fact
has every one of its `needs` in its text + quote (lowercased, curly quotes folded; "a|b" means either).
This is deliberately crude: it shows the key elements are present, not that the fact is right (the gate does
that). Shape checks run over every fact of the run, not only the labelled articles.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GOLD = ROOT / "tests" / "golden" / "coverage" / "gold.json"
REVIEWS = ROOT / "tests" / "golden" / "reviews"
DUMPS = ROOT / "data" / "bench"
KEPT = ("verified", "moved")

_FOLD = str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"', "–": "-", "—": "-", " ": " "})
_PRONOUN = re.compile(r"^(he|she|they|it|his|her|their|its|this|these|those|that)\b|"
                      r"^the (company|firm|incident|report|article|study|agency|group|man|woman|president|"
                      r"revelation|attack|decision|move|measure)\b", re.I)
# Starts the pronoun check matches that still name their subject: a time ("This year's El Nino ...") or a noun
# the same phrase pins down ("The attack on Iran by the U.S. and Israel ..."). The rule counts only bare ones.
_NAMED = re.compile(r"^(this|that|these|those) (year|week|month|season|weekend|morning|afternoon|evening|night|"
                    r"spring|summer|fall|autumn|winter)\b|^the \w+ (of|on|by|against|at|from|between|into|in)\b", re.I)
_MONTH = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
_DATEISH = re.compile(rf"^\W*((early|mid|late)[- ])?({_MONTH}\s*)?(\d{{1,2}}(st|nd|rd|th)?)?,?\s*(\d{{4}})?"
                      rf"(\s*(to|-|and)\s*({_MONTH}\s*)?(\d{{1,2}})?,?\s*(\d{{4}})?)?\W*$", re.I)


def fold(s: str) -> str:
    return " ".join((s or "").translate(_FOLD).lower().split())


def covered(must: dict, facts: list[dict]) -> bool:
    """True if one kept fact carries every need of the must-have."""
    for f in facts:
        blob = fold(f"{f['text']} {f['quote']}")
        if all(any(alt in blob for alt in need.split("|")) for need in must["needs"]):
            return True
    return False


def is_date_only(text: str) -> bool:
    t = (text or "").strip()
    if re.search(r"[%$£€]|percent|million|billion|thousand", t, re.I):
        return False
    return bool(_DATEISH.match(t)) and bool(re.search(_MONTH + r"|\b(19|20)\d\d\b", t, re.I))


def pronoun_led(text: str) -> bool:
    t = text.strip()
    return bool(_PRONOUN.match(t)) and not _NAMED.match(t)


def shape(facts: list[dict]) -> dict:
    kept = [f for f in facts if f["status"] in KEPT]
    return {
        "kept": len(kept),
        "pronoun_led": sum(1 for f in kept if pronoun_led(f["text"])),
        "date_as_figure": sum(1 for f in kept if f["kind"] == "figure" and is_date_only(f["text"])),
        "claim_no_who": sum(1 for f in kept if f["kind"] == "claim" and (f.get("who") or "") in ("", "Unnamed source")),
    }


def score(gold: dict, facts: list[dict]) -> dict:
    by_art: dict[int, list[dict]] = {}
    for f in facts:
        if f["status"] in KEPT:
            by_art.setdefault(f["article_id"], []).append(f)
    seen = {f["article_id"] for f in facts}
    core = [0, 0]
    allm = [0, 0]
    zero = []
    misses = []
    for a in gold["articles"]:
        if a["id"] not in seen:
            continue  # this run did not extract the article (e.g. a different sample)
        got = by_art.get(a["id"], [])
        if not got:
            zero.append(a["id"])
        for m in a["must"]:
            ok = covered(m, got)
            allm[0] += ok
            allm[1] += 1
            if m["core"]:
                core[0] += ok
                core[1] += 1
            if not ok:
                misses.append((a["id"], a["feed"], m["kind"], m["says"]))
    return {"core": core, "all": allm, "no_facts": zero, "misses": misses}


def pct(x: list[int]) -> str:
    return f"{100 * x[0] / x[1]:5.1f}%" if x[1] else "   n/a"


def summarize(results: dict[str, tuple[dict, dict]]) -> None:
    """Runs that differ only by seed (`-s<seed>`; the unsuffixed dump is seed 42) are one prompt measured
    several times. One run cannot separate a real difference from luck, so show the mean and the range."""
    groups: dict[str, list[str]] = {}
    for name in results:
        groups.setdefault(re.sub(r"-s\d+$", "", name), []).append(name)
    if not any(len(v) > 1 for v in groups.values()):
        return
    print(f"\n{'prompt (over seeds)':28} {'runs':>4} {'core mean [min-max]':>22} {'all mean [min-max]':>22}")
    for base, names in groups.items():
        if len(names) < 2:
            continue
        core = [100 * results[n][0]["core"][0] / results[n][0]["core"][1] for n in names]
        allm = [100 * results[n][0]["all"][0] / results[n][0]["all"][1] for n in names]
        f = lambda v: f"{sum(v) / len(v):5.1f}% [{min(v):4.1f}-{max(v):4.1f}]"  # noqa: E731
        print(f"{base:28} {len(names):>4} {f(core):>22} {f(allm):>22}")


def regate(facts: list[dict]) -> list[dict]:
    """Re-run today's support check (gz/pipeline/verify.py) over a run's saved facts. A run's recorded verdicts
    come from the gate as it was that day; scoring old and new runs on one gate keeps them comparable."""
    import sqlite3
    from types import SimpleNamespace

    sys.path.insert(0, str(ROOT))
    from gz.pipeline.verify import check_row

    db = sqlite3.connect(ROOT / "data" / "corpus.db")
    arts = {r[0]: SimpleNamespace(id=r[0], feed=r[1], title=r[2] or "", text=r[3] or "", at=0)
            for r in db.execute("select id,feed_id,title,text from articles")}
    kind = {"unique": "unique", "claim": "claim", "figure": "fig"}
    out = []
    for f in facts:
        row = {"t": f["text"], "q": {"o": f["feed_id"], "t": f["quote"]}, "o": [f["feed_id"]]}
        verdict, _ = check_row(row, kind[f["kind"]], [arts[f["article_id"]]])
        out.append({**f, "status": {"ok": "verified", "moved": "moved", "dropped": "dropped"}[verdict], "quote": row["q"]["t"]})
    return out


def write_review(gold: dict) -> None:
    """The labelled set as a sheet to read and mark up, with each item's coverage across every saved GPU run
    (an item no run covers may be mislabelled or too strict; one every run covers tells us little)."""
    import sqlite3

    runs = {p.stem.removeprefix("facts-"): regate(json.loads(p.read_text())) for p in sorted(DUMPS.glob("facts-qwen3.5-4b-q4_k_m*gpu*.json"))}
    kept = {n: {} for n in runs}
    for n, facts in runs.items():
        for f in facts:
            if f["status"] in KEPT:
                kept[n].setdefault(f["article_id"], []).append(f)
    v4_runs = [n for n in runs if "-v4-gpu" in n]
    db = sqlite3.connect(ROOT / "data" / "corpus.db")
    meta = {r[0]: r[1:] for r in db.execute("select id,url,published_at,text,title from articles")}
    out = ["# Labelled set review", "",
           f"{len(gold['articles'])} articles, {sum(len(a['must']) for a in gold['articles'])} must-haves. "
           "Generated by `uv run python scripts/coverage.py --review` from `gold.json`; edit `gold.json` (or mark this "
           "sheet up and tell me) and regenerate.", "",
           "**What to check, per item:** is it really something a good extraction of this article must contain "
           "(the *core* item is the event; the others are supporting)? Is it stated in the article? Is it worded so a "
           "correct fact would be matched, and a wrong one would not? Then add anything important that's missing.", "",
           f"`covered` = in how many of the {len(runs)} saved GPU runs (all prompts) a kept fact matched the item; "
           f"`v4` = the same for the {len(v4_runs)} runs of the default prompt. 0 may mean a wrong or too-strict label; "
           "all may mean the item is too easy to tell prompts apart.", "",
           f"Not labelled (no article body stored): {', '.join(str(e['id']) + ' ' + e['feed'] for e in gold['excluded'])}.", ""]
    for a in gold["articles"]:
        url, pub, body, title = meta.get(a["id"], ("", "", "", ""))  # the headline is not in gold.json: only its fingerprint
        out += [f"## [{a['id']}] {title}", f"*{a['feed']} · {a['type']}* · {url}", "",
                "> " + " ".join((body or "").split())[:420] + ("…" if len(body or "") > 420 else ""), ""]
        for m in a["must"]:
            c_all = sum(covered(m, kept[n].get(a["id"], [])) for n in runs)
            c_v4 = sum(covered(m, kept[n].get(a["id"], [])) for n in v4_runs)
            tag = "**CORE**" if m["core"] else m["kind"]
            out.append(f"- [ ] {tag}: {m['says']}  \n  `covered {c_all}/{len(runs)} · v4 {c_v4}/{len(v4_runs)}` · needs: "
                       + " + ".join(f"`{n}`" for n in m["needs"]))
        out += ["", "Missing from this article? ", ""]
    path = REVIEWS / "coverage-REVIEW.md"
    path.write_text("\n".join(out) + "\n")
    print(f"wrote {path.relative_to(ROOT)} ({len(out)} lines)")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="*", help="dump names (facts-<name>.json); default: all")
    ap.add_argument("--misses", action="store_true", help="list the must-haves each run did not cover")
    ap.add_argument("--recorded", action="store_true",
                    help="use the verdicts recorded when the run was made (default: re-run today's gate on the saved facts)")
    ap.add_argument("--review", action="store_true",
                    help="write tests/golden/reviews/coverage-REVIEW.md: the labelled set as a readable sheet, with how often runs covered each item")
    ap.add_argument("--no-groups", action="store_true", help="skip the per-prompt summary over seeds")
    args = ap.parse_args()
    gold = json.loads(GOLD.read_text())
    if args.review:
        write_review(gold)
        return
    names = args.runs or sorted(p.stem.removeprefix("facts-") for p in DUMPS.glob("facts-*.json") if "cand" not in p.stem)
    missing = [n for n in names if not (DUMPS / f"facts-{n}.json").exists()]
    if missing:
        sys.exit(f"no dump for: {', '.join(missing)}")
    results: dict[str, tuple[dict, dict]] = {}
    n_must = sum(len(a["must"]) for a in gold["articles"])
    print(f"gold: {len(gold['articles'])} articles, {n_must} must-haves ({gold['status'].split(':')[0]})\n")
    print(f"{'run':28} {'core':>7} {'all':>7} {'no-fact arts':>12} | {'kept':>4} {'pronoun':>7} {'date-fig':>8} {'claim-no-who':>12}")
    for n in names:
        facts = json.loads((DUMPS / f"facts-{n}.json").read_text())
        if not args.recorded:
            facts = regate(facts)
        s, sh = score(gold, facts), shape(facts)
        print(f"{n:28} {pct(s['core']):>7} {pct(s['all']):>7} {len(s['no_facts']):>12} | {sh['kept']:>4} "
              f"{sh['pronoun_led']:>7} {sh['date_as_figure']:>8} {sh['claim_no_who']:>12}")
        if args.misses:
            for aid, feed, kind, says in s["misses"]:
                print(f"      miss [{aid} {feed}] {kind}: {says}")
        results[n] = (s, sh)
    if not args.no_groups:
        summarize(results)


if __name__ == "__main__":
    main()
