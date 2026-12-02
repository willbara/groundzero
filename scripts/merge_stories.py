"""Join stories that split: list the candidates, apply the approved ones, undo any of them.

    uv run python scripts/merge_stories.py report [--db data/inbox.db] [--out report.md]
    uv run python scripts/merge_stories.py apply --db data/inbox.db --approved report.md
    uv run python scripts/merge_stories.py undo --db data/inbox.db --event 1234

`report` works on a throwaway copy of the database (never the file itself) with the stored article vectors, and
writes each proposed merge as a checklist item: both stories' headlines, the score, the shared rare names and the
time gap. Nothing moves. `apply` merges only the items ticked ([x]) in that file, and only while they are still
proposed by the same code on the current data; each merge is one transaction, logged as a "merge" story event that
holds all an undo needs. `undo` puts one merged story back. Stop the inbox, or apply between runs: a run in progress
also writes stories. Back the database up first (`scripts/backup_db.py`).

Settings and their measurements: gz/pipeline/cluster.py (MERGE_SIM, MERGE_HORIZON_H, MERGE_RARE) and  N.
"""
from __future__ import annotations

import argparse
import re
import sqlite3
import sys
import tempfile
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from gz import config  # noqa: E402
from gz.db import Database  # noqa: E402
from gz.llm import embed  # noqa: E402
from gz.pipeline import cluster  # noqa: E402

FROZEN = {"corpus.db", "cluster-test.db", "cluster-added.db", "cluster-fresh.db", "cmp-fresh.db", "cluster-orig.db"}
ITEM = re.compile(r"^- \[([ xX])\] merge (\S+) into (\S+)\b", re.M)


def candidates(db: Database) -> list[cluster.Merge]:
    c = db.conn
    ids = [r[0] for r in c.execute("SELECT article_id FROM story_articles")]
    vecs = embed.load(c, config.get_config().embed.name, ids)
    return cluster.merge_candidates(c, vecs)


def heads(c: sqlite3.Connection, sid: str, n: int = 4) -> list[str]:
    return [f"{r[0]} · {r[1]} ({r[2][:10]})" for r in c.execute(
        "SELECT f.name, a.title, a.published_at FROM story_articles sa JOIN articles a ON a.id=sa.article_id "
        "JOIN feeds f ON f.id=a.feed_id WHERE sa.story_id=? ORDER BY a.published_at LIMIT ?", (sid, n))]


def report(src: Path, out: Path | None) -> None:
    with tempfile.TemporaryDirectory(prefix="gz-merge-") as tmp:
        dst = Path(tmp) / "copy.db"
        with closing(sqlite3.connect(f"{src.resolve().as_uri()}?mode=ro", uri=True, timeout=30)) as ro, \
                closing(sqlite3.connect(dst)) as cp:
            ro.backup(cp)
        with closing(Database(dst)) as db:
            ms = candidates(db)
            c = db.conn
            lines = [f"# Story merges proposed for {src.name}", "",
                     f"{len(ms)} merges (bar {cluster.MERGE_SIM}, horizon {cluster.MERGE_HORIZON_H:g} h, a shared name "
                     f"in at most {cluster.MERGE_RARE:g} stories). Tick [x] the ones to apply; leave the rest.", ""]
            for m in ms:
                lines += [f"- [ ] merge {m.src} into {m.into} · {m.folder} · score {m.score:.3f} · gap {m.gap_h:g} h · "
                          f"shared: {', '.join(m.shared)}",
                          f"  - keeps {m.into} ({m.n_into} articles):", *[f"    - {h}" for h in heads(c, m.into)],
                          f"  - takes in {m.src} ({m.n_src} articles):", *[f"    - {h}" for h in heads(c, m.src)], ""]
    text = "\n".join(lines)
    if out:
        out.write_text(text, encoding="utf-8")
        print(f"{len(ms)} proposed merges → {out}")
    else:
        print(text)


def apply(path: Path, approved: Path) -> None:
    ticked = {(s, i) for mark, s, i in ITEM.findall(approved.read_text(encoding="utf-8")) if mark.lower() == "x"}
    if not ticked:
        sys.exit("nothing ticked [x] in the approved file")
    with closing(Database(path)) as db:
        proposed = {(m.src, m.into): m for m in candidates(db)}
        missing = sorted(ticked - proposed.keys())
        if missing:
            sys.exit(f"no longer proposed on the current data (re-run report): {missing}")
        for key in sorted(ticked):
            with db.tx() as c:
                ev = cluster.apply_merge(c, proposed[key])
            print(f"merged {key[0]} into {key[1]} (event {ev}; undo: --event {ev})")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("report")
    r.add_argument("--db", default=str(ROOT / "data" / "inbox.db"))
    r.add_argument("--out")
    a = sub.add_parser("apply")
    a.add_argument("--db", required=True)
    a.add_argument("--approved", required=True)
    u = sub.add_parser("undo")
    u.add_argument("--db", required=True)
    u.add_argument("--event", type=int, required=True)
    args = ap.parse_args()
    db = Path(args.db)
    if db.name in FROZEN or "frozen" in db.parts:
        ap.error(f"refusing to touch a frozen database: {db}")
    if args.cmd == "report":
        report(db, Path(args.out) if args.out else None)
    elif args.cmd == "apply":
        apply(db, Path(args.approved))
    else:
        with closing(Database(db)) as d, d.tx() as c:
            print(f"restored {cluster.undo_merge(c, args.event)}")


if __name__ == "__main__":
    main()
