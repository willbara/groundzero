"""Measure prompt v10's two extra fields, status and actor, against v4.

    uv run python scripts/status_eval.py run              # GPU: 5 seeds of v4 and v10, coverage sample and diff stories
    uv run python scripts/status_eval.py score            # marks B, C and D (embed server only)
    uv run python scripts/status_eval.py sample SHEET     # the sheet to label by hand, without the model's answers
    uv run python scripts/status_eval.py check LABELS     # mark A, from labels {"<row>": {"status": .., "actor": ..}}

Everything is written under data/exp-status/, so no saved run is overwritten. `run` starts its own chat server on its
own port, which neither the app nor the tests use; the embed server (:8082) must be up.
"""
from __future__ import annotations

import argparse
import asyncio
import copy
import json
import os
import random
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import bench  # noqa: E402
import coverage  # noqa: E402
import diff_eval  # noqa: E402
import diff_probe  # noqa: E402

from gz.config import get_config  # noqa: E402
from gz.db import Database  # noqa: E402
from gz.llm import services  # noqa: E402
from gz.llm.client import LlamaClient  # noqa: E402
from gz.llm.schema import STATUSES  # noqa: E402
from gz.pipeline import diff, facts_job  # noqa: E402
from gz.pipeline.runner import Runner  # noqa: E402
from gz.pipeline.verify import check_row  # noqa: E402

OUT = ROOT / "data" / "exp-status"
CORPUS = ROOT / "data" / "corpus.db"
PROMPTS, SEEDS = ("v4", "v10"), (42, 1, 2, 3, 4)
URL = "http://127.0.0.1:8092"
MODEL = "qwen3.5-4b-q4_k_m"
SAMPLE_SEED, AT_RANDOM, PER_CLASS = 20261125, 150, 30


def items_file(kind: str, prompt: str, seed: int) -> Path:
    return OUT / f"items-{kind}-{prompt}-s{seed}.json"


# ── run ──

async def run_all() -> None:
    cfg = get_config()
    cand = next(c for c in cfg.candidates if c.name == MODEL)
    cfg.chat.url = URL
    OUT.mkdir(parents=True, exist_ok=True)
    seen: list[dict] = []
    real = facts_job.extract_story

    async def keeping(*args, **kwargs):  # the database doesn't hold the new fields, so keep the model's items here
        results = await real(*args, **kwargs)
        seen.extend({"article": r.article.id, "feed": r.article.feed, "tokens": r.completion_tokens,
                     "cut_off": r.cut_off, "error": r.error, "items": r.items} for r in results)
        return results

    facts_job.extract_story = keeping
    bench.dump_facts = lambda c, name, profile="cpu": (OUT / f"facts-{name}.json").write_text(json.dumps([
        dict(r) for r in c.execute(
            "SELECT f.story_id, f.article_id, f.feed_id, a.title, f.kind, f.status, f.drop_reason, f.text, f.quote, "
            "f.who FROM facts f JOIN articles a ON a.id=f.article_id ORDER BY f.article_id, f.ord")],
        indent=1, ensure_ascii=False) + "\n")
    spec = json.loads((diff_eval.DIFF / "stories.json").read_text())
    check_rows = diff.verify_rows
    env = {**os.environ, "GZ_PROFILE": "gpu", "GZ_CHAT_URL": URL, "GZ_RUN_TAG": "-exp",
           "GZ_CHAT_MODEL": str(bench.model_path(cand.path))}
    subprocess.run([str(ROOT / "scripts" / "llama.sh"), "start", "chat"], env=env, check=True)
    chat = LlamaClient(URL, cfg.chat.timeout_s)
    try:
        await bench.wait_ready(chat)
        for seed in SEEDS:
            for prompt in PROMPTS:  # taken in turn, so both see the same session
                cfg.chat.prompt, cfg.chat.seed = prompt, seed
                if not items_file("cov", prompt, seed).exists():
                    seen.clear()
                    row = await bench.measure(chat, f"cov-{prompt}-s{seed}", cand.path, cand.no_think, "gpu", 10,
                                              corpus=CORPUS, per_feed=5)
                    items_file("cov", prompt, seed).write_text(json.dumps(seen, ensure_ascii=False))
                    print(f"coverage {prompt} seed {seed}: {row['articles']} articles, {row['failed_calls']} failed",
                          flush=True)
                if not items_file("diff", prompt, seed).exists():
                    seen.clear()
                    rows = diff_probe.record_rows(spec)  # watches the support check, for these stories only
                    probe = OUT / "probe.db"
                    diff_probe.build_probe_db(CORPUS, spec, probe)
                    llm = services.build(cfg)
                    db = Database(probe)
                    await Runner(db, cfg, services={"llm": llm}).run(trigger="status-eval",
                                                                     stages=["extract", "verify", "diff"], force=True)
                    db.close()
                    await llm.aclose()
                    diff.verify_rows = check_rows
                    if len(rows) != len(spec["stories"]):
                        raise SystemExit(f"only {len(rows)} of {len(spec['stories'])} stories were extracted")
                    diff_probe.write_rows(OUT / f"rows-{prompt}-s{seed}.json", prompt, seed, rows)
                    items_file("diff", prompt, seed).write_text(json.dumps(seen, ensure_ascii=False))
                    print(f"diff stories {prompt} seed {seed}: {len(seen)} articles", flush=True)
    finally:
        await chat.aclose()
        subprocess.run([str(ROOT / "scripts" / "llama.sh"), "stop", "chat"], env=env, check=False)


# ── score: marks B, C, D ──

def spread(values: list[float]) -> str:
    return f"{sum(values) / len(values):6.1f} [{min(values):.1f}-{max(values):.1f}]"


def unlink_differing(shaped: dict, status_of: dict[tuple[str, str], str]) -> tuple[dict, int]:
    """Mark D's rule: a shared row keeps only the members whose status matches the shown sentence's. Removal only."""
    out, removed = copy.deepcopy(shaped), 0
    kept_rows = []
    for row in out["shared"]:
        members = row.get("members")
        if members:
            mine = {(m["o"], m["t"]): status_of[(m["o"], m["t"])] for m in members}
            shown = next(s for (_, t), s in mine.items() if t == row["t"])
            stay = [m for m in members if mine[(m["o"], m["t"])] == shown]
            removed += len(members) - len(stay)
            row["members"], row["o"] = stay, [m["o"] for m in stay]
        if len(row["o"]) >= 2:
            kept_rows.append(row)
    out["shared"] = kept_rows
    return out, removed


async def score() -> None:
    gold = json.loads(coverage.GOLD.read_text())
    table: dict[str, dict[str, list[float]]] = {p: {} for p in PROMPTS}
    put = lambda p, k, v: table[p].setdefault(k, []).append(v)  # noqa: E731
    for prompt in PROMPTS:
        for seed in SEEDS:
            facts = coverage.regate(json.loads((OUT / f"facts-cov-{prompt}-s{seed}.json").read_text()))
            s, sh = coverage.score(gold, facts), coverage.shape(facts)
            put(prompt, "core coverage %", 100 * s["core"][0] / s["core"][1])
            put(prompt, "all must-haves %", 100 * s["all"][0] / s["all"][1])
            put(prompt, "dropped %", 100 * sum(f["status"] == "dropped" for f in facts) / len(facts))
            for key in ("kept", "pronoun_led", "date_as_figure", "claim_no_who"):
                put(prompt, key, sh[key])
            calls = json.loads(items_file("cov", prompt, seed).read_text())
            put(prompt, "tokens per article", sum(c["tokens"] for c in calls) / len(calls))
            put(prompt, "cut at max_tokens", sum(bool(c["cut_off"]) for c in calls))
            put(prompt, "failed calls", sum(bool(c["error"]) for c in calls))

    spec = json.loads((diff_eval.DIFF / "stories.json").read_text())
    labels = json.loads((diff_eval.DIFF / "gold.json").read_text())
    llm = services.build(get_config())
    pooled = {k: [0, 0] for k in ("false credits", "correct credits", "facts found")}  # [as shown, with D's rule]
    unlinked = 0
    for prompt in PROMPTS:
        for seed in SEEDS:
            rows = json.loads((OUT / f"rows-{prompt}-s{seed}.json").read_text())["stories"]
            checked: dict[str, list[dict]] = {}
            shaped = await diff_probe.replay(CORPUS, spec, rows, llm.embedder, checked)
            per = {s["id"]: diff_eval.score_story(s, shaped[s["id"]], checked[s["id"]]) for s in labels["stories"]}
            t = diff_eval.totals(labels, per)
            put(prompt, "shared facts found %", 100 * t["found"] / t["gold"])
            put(prompt, "false credit %", 100 * t["false_credits"] / max(1, t["credits"]))
            put(prompt, "false cards", t["cards_false"])
            if prompt != "v10":
                continue
            calls = json.loads(items_file("diff", prompt, seed).read_text())
            status_of = {(c["feed"], i["text"]): i["status"] for c in calls for i in c["items"]}
            ruled = {}
            for s in labels["stories"]:
                changed, n = unlink_differing(shaped[s["id"]], status_of)
                unlinked += n
                ruled[s["id"]] = diff_eval.score_story(s, changed, checked[s["id"]])
            for side, result in enumerate((t, diff_eval.totals(labels, ruled))):
                pooled["false credits"][side] += result["false_credits"]
                pooled["correct credits"][side] += result["credits"] - result["false_credits"] - result["unearned"]
                pooled["facts found"][side] += result["found"]
    await llm.aclose()
    print(f"{'measure':24}  {'v4 mean [min-max]':>24}  {'v10 mean [min-max]':>24}")
    for key in table["v4"]:
        print(f"{key:24}  {spread(table['v4'][key]):>24}  {spread(table['v10'][key]):>24}")
    cost = sum(table["v10"]["tokens per article"]) / sum(table["v4"]["tokens per article"]) - 1
    print(f"\nC: v10 writes {100 * cost:+.1f}% output tokens per article")
    print(f"D: pooled over v10's {len(SEEDS)} runs, the rule unlinked {unlinked} members")
    for key, (before, after) in pooled.items():
        print(f"   {key:16} {before:4} -> {after:4}")


# ── sample and check: mark A ──

def article_rows() -> dict[int, SimpleNamespace]:
    db = diff_probe.read_only(CORPUS)
    out = {r["id"]: SimpleNamespace(id=r["id"], feed=r["feed_id"], title=r["title"] or "", text=r["text"] or "", at=0)
           for r in db.execute("SELECT id, feed_id, title, text FROM articles")}
    db.close()
    return out


def kept_items(seed: int = 42) -> list[dict]:
    """v10's items from the coverage sample that pass today's support check."""
    arts, kinds, out = article_rows(), {"fact": "unique", "claim": "claim", "figure": "fig"}, []
    for call in json.loads(items_file("cov", "v10", seed).read_text()):
        for i in call["items"]:
            row = {"t": i["value"] if i["kind"] == "figure" else i["text"], "o": [call["feed"]],
                   "q": {"o": call["feed"], "t": i["quote"]}}
            if i["kind"] == "figure":
                row["label"] = i["label"]
            if check_row(row, kinds[i["kind"]], [arts[call["article"]]])[0] != "dropped":
                out.append({"article": call["article"], **i})
    return sorted(out, key=lambda i: (i["article"], i["text"]))


def drawn() -> list[dict]:
    items, rng = kept_items(), random.Random(SAMPLE_SEED)
    for i in items:
        i["at_random"] = False
    for i in rng.sample(items, min(AT_RANDOM, len(items))):
        i["at_random"] = True
    chosen = [i for i in items if i["at_random"]]
    for status in ("denied", "opinion", "planned"):
        rest = [i for i in items if not i["at_random"] and i["status"] == status]
        chosen += rng.sample(rest, min(PER_CLASS, len(rest)))
    rng.shuffle(chosen)
    return chosen


def around(text: str, quote: str, reach: int = 350) -> str:
    at = coverage.fold(text).find(coverage.fold(quote)[:60])
    if at < 0:
        return "(quote not found as written: read the article)"
    flat = " ".join(text.split())
    return flat[max(0, at - reach): at + len(quote) + reach]


def sample(sheet: Path) -> None:
    arts = article_rows()
    out = []
    for n, i in enumerate(drawn(), 1):
        a = arts[i["article"]]
        out.append(f"[{n}] article {a.id} · {a.title}\n  FACT: {i['text']}\n  QUOTE: {i['quote']}\n"
                   f"  AROUND: {around(a.text, i['quote'])}\n")
    sheet.write_text("\n".join(out))
    print(f"wrote {len(out)} rows to {sheet}")


def check(labels_file: Path) -> None:
    labels, rows, arts = json.loads(labels_file.read_text()), drawn(), article_rows()
    if len(labels) != len(rows):
        raise SystemExit(f"{len(labels)} labels for {len(rows)} rows")
    pairs = [(i, labels[str(n)]) for n, i in enumerate(rows, 1)]
    at_random = [(i, gold) for i, gold in pairs if i["at_random"]]
    right = sum(i["status"] == gold["status"] for i, gold in at_random)
    print(f"status right on {right} of {len(at_random)} random rows = {100 * right / len(at_random):.1f}% (need 90%)")
    for status in STATUSES:
        marked = [gold for i, gold in pairs if i["status"] == status]
        truly = [i for i, gold in at_random if gold["status"] == status]
        p = sum(g["status"] == status for g in marked)
        r = sum(i["status"] == status for i in truly)
        print(f"  {status:9} precision {p}/{len(marked)}   recall {r}/{len(truly)}")
    print("confusions on all rows (label -> model):",
          sorted({(g["status"], i["status"]): sum(1 for j, h in pairs if (h["status"], j["status"]) == (g["status"], i["status"]))
                  for i, g in pairs if g["status"] != i["status"]}.items(), key=lambda kv: -kv[1]))
    everything = [i for s in SEEDS for i in kept_items(s)]
    named = [i for i in everything if i["actor"]]
    found = sum(coverage.fold(i["actor"]) in coverage.fold(f"{arts[i['article']].title} {arts[i['article']].text}")
                for i in named)
    print(f"actors copied from the article: {found} of {len(named)} non-empty ({100 * found / max(1, len(named)):.1f}%, "
          f"need 95%); empty on {len(everything) - len(named)} of {len(everything)} kept rows, all v10 runs")
    # "actor" in a label is a list of acceptable answers ("" for none); a verdict added later settles a near miss
    ok = [gold["actor_ok"] if "actor_ok" in gold else coverage.fold(i["actor"]) in map(coverage.fold, gold["actor"])
          for i, gold in at_random]
    print(f"actor right on {sum(ok)} of {len(ok)} random rows = {100 * sum(ok) / len(ok):.1f}% (need 90%)")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["run", "score", "sample", "check"])
    ap.add_argument("file", nargs="?", type=Path)
    args = ap.parse_args()
    if args.what in ("sample", "check") and not args.file:
        ap.error(f"{args.what} needs a file")
    if args.what == "run":
        asyncio.run(run_all())
    elif args.what == "score":
        asyncio.run(score())
    else:
        {"sample": sample, "check": check}[args.what](args.file)


if __name__ == "__main__":
    main()
