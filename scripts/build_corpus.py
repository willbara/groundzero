"""Build a frozen test corpus from live feeds, for benchmarking models on realistic input.

A small sample is too thin to compare extraction models: few of its articles sit in stories where extraction
would run, and its article texts are short. This seeds the example feed list (config/feeds-example.tsv) into a
fresh database, runs the service's own ingest -> quality (full text) -> embed -> cluster -> tally stages,
and stops. The result is a snapshot: `scripts/bench.py --corpus data/corpus.db` then gives every model the
same articles. Needs the embed server (`scripts/llama.sh start embed`) and network access.

    uv run python scripts/build_corpus.py                 # data/corpus.db
    uv run python scripts/build_corpus.py --fulltext 300  # pages fetched for full text (default 300)
"""
from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from gz import fixture, repo  # noqa: E402
from gz.config import get_config  # noqa: E402
from gz.db import Database  # noqa: E402
from gz.llm import services  # noqa: E402
from gz.pipeline.digest import Settings, derive  # noqa: E402
from gz.pipeline.extract import pick_articles  # noqa: E402
from gz.pipeline.facts_job import paywall_hint  # noqa: E402
from gz.pipeline.runner import Runner  # noqa: E402
from gz.time import to_iso  # noqa: E402

STAGES = ["ingest", "quality", "embed", "cluster", "tally"]


def summarize(db: Database) -> dict:
    c = db.conn
    feeds = {f.id: f for f in repo.list_feeds(c)}
    now = repo.clock(c)[0]
    arts = repo.list_articles(c)
    res = derive(repo.list_stories(c), arts, list(feeds.values()), Settings())
    hint = paywall_hint(db)
    eligible = [d for d in res.stories.values() if d.indep >= 2]
    picks = [a for d in eligible for a in pick_articles(d, feeds, hint)[0]]
    return {
        "built": to_iso(now), "articles": len(arts), "feeds_with_articles": len({a.feed for a in arts}),
        "quality": {q: sum(1 for a in arts if a.quality == q) for q in "FPT"},
        "stories": len(res.stories), "stories_2plus_outlets": len(eligible),
        "extractable_articles": len(picks),
        "median_text_chars": int(statistics.median([len(a.text) for a in picks])) if picks else 0,
    }


EXAMPLE = ROOT / "config" / "feeds-example.tsv"


def seed_example_feeds(c) -> None:
    """The example feed list, with each feed's own full-text settings (the same rows scripts/add_feeds.py loads)."""
    sys.path.insert(0, str(ROOT / "scripts"))
    import add_feeds

    from gz.ingest import opml
    from gz.models import Feed, FeedCfg
    for r in add_feeds.read(EXAMPLE):
        folder = next((f for f in repo.list_folders(c) if f.name == r["folder"]), None) or opml.new_folder(c, r["folder"])
        repo.upsert_feed(c, Feed(id=opml.new_feed_id(c, r["url"]), folder=folder.id, name=r["name"],
                                 domain=opml.domain_of(r["url"]), url=r["url"], type=r["type"], country=r["country"],
                                 cfg=FeedCfg(ft=r["ft"], sel=r["sel"], paywall=r["paywall"])))


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data/corpus.db")
    ap.add_argument("--fulltext", type=int, default=300, help="max article pages fetched for full text")
    ap.add_argument("--force", action="store_true", help="replace an existing corpus")
    args = ap.parse_args()
    out = ROOT / args.out
    if out.exists() and not args.force:
        raise SystemExit(f"{args.out} exists; pass --force to rebuild it (or point bench.py at it as is)")
    for suffix in ("", "-wal", "-shm"):
        Path(f"{out}{suffix}").unlink(missing_ok=True)

    cfg = get_config()
    cfg.ingest.fulltext_max_per_run = args.fulltext
    llm = services.build(cfg)
    st = await llm.embed_client.status()
    if not st.ok:
        raise SystemExit(f"embed server {llm.embed_client.base} is {st.state}: scripts/llama.sh start embed")

    db = Database(out)
    with db.tx() as c:
        seed_example_feeds(c)
        repo.meta_set(c, "paywall_hint", json.dumps(sorted(fixture.PAYWALL_HINT)))
        repo.meta_set(c, "source", "corpus")
    runner = Runner(db, cfg, services={"llm": llm})
    run_id = await runner.run(trigger="corpus", stages=STAGES, force=True)
    for r in db.conn.execute("SELECT level, stage, html_safe_text FROM run_log WHERE run_id=? ORDER BY id", (run_id,)):
        print(f"[{r[1]:8}] {r[0]:4} {r[2][:160]}")
    await llm.aclose()
    summary = summarize(db)
    (out.with_suffix(".json")).write_text(json.dumps(summary, indent=1) + "\n")
    print("\n" + json.dumps(summary, indent=1))
    print(f"\nwrote {args.out}")


if __name__ == "__main__":
    asyncio.run(main())
