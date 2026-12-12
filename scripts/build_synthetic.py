"""Build data/synthetic.db from the invented articles in tests/golden/synthetic/corpus.json.

Every outlet, person, place and event in that file is made up, so it can be published and read by anyone. It is the
database the synthetic grouping labels (tests/golden/synthetic/gold-cluster.json) point at, and it is shaped like the
real labelled databases, so the same scripts run on it:

    uv run python scripts/build_synthetic.py                       # data/synthetic.db
    uv run python scripts/cluster_gold.py tests/golden/synthetic/gold-cluster.json    # needs the embed server

The real labelled sets cannot be published (their articles belong to their outlets); see tests/golden/README.md for
how to make your own.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from gz.db import Database  # noqa: E402

CORPUS = ROOT / "tests" / "golden" / "synthetic" / "corpus.json"


def build(out: Path, corpus: Path = CORPUS) -> Database:
    """A fresh database with the invented folders, feeds and articles, none grouped yet."""
    data = json.loads(corpus.read_text())
    for suffix in ("", "-wal", "-shm"):
        Path(f"{out}{suffix}").unlink(missing_ok=True)
    db = Database(out)
    with db.tx() as c:
        for i, f in enumerate(data["folders"]):
            c.execute("INSERT INTO folders (id, name, sort) VALUES (?, ?, ?)", (f["id"], f["name"], i))
        for i, f in enumerate(data["feeds"]):
            c.execute("INSERT INTO feeds (id, folder_id, name, domain, url, sort) VALUES (?, ?, ?, ?, ?, ?)",
                      (f["id"], f["folder"], f["name"], f"{f['id']}.example.test", f"https://{f['id']}.example.test/rss", i))
        for a in data["articles"]:
            c.execute("INSERT INTO articles (id, feed_id, guid, url, title, summary, text, published_at, first_seen_at) "
                      "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                      (a["id"], a["feed"], a["url"], a["url"], a["title"], a["text"], a["text"], a["published_at"],
                       a["published_at"]))
    return db


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=ROOT / "data" / "synthetic.db")
    a = ap.parse_args()
    db = build(a.out)
    n = db.conn.execute("SELECT count(*) FROM articles").fetchone()[0]
    print(f"{n} invented articles in {a.out}")


if __name__ == "__main__":
    main()
