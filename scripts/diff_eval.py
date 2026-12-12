"""Score the cross-outlet diff on the probe stories against hand labels (tests/golden/diff/gold.json).

Like scripts/coverage.py, matching is by rule, not by a model: an extracted sentence states a labelled fact
when every regex in the fact's `needs` matches it and none in `not` does. It is only as good as those
patterns, so audit them whenever the sentences change (a new prompt writes new ones).

It replays saved model rows through today's support check and diff (embed server only, no chat model):

    uv run python scripts/diff_eval.py                      # every tests/golden/diff/rows-*.json
    uv run python scripts/diff_eval.py PATH...              # named rows files
    uv run python scripts/diff_eval.py --detail PATH        # list the wrong rows, hidden facts and missed facts
    uv run python scripts/diff_eval.py --audit              # every distinct sentence and the facts it matched
    uv run python scripts/diff_eval.py --review             # writes tests/golden/reviews/diff-REVIEW.md

What is counted, per run (one run = one rows file = all 10 stories):
  rows true      "shared" rows where every outlet credited really states what the sentence says (by the labels)
  false credits  outlets credited with something their article does not say: what a reader would be misled by
  unearned       credits that happen to be true of the article, but no sentence of that outlet in the row says it:
                 it was merged in for saying something else
  hidden         facts merged into a row whose sentence doesn't say what they say: the reader never sees them
  found          labelled shared facts that appear in a row crediting 2+ outlets that really state them
  core, all      core events whose row credits every outlet that states them
  cards          "figures differ" cards that match a labelled difference, and those that don't
"""
from __future__ import annotations

import argparse
import asyncio
import json
import re
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import diff_probe  # noqa: E402
from coverage import fold  # noqa: E402
from golden_text import span_text  # noqa: E402

from gz.config import get_config  # noqa: E402
from gz.llm import services  # noqa: E402
from gz.pipeline import figures  # noqa: E402

DIFF = ROOT / "tests" / "golden" / "diff"
REVIEWS = ROOT / "tests" / "golden" / "reviews"


def states(fact: dict, text: str) -> bool:
    t = fold(text)
    return all(re.search(rx, t) for rx in fact["needs"]) and not any(re.search(rx, t) for rx in fact.get("not", []))


def matches(story: dict, text: str) -> set[str]:
    return {f["key"] for f in story["facts"] if states(f, text)}


def extracted(story: dict, rows: list[dict]) -> dict[str, dict[str, set[str]]]:
    """{fact key: {outlet: {"fact", "claim", "figure"}}} from the rows that passed the check."""
    out: dict = defaultdict(lambda: defaultdict(set))
    for r in rows:
        if r.get("status") not in ("verified", "moved"):
            continue
        kind = "claim" if r["kind"] == "claim" or r["status"] == "moved" else {"unique": "fact"}.get(r["kind"], r["kind"])
        texts = [r["t"]] if r["kind"] != "figure" else [f"{r['label']}: {r['t']}", r.get("text", "")]
        for key in set().union(*(matches(story, t) for t in texts)):
            out[key][r["q"]["o"]].add(kind)
    return out


def score_story(story: dict, shaped: dict, rows: list[dict]) -> dict:
    facts = {f["key"]: f for f in story["facts"]}
    allowed = {k: set(f["in"]) | set(f.get("also", [])) for k, f in facts.items()}
    res = {"rows": 0, "rows_true": 0, "credits": 0, "false_credits": 0, "unearned": 0, "merged_in": 0, "hidden": 0,
           "found": set(), "core_all": set(), "cards_true": 0, "cards_false": 0, "diffs_found": set(),
           "false_rows": [], "unearned_rows": [], "hidden_facts": [], "false_cards": []}

    for row in shaped["shared"]:
        # a row made from agreeing figures has no members: the figure rules matched the value for each outlet
        members = row.get("members") or [{"o": o, "t": row["t"]} for o in row["o"]]
        rep = matches(story, row["t"])
        # (false, unearned) per labelled fact the shown sentence states; the reading kindest to the row counts.
        # A sentence that states no label is one no second outlet reports: every other credit is false.
        readings = [(set(row["o"]) - {row["q"]["o"]}, set())]
        for key in rep:
            earned = {m["o"] for m in members if key in matches(story, m["t"]) and m["o"] in allowed[key]}
            false = set(row["o"]) - allowed[key]
            readings.append((false, set(row["o"]) - false - earned))
            if len(earned) >= 2:
                res["found"].add(key)
                if facts[key].get("core") and set(facts[key]["in"]) <= earned:
                    res["core_all"].add(key)
        false, unearned = min(readings[1:] or readings, key=lambda r: (len(r[0]), len(r[1])))
        res["rows"] += 1
        res["credits"] += len(row["o"])
        res["false_credits"] += len(false)
        res["unearned"] += len(unearned)
        res["rows_true"] += not false
        if false:
            res["false_rows"].append((row["t"], sorted(false)))
        if unearned:
            res["unearned_rows"].append((row["t"], sorted(unearned)))
        if row.get("members"):
            shown = next(i for i, m in enumerate(members) if m["t"] == row["t"])
            for i, m in enumerate(members):
                if i == shown:
                    continue
                res["merged_in"] += 1
                if not (matches(story, m["t"]) & rep):
                    res["hidden"] += 1
                    res["hidden_facts"].append((row["t"], m["o"], m["t"]))

    for card in shaped.get("numbers", []):  # only results from before cards were removed have them
        got = [(o, figures.parse(card["label"], v["v"], v["q"]["t"])) for v in card["vals"] for o in v["o"]]
        hit = next((n for n, d in enumerate(story["differences"])
                    if all(q is not None and d["values"].get(o) == q.number for o, q in got)
                    and len({q.number for _, q in got}) >= 2), None)
        if hit is None:
            res["cards_false"] += 1
            res["false_cards"].append((card["label"], [(v["v"], v["o"]) for v in card["vals"]]))
        else:
            res["cards_true"] += 1
            res["diffs_found"].add(hit)

    seen = extracted(story, rows)
    res["in_2_any"] = {k for k, by in seen.items() if len(set(by) & allowed[k]) >= 2}
    res["in_2_fact"] = {k for k, by in seen.items()
                        if sum(1 for o, kinds in by.items() if o in allowed[k] and kinds & {"fact", "figure"}) >= 2}
    res["seen"] = seen
    numbers = defaultdict(set)  # outlet -> numbers it extracted as figures
    for r in rows:
        if r["kind"] == "figure" and r.get("status") == "verified":
            q = figures.parse(r["label"], r["t"], r["q"]["t"], r.get("text", ""))
            if q is not None and q.number is not None:
                numbers[r["q"]["o"]].add(q.number)
    res["diffs_extracted"] = {n for n, d in enumerate(story["differences"])
                              if len({v for o, v in d["values"].items() if v in numbers[o]}) >= 2}
    return res


def totals(gold: dict, per_story: dict[str, dict]) -> dict:
    t = {k: sum(r[k] for r in per_story.values()) for k in
         ("rows", "rows_true", "credits", "false_credits", "unearned", "merged_in", "hidden", "cards_true", "cards_false")}
    keys = {(s["id"], f["key"]): f for s in gold["stories"] for f in s["facts"] if s["id"] in per_story}
    got = lambda name: {(sid, k) for sid, r in per_story.items() for k in r[name]}  # noqa: E731
    core = {k for k, f in keys.items() if f.get("core")}
    t.update(gold=len(keys), found=len(got("found")), in_2_any=len(got("in_2_any")), in_2_fact=len(got("in_2_fact")),
             core=len(core), core_found=len(got("found") & core), core_all=len(got("core_all")),
             diffs=sum(len(s["differences"]) for s in gold["stories"] if s["id"] in per_story),
             diffs_found=sum(len(r["diffs_found"]) for r in per_story.values()),
             diffs_extracted=sum(len(r["diffs_extracted"]) for r in per_story.values()))
    return t


COLUMNS = [("rows true", lambda t: f"{t['rows_true']}/{t['rows']}"),
           ("false credits", lambda t: f"{t['false_credits']}/{t['credits']}"),
           ("unearned", lambda t: f"{t['unearned']}/{t['credits']}"),
           ("hidden", lambda t: f"{t['hidden']}/{t['merged_in']}"),
           ("found", lambda t: f"{t['found']}/{t['gold']}"),
           ("extracted 2+", lambda t: f"{t['in_2_any']}"),
           ("as facts 2+", lambda t: f"{t['in_2_fact']}"),
           ("core found", lambda t: f"{t['core_found']}/{t['core']}"),
           ("core, all", lambda t: f"{t['core_all']}/{t['core']}"),
           ("cards ok/false", lambda t: f"{t['cards_true']}/{t['cards_false']}"),
           ("diffs found/extr/all", lambda t: f"{t['diffs_found']}/{t['diffs_extracted']}/{t['diffs']}")]


def print_table(runs: dict[str, dict]) -> None:
    width = max(len(n) for n in runs)
    heads = [h for h, _ in COLUMNS]
    print(f"{'run':{width}}  " + "  ".join(f"{h:>{max(len(h), 7)}}" for h in heads))
    for name, t in runs.items():
        print(f"{name:{width}}  " + "  ".join(f"{fn(t):>{max(len(h), 7)}}" for h, fn in COLUMNS))
    groups: dict[str, list[dict]] = defaultdict(list)
    for name, t in runs.items():
        groups[re.sub(r"-s\d+$", "", name)].append(t)
    for prompt, ts in groups.items():
        if len(ts) < 2:
            continue
        print(f"\n{prompt}, over {len(ts)} runs: mean [min-max]. Overlapping ranges are a tie.")
        share = lambda a, b, ts=ts: [100 * t[a] / t[b] if t[b] else 0.0 for t in ts]  # noqa: E731
        for label, vals in [("rows true %", share("rows_true", "rows")), ("false credits %", share("false_credits", "credits")),
                            ("unearned %", share("unearned", "credits")),
                            ("hidden %", share("hidden", "merged_in")), ("found %", share("found", "gold")),
                            ("core found %", share("core_found", "core")), ("core, all %", share("core_all", "core")),
                            ("false cards", [t["cards_false"] for t in ts]),
                            ("differences found", [t["diffs_found"] for t in ts])]:
            print(f"  {label:18} {sum(vals) / len(vals):6.1f}  [{min(vals):.1f}-{max(vals):.1f}]")


def print_detail(per_story: dict[str, dict], gold: dict) -> None:
    for s in gold["stories"]:
        r = per_story.get(s["id"])
        if r is None:
            continue
        print(f"\n## {s['id']}")
        for text, outlets in r["false_rows"]:
            print(f"  FALSE credit to {outlets}: {text[:110]}")
        for text, outlets in r["unearned_rows"]:
            print(f"  unearned credit to {outlets}: {text[:110]}")
        for _, outlet, text in r["hidden_facts"]:
            print(f"  hidden ({outlet}): {text[:110]}")
        for card in r["false_cards"]:
            print(f"  false card: {card}")
        for f in s["facts"]:
            if f["key"] not in r["found"]:
                by = r["seen"].get(f["key"], {})
                how = ", ".join(f"{o}={'+'.join(sorted(by[o])) if o in by else 'not extracted'}" for o in f["in"])
                print(f"  missed {'CORE ' if f.get('core') else ''}{f['key']}: {how}")


def load_rows(paths: list[Path]) -> dict[str, dict]:
    return {p.stem.removeprefix("rows-"): json.loads(p.read_text())["stories"] for p in paths}


def sentences(runs: dict[str, dict]) -> dict[str, dict[tuple[str, str, str], int]]:
    """{story: {(outlet, kind, sentence): number of runs}} over the raw model rows."""
    out: dict = defaultdict(lambda: defaultdict(int))
    for rows in runs.values():
        for sid, rs in rows.items():
            for key in {(r["q"]["o"], r["kind"], r["t"] if r["kind"] != "figure" else f"{r['label']}: {r['t']}") for r in rs}:
                out[sid][key] += 1
    return out


def audit(gold: dict, runs: dict[str, dict]) -> None:
    found = sentences(runs)
    for s in gold["stories"]:
        print(f"\n## {s['id']}")
        for (outlet, kind, text), _ in sorted(found.get(s["id"], {}).items()):
            print(f"  {','.join(sorted(matches(s, text))) or '-':28} | {outlet[:8]:8} {kind[:5]:5} | {text[:150]}")


def corpus_text() -> dict[int, tuple[str, str]]:
    """Article id -> (headline, folded headline and text) from the local frozen corpus. Empty without it: the
    labels hold fingerprints and offsets, never the words."""
    path = ROOT / "data" / "corpus.db"
    if not path.exists():
        return {}
    db = sqlite3.connect(f"file:{path}?mode=ro&immutable=1", uri=True)
    return {i: (title or "", fold(f"{title}\n{text}")) for i, title, text in db.execute("select id, title, text from articles")}


def write_review(gold: dict, runs: dict[str, dict]) -> None:
    """The labels as a sheet to read and mark up, beside what the saved runs extracted. The article words come
    from the local corpus (the sheet is not tracked)."""
    spec = {s["id"]: s for s in json.loads((DIFF / "stories.json").read_text())["stories"]}
    docs = corpus_text()
    found = sentences(runs)
    n_facts = sum(len(s["facts"]) for s in gold["stories"])
    out = ["# Diff labels: review", "",
           f"{len(gold['stories'])} stories, {n_facts} facts that two or more outlets state, "
           f"{sum(len(s['differences']) for s in gold['stories'])} numeric differences. Generated by "
           "`uv run python scripts/diff_eval.py --review`; edit `gold.json` (or mark this sheet up) and regenerate.", "",
           f"Status: {gold['status']}.", "",
           "**What to check:** (1) Does each *article* quote support the fact? Only the headline and the first 1000 "
           "tokens count, because that is all the model sees. (2) Is anything two outlets both report missing? "
           "(3) Are the **core** marks right: the event a reader must see as confirmed? (4) Are the differences real? "
           "(5) Under *extracted*, does any sentence not actually state the fact? (6) Under *unlabelled sentences*, "
           "does any state a listed fact (a pattern missed it)?", "",
           "*claim* = in the articles it is something a party says. A fact with no matched sentence was never "
           f"extracted in {len(runs)} runs, or its patterns are too strict."]
    for s in gold["stories"]:
        st = spec[s["id"]]
        head = docs.get(st["articles"][0]["id"], ("(the local corpus is not here)",))[0]
        ids = {a["feed"]: a["id"] for a in st["articles"]}
        out += ["", f"## {s['id']}: {head}", "", "Outlets: " + ", ".join(a["feed"] for a in st["articles"])]
        used = set()
        for f in s["facts"]:
            tags = ("**core** " if f.get("core") else "") + ("*claim* " if f.get("claim") else "")
            also = f" (also accepted: {', '.join(f['also'])})" if f.get("also") else ""
            out += ["", f"- [ ] {tags}`{f['key']}` {f['says']}  ", f"  stated by: {', '.join(f['in'])}{also}"]
            out += [f"  - article, {o}: “{span_text(docs[ids[o]][1], ref) if ids[o] in docs else '(corpus not here)'}”"
                    for o, ref in f["evidence"].items()]
            hits = [(o, k, t, n) for (o, k, t), n in sorted(found.get(s["id"], {}).items()) if states(f, t)]
            used |= {(o, k, t) for o, k, t, _ in hits}
            best: dict = {}
            for o, k, t, n in hits:  # one example per outlet: the most frequent
                if o not in best or n > best[o][2]:
                    best[o] = (k, t, n)
            for o, (k, t, _) in best.items():
                out.append(f"  - extracted, {o} ({'fact' if k == 'unique' else k}): {t}")
        out += ["", "**Numeric differences:** " + ("none labelled" if not s["differences"] else "")]
        for d in s["differences"]:
            out.append(f"- [ ] {d['says']}: " + ", ".join(f"{o} {v:,}" for o, v in d["values"].items()))
        rest = sorted(k for k in found.get(s["id"], {}) if k not in used)
        out += ["", f"<details><summary>Unlabelled sentences ({len(rest)})</summary>", ""]
        out += [f"- {o} ({'fact' if k == 'unique' else k}): {t}" for o, k, t in rest]
        out += ["", "</details>"]
    path = REVIEWS / "diff-REVIEW.md"
    path.write_text("\n".join(out) + "\n")
    print(f"wrote {path.relative_to(ROOT)} ({len(out)} lines)")


async def run(gold: dict, runs: dict[str, dict], corpus: Path) -> dict[str, dict[str, dict]]:
    cfg = get_config()
    llm = services.build(cfg)
    st = await llm.embed_client.status()
    if not st.ok:
        raise SystemExit(f"embed server {llm.embed_client.base} is {st.state}: scripts/llama.sh start embed")
    spec = json.loads((DIFF / "stories.json").read_text())
    results = {}
    for name, rows in runs.items():
        checked: dict[str, list[dict]] = {}
        shaped = await diff_probe.replay(corpus, spec, rows, llm.embedder, checked)
        results[name] = {s["id"]: score_story(s, shaped[s["id"]], checked[s["id"]])
                         for s in gold["stories"] if s["id"] in shaped}
    await llm.aclose()
    return results


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("rows", nargs="*", help="rows files; default: tests/golden/diff/rows-*.json")
    ap.add_argument("--corpus", default=str(ROOT / "data" / "corpus.db"))
    ap.add_argument("--detail", action="store_true", help="list wrong rows, hidden facts, false cards and missed facts")
    ap.add_argument("--audit", action="store_true", help="print every distinct sentence with the labels it matched")
    ap.add_argument("--review", action="store_true", help="write tests/golden/reviews/diff-REVIEW.md")
    args = ap.parse_args()
    gold = json.loads((DIFF / "gold.json").read_text())
    runs = load_rows([Path(p) for p in args.rows] or sorted(DIFF.glob("rows-*.json")))
    if args.audit:
        audit(gold, runs)
        return
    if args.review:
        write_review(gold, runs)
        return
    results = asyncio.run(run(gold, runs, Path(args.corpus)))
    print(f"labels: {gold['status']}\n")
    print_table({name: totals(gold, per_story) for name, per_story in results.items()})
    if args.detail:
        for name, per_story in results.items():
            print(f"\n=================== {name}")
            print_detail(per_story, gold)


if __name__ == "__main__":
    main()
