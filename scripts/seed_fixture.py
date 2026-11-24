"""Load demo/data.js into a fresh SQLite database.

    uv run python scripts/seed_fixture.py              # data/gz.db (from config)
    uv run python scripts/seed_fixture.py --db /tmp/x.db --force
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from gz.config import get_config  # noqa: E402
from gz.db import Database  # noqa: E402
from gz.seed import seed_fixture  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", type=Path, default=None)
    ap.add_argument("--force", action="store_true", help="delete an existing database first")
    ap.add_argument("--no-demo-clock", action="store_true", help="use the real clock instead of 17:15 CST")
    args = ap.parse_args()
    path = args.db or get_config().db_path
    if path.exists():
        if not args.force:
            sys.exit(f"{path} exists; pass --force to replace it")
        for suffix in ("", "-wal", "-shm"):
            Path(str(path) + suffix).unlink(missing_ok=True)
    db = Database(path)
    fx = seed_fixture(db, demo_clock=not args.no_demo_clock)
    c = db.conn
    counts = {t: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
              for t in ("folders", "feeds", "articles", "stories", "story_articles", "facts", "article_revisions")}
    named = c.execute("SELECT COUNT(*) FROM stories WHERE id NOT LIKE 'x%'").fetchone()[0]
    print(f"seeded {path}: {counts} · named stories {named} · demo clock {fx.now.isoformat()}")


if __name__ == "__main__":
    main()
