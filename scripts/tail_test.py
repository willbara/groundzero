"""Read more of each long article: extraction at several article cuts, scored on facts that only
the later text holds (tests/golden/coverage/tail.json), on the head labels (tests/golden/coverage/gold.json, no
regression) and on the shape checks of scripts/coverage.py.

    scripts/llama.sh start chat                                  # GZ_PROFILE=gpu for the A/B; CPU for timing
    uv run python scripts/tail_test.py run OUT_DIR [--cuts 1000 1500 2000] [--seeds 42 43 44]
    uv run python scripts/tail_test.py score OUT_DIR

`run` sends each labelled article of data/corpus.db (read-only) through today's prompt, schema and support check,
cut at each length, one request at a time, and writes OUT_DIR/<cut>-<seed>.json (kept and dropped facts, tokens in
and out, time). Nothing else differs between cuts. `score` prints coverage and shape per cut, with min-max over seeds.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sqlite3
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from coverage import covered, shape  # noqa: E402

from gz import config, repo  # noqa: E402
from gz.llm import prompts, schema, services  # noqa: E402
from gz.pipeline import diff, extract  # noqa: E402

TAIL = ROOT / "tests" / "golden" / "coverage" / "tail.json"
HEAD = ROOT / "tests" / "golden" / "coverage" / "gold.json"


async def run(out: Path, cuts: list[int], seeds: list[int], corpus: Path) -> None:
    cfg = config.get_config()
    llm = services.build(cfg)
    st = await llm.chat.status()
    if not st.ok:
        raise SystemExit(f"chat server {llm.chat.base} is {st.state}")
    c = sqlite3.connect(f"{corpus.resolve().as_uri()}?mode=ro&immutable=1", uri=True)
    c.row_factory = sqlite3.Row
    ids = [a["id"] for a in json.loads(TAIL.read_text())["articles"]]
    arts = {i: repo.get_article(c, i) for i in ids}
    names = {f.id: f.name for f in repo.list_feeds(c)}
    pv = prompts.active()
    sys_tokens = len(await llm.chat.tokenize(pv.SYSTEM))
    out.mkdir(parents=True, exist_ok=True)
    for cut in cuts:
        for seed in seeds:
            path = out / f"{cut}-{seed}.json"
            if path.exists():
                continue
            facts, calls = [], []
            for i, a in arts.items():
                body = f"{a.title}\n\n{a.text}"
                text, n, _ = await llm.chat.truncate(body, cut)
                room = (st.n_ctx or cfg.chat.ctx) - sys_tokens - cfg.chat.max_tokens - 64  # as extract_story
                if room < min(cut, n):
                    raise SystemExit(f"cut {cut} does not fit the slot ({room} tokens of room)")
                title, _, rest = text.partition("\n\n")
                msgs = pv.messages(names.get(a.feed, a.feed), title, rest)
                t0 = time.perf_counter()
                res = await llm.chat.chat(msgs, schema=schema.facts_schema(pv.FIELDS, pv.MAX_FACTS),
                                          max_tokens=cfg.chat.max_tokens, temperature=cfg.chat.temperature, seed=seed,
                                          no_think=True)
                items = schema.clean_items(res.data, pv.MAX_FACTS, pv.MAX_QUOTE_CHARS, pv.MAX_TEXT_CHARS)
                ar = extract.ArticleResult(article=a)
                ar.items = items
                rows = diff.verify_rows(extract.StoryResult(None, [a], [], [ar]).rows(), [a])  # type: ignore[arg-type]
                t = res.timings
                calls.append({"article_id": i, "tokens_in": t.prompt_tokens, "tokens_out": t.completion_tokens,
                              "s": round(time.perf_counter() - t0, 2), "cut_off": res.salvaged})
                for r in rows:
                    facts.append({"article_id": i, "kind": r["kind"], "status": r["status"], "who": r.get("who"),
                                  "text": f"{r['label']}: {r['t']}" if r["kind"] == "figure" else r["t"],
                                  "quote": r["q"]["t"]})
            path.write_text(json.dumps({"cut": cut, "seed": seed, "model": st.model, "prompt": pv.VERSION,
                                        "calls": calls, "facts": facts}, ensure_ascii=False, indent=1))
            print(f"{cut}-{seed}: {len(facts)} facts, {sum(x['s'] for x in calls):.0f} s")
    await llm.aclose()


def score(out: Path) -> None:
    tail, head = json.loads(TAIL.read_text())["articles"], json.loads(HEAD.read_text())["articles"]
    runs: dict[int, list[dict]] = {}
    for p in sorted(out.glob("*-*.json")):
        d = json.loads(p.read_text())
        runs.setdefault(d["cut"], []).append(d)
    print("cut    tail found          head found        kept/article   pronoun  date-fig  no-who   tokens in  out   s/call")
    for cut, ds in sorted(runs.items()):
        rows = []
        for d in ds:
            kept = {}
            for f in d["facts"]:
                if f["status"] in ("verified", "moved"):
                    kept.setdefault(f["article_id"], []).append(f)
            t = [covered(m, kept.get(a["id"], [])) for a in tail for m in a["must"]]
            ids = {c["article_id"] for c in d["calls"]}
            h = [covered(m, kept.get(a["id"], [])) for a in head if a["id"] in ids for m in a["must"]]
            sh = shape(d["facts"])
            n = len(d["calls"])
            rows.append((sum(t), len(t), sum(h), len(h), sh["kept"] / n, sh["pronoun_led"], sh["date_as_figure"],
                         sh["claim_no_who"], sum(c["tokens_in"] or 0 for c in d["calls"]) / n,
                         sum(c["tokens_out"] or 0 for c in d["calls"]) / n, sum(c["s"] for c in d["calls"]) / n))
        rng = lambda k, f="{:.0f}", rows=rows: f"{f.format(min(r[k] for r in rows))}-{f.format(max(r[k] for r in rows))}"  # noqa: E731
        print(f"{cut:<6} {rng(0)}/{rows[0][1]:<14} {rng(2)}/{rows[0][3]:<12} {rng(4, '{:.1f}'):<14} {rng(5):<8} "
              f"{rng(6):<9} {rng(7):<7} {rng(8):<10} {rng(9):<5} {rng(10, '{:.1f}')}   ({len(rows)} seeds)")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=("run", "score"))
    ap.add_argument("out", type=Path)
    ap.add_argument("--cuts", type=int, nargs="+", default=[1000, 1500, 2000])
    ap.add_argument("--seeds", type=int, nargs="+", default=[42, 43, 44])
    ap.add_argument("--corpus", type=Path, default=ROOT / "data" / "corpus.db")
    a = ap.parse_args()
    if a.action == "run":
        asyncio.run(run(a.out, a.cuts, a.seeds, a.corpus))
    else:
        score(a.out)


if __name__ == "__main__":
    main()
