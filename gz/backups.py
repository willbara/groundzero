"""Database copies: where they go, how each is written and checked, how many are kept, and when the app takes one
on its own (Settings → Data → Backups).

A copy is written to a temporary name, checked with SQLite's integrity_check, given a SHA-256 sidecar, and only then
renamed to its final name. So a copy that exists is a whole, checked one. The folder is the setting `backupDir`;
empty means data/backups inside the repo. Relative folders are read from the repo root.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import re
import threading
import time
import uuid
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from . import repo, settings
from .backup import copy_database
from .config import ROOT, Config
from .db import Database
from .time import utc_now

log = logging.getLogger("gz.backups")
DEFAULT_DIR = ROOT / "data" / "backups"
NAME = re.compile(r"gz-\d{8}-\d{6}(-\d+)?\.db")
META_KEY = "backup.last"
SINCE_KEY = "backup.since"  # when the schedule first saw this database with feeds and no copy
RETRY_AFTER_FAILURE = timedelta(hours=1)  # a failed scheduled copy is tried again after this, not every check
CHECK_EVERY_S = 60
_LOCK = threading.Lock()  # one copy at a time: the schedule and "Back up now" share it


def folder(setting: str) -> Path:
    """The folder the setting names, made absolute. Empty means data/backups in the repo."""
    if not setting.strip():
        return DEFAULT_DIR
    p = Path(os.path.expanduser(setting.strip()))
    return p if p.is_absolute() else ROOT / p


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def check_folder(d: Path) -> str | None:
    """None if copies can be written to this folder (it is created if missing); otherwise why not."""
    try:
        d.mkdir(parents=True, exist_ok=True)
        probe = d / f".write-test-{uuid.uuid4().hex}"  # unique: two tabs may ask at once
        probe.write_bytes(b"ok")
        probe.unlink()
    except OSError as e:
        return f"{e.strerror or e}"
    return None


def _final_name(d: Path, stamp: str) -> Path:
    n, out = 1, d / f"gz-{stamp}.db"
    while out.exists() or (d / (out.name + ".sha256")).exists():
        n += 1
        out = d / f"gz-{stamp}-{n}.db"
    return out


def take(db_path: Path, d: Path, keep: int) -> Path:
    """Write one checked copy into `d`, then keep only the newest `keep`. Raises if the copy cannot be made or fails
    its check; nothing is left behind in that case."""
    with _LOCK:
        d.mkdir(parents=True, exist_ok=True)
        final = _final_name(d, time.strftime("%Y%m%d-%H%M%S"))
        tmp = d / f".{final.name}.tmp"
        for stale in d.glob(".gz-*.db.tmp"):  # copies cut short by a crash
            stale.unlink(missing_ok=True)
        try:
            copy_database(db_path, tmp)  # the SQLite backup API, then integrity_check; a failed copy is removed
            digest = _sha256(tmp)
            with tmp.open("rb+") as f:
                os.fsync(f.fileno())
            os.replace(tmp, final)
            (d / (final.name + ".sha256")).write_text(f"{digest}  {final.name}\n", encoding="utf-8")
        finally:
            tmp.unlink(missing_ok=True)
        prune(d, keep)
        return final


def prune(d: Path, keep: int) -> list[str]:
    """Delete the oldest copies beyond `keep` (and their checksum files). Returns the names removed."""
    if keep <= 0:
        return []
    copies = sorted(p for p in d.glob("gz-*.db") if NAME.fullmatch(p.name))
    gone = []
    for p in copies[:-keep]:
        p.unlink(missing_ok=True)
        (d / (p.name + ".sha256")).unlink(missing_ok=True)
        gone.append(p.name)
    return gone


def verify(path: Path) -> str:
    """'ok' when the copy matches its checksum, 'missing' when there is no checksum file, 'bad' when it differs."""
    side = path.parent / (path.name + ".sha256")
    if not side.exists():
        return "missing"
    try:
        want = side.read_text(encoding="utf-8").split()[0]
    except (OSError, IndexError):
        return "bad"
    return "ok" if _sha256(path) == want else "bad"


def list_copies(d: Path) -> list[dict[str, Any]]:
    out = []
    for p in sorted((p for p in d.glob("gz-*.db") if NAME.fullmatch(p.name)), reverse=True) if d.is_dir() else []:
        st = p.stat()
        out.append({"name": p.name, "bytes": st.st_size, "at": datetime.fromtimestamp(st.st_mtime, UTC).isoformat(),
                    "checksum": verify(p)})
    return out


# ── the schedule: slots are local clock times; a missed slot is taken at the next check ──

def _slot(day: date, at: str, tz: ZoneInfo, every: str) -> datetime | None:
    if every == "Weekly" and day.weekday() != 0:  # weekly copies run on Mondays
        return None
    h, m = (int(x) for x in at.split(":"))
    return datetime(day.year, day.month, day.day, h, m, tzinfo=tz).astimezone(UTC)


def latest_slot(now: datetime, every: str, at: str, zone: str) -> datetime | None:
    """The most recent scheduled moment at or before `now`, or None when the schedule is off."""
    if every not in ("Daily", "Weekly"):
        return None
    tz = ZoneInfo(zone)
    today = now.astimezone(tz).date()
    for back in range(0, 8):
        s = _slot(today - timedelta(days=back), at, tz, every)
        if s and s <= now:
            return s
    return None


def next_slot(now: datetime, every: str, at: str, zone: str) -> datetime | None:
    if every not in ("Daily", "Weekly"):
        return None
    tz = ZoneInfo(zone)
    today = now.astimezone(tz).date()
    for fwd in range(0, 9):
        s = _slot(today + timedelta(days=fwd), at, tz, every)
        if s and s > now:
            return s
    return None


def due(now: datetime, every: str, at: str, zone: str, last_ok: datetime | None) -> bool:
    """A copy is due when the latest slot has passed and no good copy was made since it."""
    slot = latest_slot(now, every, at, zone)
    return slot is not None and (last_ok is None or last_ok < slot)


# ── the status the page shows, kept in the meta table ──

def status(c) -> dict[str, Any] | None:
    raw = repo.meta_get(c, META_KEY)
    return json.loads(raw) if raw else None


def record(c, **fields: Any) -> None:
    repo.meta_set(c, META_KEY, json.dumps({**(status(c) or {}), **fields}, ensure_ascii=False))


def _last_ok(c) -> datetime | None:
    """When the last good copy was made. A failed copy does not move it."""
    s = status(c) or {}
    raw = s.get("ok_at") or (s.get("at") if s.get("ok") else None)
    return datetime.fromisoformat(raw) if raw else None


def _newest_on_disk(d: Path) -> Path | None:
    """The newest copy in the folder by file time, whoever made it (the app or scripts/backup_db.py)."""
    if not d.is_dir():
        return None
    files = [p for p in d.glob("gz-*.db") if NAME.fullmatch(p.name)]
    return max(files, key=lambda p: p.stat().st_mtime, default=None)


def _mtime(p: Path) -> datetime:
    return datetime.fromtimestamp(p.stat().st_mtime, UTC)


def last_good_at(c, d: Path) -> datetime | None:
    """When the newest good copy was made: the app's own record, or a copy in the folder the record does not know."""
    ok = _last_ok(c)
    p = _newest_on_disk(d)
    if p is None or p.name == _known_name(status(c)):
        return ok
    return _mtime(p) if ok is None or _mtime(p) > ok else ok


def _known_name(s: dict[str, Any] | None) -> str:
    """The file the app recorded as its last good copy (kept through a later failure)."""
    s = s or {}
    return s.get("ok_file") or s.get("file") or ""


def last_copy(c, d: Path) -> dict[str, Any] | None:
    """What the page shows as the last copy. A good copy newer than the app's record (copied into the folder by hand)
    is shown as a copy made by hand. A failed attempt newer than that copy is shown as the failure."""
    s = status(c) or {}
    when = last_good_at(c, d)
    if when is None or (_last_ok(c) == when):
        return s or None
    failed_later = bool(s) and not s.get("ok") and s.get("at") and datetime.fromisoformat(s["at"]) > when
    if failed_later:
        return s
    p = _newest_on_disk(d)
    iso = when.isoformat()
    return {"at": iso, "ok": True, "file": p.name, "bytes": p.stat().st_size, "dir": str(d), "scheduled": False,
            "error": "", "ok_at": iso}


def has_feeds(c) -> bool:
    """A database with no feeds has nothing worth a scheduled copy, and its copies would push good ones out."""
    return c.execute("SELECT 1 FROM feeds LIMIT 1").fetchone() is not None


def _failed_recently(c, now: datetime) -> bool:
    """The last attempt failed less than RETRY_AFTER_FAILURE ago: do not retry the scheduled copy yet."""
    s = status(c) or {}
    if s.get("ok") or not s.get("at"):
        return False
    return now - datetime.fromisoformat(s["at"]) < RETRY_AFTER_FAILURE


def run_now(db: Database, values: dict[str, Any], *, scheduled: bool = False,
            when: datetime | None = None) -> dict[str, Any]:
    """Take one copy with the folder and retention in `values` (the saved settings). Returns the status it recorded."""
    d = folder(values.get("backupDir", ""))
    keep = int(values.get("backupKeep", 14))
    stamp = (when or utc_now()).isoformat()  # the scheduler passes its own clock, so the back-off compares like with like
    err = check_folder(d)
    try:
        if err:
            raise OSError(f"cannot write to {d}: {err}")
        out = take(db.path, d, keep)
        result = {"at": stamp, "ok": True, "file": out.name, "bytes": out.stat().st_size, "dir": str(d),
                  "scheduled": scheduled, "error": ""}
    except Exception as e:  # noqa: BLE001 - a failed copy is reported on the page, never raised into the app
        log.warning("database copy failed: %s", e)
        result = {"at": stamp, "ok": False, "file": "", "bytes": 0, "dir": str(d), "scheduled": scheduled,
                  "error": f"{type(e).__name__}: {e}"[:300]}
    with db.tx() as c:
        # a failure keeps the last good time and file
        record(c, **result, **({"ok_at": stamp, "ok_file": result["file"]} if result["ok"] else {}))
    return result


def _write_since(db: Database, value: str | None) -> None:
    with db.tx() as c:  # a write can wait for the lock: it runs in a worker thread, not on the event loop
        repo.meta_set(c, SINCE_KEY, value)


class Keeper:
    """Takes the scheduled copies while the app runs. Starts with the app's other background work."""

    def __init__(self, db: Database, cfg: Config):
        self.db, self.cfg = db, cfg
        self.task: asyncio.Task | None = None

    def start(self) -> None:
        self.task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        if self.task:
            self.task.cancel()
            try:
                await self.task
            except asyncio.CancelledError:
                pass
            self.task = None

    async def _loop(self) -> None:
        while True:
            try:
                await self.tick()
            except Exception:  # noqa: BLE001 - the schedule must survive anything
                log.exception("backup schedule check failed")
            await asyncio.sleep(CHECK_EVERY_S)

    async def tick(self, now: datetime | None = None) -> dict[str, Any] | None:
        now = now or utc_now()
        with self.db.tx(write=False) as c:
            values = settings.load(c)
            feeds = has_feeds(c)
            last = last_good_at(c, folder(values["backupDir"]))
            since = repo.meta_get(c, SINCE_KEY)
            backing_off = _failed_recently(c, now)
        active = feeds and values["backupEvery"] in ("Daily", "Weekly")  # no feeds, or the schedule is off: no start
        if not active:
            if last is None and since is not None:  # forget the start, so turning the schedule back on waits again
                await asyncio.to_thread(_write_since, self.db, None)
            return None
        if last is None and since is None:  # first sight of this database: its first copy waits for the next slot
            since = now.isoformat()
            await asyncio.to_thread(_write_since, self.db, since)
        if last is None:
            last = datetime.fromisoformat(since)
        zone = settings.zone(values, self.cfg.time.display_tz)
        if backing_off or not due(now, values["backupEvery"], values["backupAt"], zone, last):
            return None
        return await asyncio.to_thread(run_now, self.db, values, scheduled=True, when=now)
