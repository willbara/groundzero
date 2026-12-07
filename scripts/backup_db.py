"""Copy the database into a folder, checked and with a SHA-256 file beside it. The app makes the same copies on its
own schedule (Settings → Data → Backups); this is the same thing done by hand.

    uv run python scripts/backup_db.py                       # data/backups, keep 14
    uv run python scripts/backup_db.py --keep 30 --dest /some/folder
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from gz import backups  # noqa: E402
from gz.config import get_config  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", type=Path, default=None)
    ap.add_argument("--dest", type=Path, default=backups.DEFAULT_DIR)
    ap.add_argument("--keep", type=int, default=14)
    a = ap.parse_args()
    src = a.db or get_config().db_path
    if not src.exists():
        raise SystemExit(f"no database at {src}")
    err = backups.check_folder(a.dest)
    if err:
        raise SystemExit(f"cannot write to {a.dest}: {err}")
    out = backups.take(src, a.dest, a.keep)
    print(f"backed up {src} → {out} ({out.stat().st_size / 1e6:.1f} MB), checksum in {out.name}.sha256")


if __name__ == "__main__":
    main()
