"""Clustering eval harness.

Embeds the 174 fixture articles with the configured embed server, clusters them from scratch in time
order, and scores pairwise precision / recall / F1 against the fixture's `s` labels.

Be honest about what this measures: the labels came from the original build, so they are a regression
baseline, not ground truth; the 90 unlabeled articles count as singletons. The labels were made folder by
folder (three events appear as one News and one Tech story, and no story spans folders), so this scores
with grouping kept within folders. The app now groups across folders by default; scripts/cluster_gold.py
scores that on real articles, which is the measure that decides grouping changes.

    uv run python scripts/eval_cluster.py                      # score at the settings' sim/window
    uv run python scripts/eval_cluster.py --sweep 0.70:0.90:0.02
    uv run python scripts/eval_cluster.py --write-baseline     # record tests/golden/cluster_baseline.json
    uv run python scripts/eval_cluster.py --fake               # offline smoke test (hashed bag of words, not a model)
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from gz import fixture, repo  # noqa: E402
from gz.config import get_config  # noqa: E402
from gz.db import Database  # noqa: E402
from gz.llm import embed  # noqa: E402
from gz.llm.services import build  # noqa: E402
from gz.pipeline import cluster  # noqa: E402

BASELINE = ROOT / "tests" / "golden" / "cluster_baseline.json"


def fresh_db(path: Path) -> tuple[Database, fixture.Fixture]:
    fx = fixture.load()
    db = Database(path)
    with db.tx() as c:
        for f in fx.folders:
            repo.upsert_folder(c, f)
        for f in fx.feeds:
            repo.upsert_feed(c, f)
        for a in fx.articles:
            repo.insert_article(c, a, explicit_id=True)
    return db, fx


def gold_labels(fx: fixture.Fixture) -> dict[int, str | None]:
    return {a.id: (None if a.story.startswith("x") else a.story) for a in fx.articles}


async def embed_all(db: Database, fake: bool) -> tuple[dict, str]:
    cfg = get_config()
    if fake:
        from fakellama import FakeLlama
        f = FakeLlama(model="hashed-bow")
        llm = build(cfg, embed_transport=f.transport())
        llm.embedder.cfg = llm.embedder.cfg.model_copy(update={"name": "hashed-bow (fake)"})
    else:
        llm = build(cfg)
        st = await llm.embed_client.status()
        if not st.ok:
            raise SystemExit(f"embed server at {cfg.embed.url} is {st.state}: {st.error}. Start it with scripts/llama.sh start embed")
    ids = [r[0] for r in db.conn.execute("SELECT id FROM articles ORDER BY id")]
    await llm.embedder.ensure(db, ids)
    vecs = embed.load(db.conn, llm.embedder.model)
    await llm.aclose()
    return vecs, llm.embedder.model


def score(db: Database, vecs: dict, gold: dict, p: cluster.Params) -> dict:
    with db.tx() as c:
        c.execute("DELETE FROM story_articles")
        c.execute("DELETE FROM stories")
        c.execute("DELETE FROM story_events")
        res = cluster.cluster_new(c, vecs, p)
    pred = dict(db.conn.execute("SELECT article_id, story_id FROM story_articles").fetchall())
    s = cluster.pair_scores(pred, gold)
    s.update(sim=p.sim, window_h=p.window_h, sanity=p.sanity, stories=len(set(pred.values())), refused=len(res.refused))
    return s


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fake", action="store_true", help="hashed bag-of-words embedder (offline smoke test, not a model)")
    ap.add_argument("--sim", type=float)
    ap.add_argument("--window", type=float, default=72)
    ap.add_argument("--no-sanity", action="store_true")
    ap.add_argument("--sweep", help="start:stop:step for the similarity threshold")
    ap.add_argument("--write-baseline", action="store_true")
    args = ap.parse_args()
    with tempfile.TemporaryDirectory() as d:
        db, fx = fresh_db(Path(d) / "eval.db")
        vecs, model = asyncio.run(embed_all(db, args.fake))
        gold = gold_labels(fx)
        sims = [args.sim or cluster.SIM]
        if args.sweep:
            a, b, st = (float(x) for x in args.sweep.split(":"))
            sims = [round(a + i * st, 4) for i in range(int(round((b - a) / st)) + 1)]
        rows = [score(db, vecs, gold, cluster.Params(sim=s, window_h=args.window, sanity=not args.no_sanity, per_folder=True))
                for s in sims]
    print(f"model {model} · {len(gold)} articles · {sum(1 for v in gold.values() if v)} labelled into "
          f"{len({v for v in gold.values() if v})} stories")
    print(f"{'sim':>6} {'P':>7} {'R':>7} {'F1':>7} {'stories':>8} {'refused':>8}")
    for r in rows:
        print(f"{r['sim']:>6.2f} {r['precision']:>7.3f} {r['recall']:>7.3f} {r['f1']:>7.3f} {r['stories']:>8} {r['refused']:>8}")
    best = max(rows, key=lambda r: r["f1"])
    if args.write_baseline:
        if args.fake:
            raise SystemExit("refusing to write a baseline from the fake embedder")
        BASELINE.write_text(json.dumps({"model": model, "note": "regression baseline vs original-build labels, not ground truth; "
                                        "scored within folders, as the labels were made. Was F1 0.798 (cosine only, sim 0.88) "
                                        "before 2026-11-24: lowered when grouping was retuned on real articles",
                                        **best}, indent=1) + "\n")
        print(f"wrote {BASELINE.relative_to(ROOT)} (best F1 {best['f1']:.3f} at sim {best['sim']:.2f})")
    return rows


if __name__ == "__main__":
    main()
