"""Time story grouping on a throwaway copy of the live inbox. Never writes to the live or a frozen DB.

    uv run python scripts/cluster_time.py                       # 100, 1000, 5000 newest in-play articles
    uv run python scripts/cluster_time.py --n 2000 8000 --rounds 3
    uv run python scripts/cluster_time.py --model <name>        # vectors of another stored embedder

The copy is taken with sqlite3.backup(), so the inbox may keep writing. Each round unassigns the sampled
articles (a trigger marks them waiting) and drops the stories left empty, then times cluster.cluster_new
with the app's live settings and already stored vectors: no embed server and no model call is needed.
The numbers are wall time for dev machine unless the script is run on the i5-8500T; report them with the
article count, parameters and peak RSS. Cluster work on a real run is usually 20-60 new articles.
"""
from __future__ import annotations

import argparse
import resource
import sqlite3
import statistics
import sys
import tempfile
import time
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from gz import config, repo, settings  # noqa: E402
from gz.db import Database  # noqa: E402
from gz.llm import embed  # noqa: E402
from gz.pipeline import cluster  # noqa: E402

FROZEN = {"corpus.db", "cluster-test.db", "cluster-added.db", "cluster-fresh.db", "cluster-orig.db"}


def peak_rss_mb() -> float:
    return int(Path("/proc/self/status").read_text().split("VmHWM:")[1].split()[0]) / 1024


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--db", type=Path, default=ROOT / "data" / "inbox.db", help="database to copy (never written to)")
    ap.add_argument("--n", type=int, nargs="+", default=[100, 1000, 5000],
                    help="article counts, each the newest N in play")
    ap.add_argument("--rounds", type=int, default=3, help="timed rounds per size (the first is cold)")
    ap.add_argument("--model", help="embedding model name (default: the app's config embed.name)")
    a = ap.parse_args()
    if any(n < 1 for n in a.n):
        ap.error("--n values must be at least 1")
    if a.rounds < 1:
        ap.error("--rounds must be at least 1")
    src = a.db.resolve()
    if not src.is_file():
        ap.error(f"no database at {src}")
    if src.name in FROZEN or "frozen" in src.parts:
        ap.error(f"refusing to touch a frozen database: {src}")

    with tempfile.TemporaryDirectory(prefix="gz-cluster-time-") as tmp:
        dst = Path(tmp) / "inbox.db"
        with closing(sqlite3.connect(f"{src.as_uri()}?mode=ro", uri=True, timeout=30)) as ro, \
                closing(sqlite3.connect(dst)) as cp:
            ro.backup(cp)  # cluster_gold.py's safe-copy pattern

        with closing(Database(dst)) as db:
            c = db.conn  # migrations apply to the copy only
            p = cluster.Params.from_settings(settings.load(c))
            model = a.model or config.get_config().embed.name
            since = datetime.now(UTC) - timedelta(hours=2 * p.window_h)
            in_play = repo.article_ids_in_play(c, since)
            total = c.execute("SELECT COUNT(*) FROM articles").fetchone()[0]
            print(f"copy of {src} | {total} articles, {len(in_play)} in play | {p} | model {model}", flush=True)

            for n in a.n:
                ids = in_play[-n:]
                v = embed.load(c, model, ids)
                ids = [i for i in ids if i in v]
                if not ids:  # no stored vectors: nothing to time, and the per-article rate divides by it
                    print(f"\nN=0 (newest in play) | no stored {model} vectors; run the embed stage first",
                          flush=True)
                    continue
                vectors = {i: v[i] for i in ids}
                times: list[float] = []
                print(f"\nN={len(ids)} (newest in play)", flush=True)
                for rnd in range(a.rounds):
                    with db.tx() as t:
                        t.executemany("DELETE FROM story_articles WHERE article_id=?", [(i,) for i in ids])
                        t.execute("DELETE FROM stories WHERE id NOT IN (SELECT story_id FROM story_articles)")
                    t0 = time.perf_counter()
                    with db.tx() as t:
                        res = cluster.cluster_new(t, vectors, p, article_ids=ids)
                    dt = time.perf_counter() - t0
                    times.append(dt)
                    print(f"  round {rnd + 1}: {dt:.3f}s ({dt / len(ids) * 1000:.2f} ms/article) "
                          f"joined={len(res.joined)} new={len(res.created)} refused={len(res.refused)} "
                          f"no_vector={len(res.no_vector)} peak_rss={peak_rss_mb():.0f}MB", flush=True)
                print(f"  median {statistics.median(times):.3f}s | cold {times[0]:.3f}s", flush=True)

    print(f"\nprocess peak RSS {resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024:.0f} MB")


if __name__ == "__main__":
    main()
