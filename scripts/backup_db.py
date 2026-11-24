"""Online backup of the SQLite database (safe while the server runs; uses SQLite's backup API).

    uv run python scripts/backup_db.py                 # data/backups/gz-YYYYmmdd-HHMMSS.db, keep 14
    uv run python scripts/backup_db.py --keep 30 --dest /mnt/nas/groundzero
"""
from __future__ import annotations

import argparse
import sqlite3
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from gz.config import get_config  # noqa: E402


def backup(src: Path, dest_dir: Path, keep: int = 14) -> Path:
    dest_dir.mkdir(parents=True, exist_ok=True)
    out = dest_dir / f"gz-{time.strftime('%Y%m%d-%H%M%S')}.db"
    with sqlite3.connect(src) as s, sqlite3.connect(out) as d:
        s.backup(d)
        ok = d.execute("PRAGMA integrity_check").fetchone()[0]
    if ok != "ok":
        out.unlink(missing_ok=True)
        raise SystemExit(f"backup failed integrity check: {ok}")
    olds = sorted(dest_dir.glob("gz-*.db"))
    for p in olds[:-keep] if keep > 0 else []:
        p.unlink()
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", type=Path, default=None)
    ap.add_argument("--dest", type=Path, default=ROOT / "data" / "backups")
    ap.add_argument("--keep", type=int, default=14)
    a = ap.parse_args()
    src = a.db or get_config().db_path
    if not src.exists():
        raise SystemExit(f"no database at {src}")
    out = backup(src, a.dest, a.keep)
    print(f"backed up {src} → {out} ({out.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
