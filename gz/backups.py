"""Database copies: where they go, how each is written and checked, how many are kept, and when the app takes one
on its own (Settings → Data → Backups).

A copy is written to a temporary name, checked with SQLite's integrity_check, given a SHA-256 sidecar, and only then
renamed to its final name. So a copy that exists is a whole, checked one. The folder is the setting `backupDir`;
empty means data/backups inside the repo. Relative folders are read from the repo root.
"""
from __future__ import annotations

import asyncio
import fcntl
import hashlib
import json
import logging
import os
import re
import stat
import time
import uuid
from datetime import UTC, date, datetime, timedelta
from functools import lru_cache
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
NAME = re.compile(r"gz-(\d{8}-\d{6})(?:-(\d+))?\.db")
META_KEY = "backup.last"
SINCE_KEY = "backup.since"  # when the schedule first saw this database with feeds and no copy
RETRY_AFTER_FAILURE = timedelta(hours=1)  # a failed scheduled copy is tried again after this, not every check
CHECK_EVERY_S = 60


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
    used = (NAME.fullmatch(p.name.removesuffix(".sha256")) for p in d.glob(f"gz-{stamp}*.db*"))
    n = max((int(m[2] or 1) for m in used if m and m[1] == stamp), default=0) + 1
    return d / (f"gz-{stamp}.db" if n == 1 else f"gz-{stamp}-{n}.db")


def take(db_path: Path, d: Path, keep: int) -> Path:
    """Write one checked copy into `d`, then keep only the newest `keep`. Raises if the copy cannot be made or fails
    its check; nothing is left behind in that case."""
    d.mkdir(parents=True, exist_ok=True)
    # Serialize writes to this folder, including writes from scripts/backup_db.py.
    fd = os.open(d, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        final = _final_name(d, time.strftime("%Y%m%d-%H%M%S"))
        tmp = d / f".{final.name}.tmp"
        side = final.with_name(final.name + ".sha256")
        tmp_side = side.with_name(f".{side.name}.tmp")
        for pattern in (".gz-*.db.tmp", ".gz-*.db.sha256.tmp"):
            for stale in d.glob(pattern):
                stale.unlink(missing_ok=True)
        try:
            copy_database(db_path, tmp)  # the SQLite backup API, then integrity_check; a failed copy is removed
            digest = _sha256(tmp)
            with tmp.open("rb+") as f:
                os.fsync(f.fileno())
            with tmp_side.open("w", encoding="utf-8") as f:
                f.write(f"{digest}  {final.name}\n")
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_side, side)
            os.fsync(fd)
            os.replace(tmp, final)
            os.fsync(fd)
        finally:
            tmp.unlink(missing_ok=True)
            tmp_side.unlink(missing_ok=True)
            if not final.exists():
                side.unlink(missing_ok=True)
        prune(d, keep, just_created=final)
        return final
    finally:
        os.close(fd)


def _made(p: Path) -> tuple[str, int]:
    m = NAME.fullmatch(p.name)
    return m[1], int(m[2] or 1)


def _copies(d: Path) -> list[tuple[Path, os.stat_result]]:
    copies = []
    for p in d.glob("gz-*.db"):
        if not NAME.fullmatch(p.name):
            continue
        try:
            st = p.stat()
        except FileNotFoundError:
            continue
        if stat.S_ISREG(st.st_mode):
            copies.append(((st.st_mtime_ns, _made(p)), p, st))
    return [(p, st) for _, p, st in sorted(copies)]


def prune(d: Path, keep: int, *, just_created: Path | None = None) -> list[str]:
    """Delete the oldest copies beyond `keep` (and their checksum files). Returns the names removed."""
    if keep <= 0:
        return []
    gone = []
    # Keep the newest checked copies. Unverifiable files remain visible for inspection. Age is read from the name:
    # copying the folder to another disk can give every file a new modified time.
    good = sorted((p for p, _ in _copies(d) if p != just_created and verify(p) == "ok"), key=_made)
    older_to_keep = keep - int(just_created is not None)
    for p in good[:max(0, len(good) - older_to_keep)]:
        p.unlink(missing_ok=True)
        (d / (p.name + ".sha256")).unlink(missing_ok=True)
        gone.append(p.name)
    return gone


def verify(path: Path) -> str:
    """'ok' when the copy matches its checksum, 'missing' when there is no checksum file, 'bad' when it differs."""
    side = path.parent / (path.name + ".sha256")
    try:
        with side.open("r", encoding="utf-8") as f:
            want = f.read(256).split()[0]
    except FileNotFoundError:
        return "missing"
    except (OSError, UnicodeError, IndexError):
        return "bad"
    if not re.fullmatch(r"[0-9a-fA-F]{64}", want):
        return "bad"
    try:
        st = path.stat()
        valid = _matches(path, st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns, want.lower())
    except OSError:
        return "bad"
    return "ok" if valid else "bad"


@lru_cache(maxsize=512)
def _matches(path: Path, device: int, inode: int, size: int, mtime: int, ctime: int, want: str) -> bool:
    return _sha256(path) == want


def list_copies(d: Path) -> list[dict[str, Any]]:
    out = []
    for p, st in reversed(_copies(d)):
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


def _newest_on_disk(d: Path) -> tuple[Path, os.stat_result] | None:
    """The newest checked copy in the current folder, including copies made by hand."""
    return next(((p, st) for p, st in reversed(_copies(d)) if verify(p) == "ok"), None)


def last_good_at(c, d: Path) -> datetime | None:
    """When the newest good copy was made: the app's own record, or a copy in the folder the record does not know."""
    newest = _newest_on_disk(d)
    return _good_time(c, d, newest) if newest else None


def _good_time(c, d: Path, newest: tuple[Path, os.stat_result]) -> datetime:
    p, st = newest
    record = status(c) or {}
    if record.get("dir") == str(d) and p.name == _known_name(record) and (last := _last_ok(c)):
        return last
    return datetime.fromtimestamp(st.st_mtime, UTC)


def _known_name(s: dict[str, Any] | None) -> str:
    """The file the app recorded as its last good copy (kept through a later failure)."""
    s = s or {}
    return s.get("ok_file") or s.get("file") or ""


def last_copy(c, d: Path) -> dict[str, Any] | None:
    """What the page shows as the last copy. A good copy newer than the app's record (copied into the folder by hand)
    is shown as a copy made by hand. A failed attempt newer than that copy is shown as the failure."""
    s = status(c) or {}
    newest = _newest_on_disk(d)
    here = s.get("dir") == str(d)
    if newest is None:
        return s if here and not s.get("ok") else None
    p, st = newest
    when = _good_time(c, d, newest)
    if here and p.name == _known_name(s):
        return s
    failed_later = here and not s.get("ok") and s.get("at") and datetime.fromisoformat(s["at"]) > when
    if failed_later:
        return s
    iso = when.isoformat()
    return {"at": iso, "ok": True, "file": p.name, "bytes": st.st_size, "dir": str(d), "scheduled": False,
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
    keep = int(values.get("backupKeep", 7))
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


def _schedule_state(db: Database, now: datetime):
    with db.tx(write=False) as c:
        values = settings.load(c)
        return (values, has_feeds(c), last_good_at(c, folder(values["backupDir"])),
                repo.meta_get(c, SINCE_KEY), _failed_recently(c, now))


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
        values, feeds, last, since, backing_off = await asyncio.to_thread(_schedule_state, self.db, now)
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
