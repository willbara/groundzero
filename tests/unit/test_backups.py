"""Database copies (gz/backups.py): the folder, the schedule, how a copy is written and checked, how many are kept,
and the zone and backup settings that feed them."""
from __future__ import annotations

import asyncio
import os
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from gz import backups, settings
from gz.config import ROOT


def utc(*a) -> datetime:
    return datetime(*a, tzinfo=UTC)


# ── the folder ──

def test_empty_folder_setting_is_data_backups_in_the_repo():
    assert backups.folder("") == ROOT / "data" / "backups"
    assert backups.folder("   ") == ROOT / "data" / "backups"


def test_relative_folder_starts_from_the_repo_and_absolute_is_kept(tmp_path):
    assert backups.folder("copies/here") == ROOT / "copies" / "here"
    assert backups.folder(str(tmp_path)) == tmp_path


def test_check_folder_makes_a_missing_folder_and_reports_a_bad_one(tmp_path):
    assert backups.check_folder(tmp_path / "new" / "deeper") is None
    assert (tmp_path / "new" / "deeper").is_dir()
    blocker = tmp_path / "a-file"
    blocker.write_text("not a folder")
    assert backups.check_folder(blocker / "inside") is not None


# ── the schedule (Chicago: 03:30 is 09:30 UTC in winter, 08:30 UTC in summer) ──

ZONE = "America/Chicago"


def test_daily_slots_are_local_times():
    now = utc(2026, 12, 6, 9, 0)  # before 03:30 CST on Dec 6, it is still Dec 5's slot
    assert backups.latest_slot(now, "Daily", "03:30", ZONE) == utc(2026, 12, 5, 9, 30)
    assert backups.next_slot(now, "Daily", "03:30", ZONE) == utc(2026, 12, 6, 9, 30)


def test_weekly_slots_are_mondays():
    now = utc(2026, 12, 6, 12, 0)  # Sunday
    assert backups.latest_slot(now, "Weekly", "03:30", ZONE) == utc(2026, 11, 30, 9, 30)
    assert backups.next_slot(now, "Weekly", "03:30", ZONE) == utc(2026, 12, 7, 9, 30)


def test_slot_keeps_its_local_time_across_the_daylight_saving_change():
    # Chicago springs forward at 02:00 on 2026-03-08, so 03:30 that day is already CDT (08:30 UTC); it falls back on
    # 2026-11-01, when 03:30 is CST again (09:30 UTC)
    assert backups.next_slot(utc(2026, 3, 7, 12, 0), "Daily", "03:30", ZONE) == utc(2026, 3, 8, 8, 30)
    assert backups.next_slot(utc(2026, 3, 8, 12, 0), "Daily", "03:30", ZONE) == utc(2026, 3, 9, 8, 30)
    assert backups.next_slot(utc(2026, 10, 31, 12, 0), "Daily", "03:30", ZONE) == utc(2026, 11, 1, 9, 30)


def test_off_has_no_slots_and_is_never_due():
    now = utc(2026, 12, 6, 12, 0)
    assert backups.latest_slot(now, "Off", "03:30", ZONE) is None
    assert backups.next_slot(now, "Off", "03:30", ZONE) is None
    assert not backups.due(now, "Off", "03:30", ZONE, None)


def test_due_once_the_slot_has_passed_and_no_good_copy_came_after_it():
    now = utc(2026, 12, 6, 10, 0)  # after the 09:30 UTC slot
    assert backups.due(now, "Daily", "03:30", ZONE, None)  # never copied: due at once
    assert backups.due(now, "Daily", "03:30", ZONE, utc(2026, 12, 5, 10, 0))  # last copy before the slot
    assert not backups.due(now, "Daily", "03:30", ZONE, utc(2026, 12, 6, 9, 31))  # copied after it
    assert not backups.due(utc(2026, 12, 6, 9, 0), "Daily", "03:30", ZONE, utc(2026, 12, 5, 9, 31))  # not yet


def test_a_missed_copy_is_due_when_the_app_starts_late():
    # The app was off from Monday to Thursday: the one due slot is taken on Thursday
    assert backups.due(utc(2026, 12, 10, 15, 0), "Daily", "03:30", ZONE, utc(2026, 12, 7, 9, 31))


# ── writing, checking and keeping copies ──

def _source(path: Path, rows: int = 3) -> Path:
    c = sqlite3.connect(path)
    c.execute("CREATE TABLE articles (id INTEGER PRIMARY KEY, title TEXT)")
    c.executemany("INSERT INTO articles(title) VALUES (?)", [(f"story {i}",) for i in range(rows)])
    c.commit()
    c.close()
    return path


def test_a_copy_is_whole_checked_and_has_a_matching_checksum(tmp_path):
    src = _source(tmp_path / "live.db")
    out = backups.take(src, tmp_path / "copies", keep=14)
    assert out.name.startswith("gz-") and out.suffix == ".db"
    assert backups.verify(out) == "ok"
    side = out.parent / (out.name + ".sha256")
    assert side.read_text().split()[0] == backups._sha256(out)
    c = sqlite3.connect(out)
    assert c.execute("SELECT COUNT(*) FROM articles").fetchone()[0] == 3
    c.close()
    assert not list((tmp_path / "copies").glob(".*tmp"))  # nothing left half-written


def test_a_failed_copy_leaves_no_file_behind(tmp_path, monkeypatch):
    src = _source(tmp_path / "live.db")

    def broken(_src, out):
        out.write_bytes(b"half a database")
        raise RuntimeError("backup failed integrity check: database disk image is malformed")

    monkeypatch.setattr(backups, "copy_database", broken)
    with pytest.raises(RuntimeError):
        backups.take(src, tmp_path / "copies", keep=14)
    assert list((tmp_path / "copies").glob("*")) == []


def test_a_stale_temporary_file_from_a_crash_is_cleared(tmp_path):
    dest = tmp_path / "copies"
    dest.mkdir()
    (dest / ".gz-20261206-033000.db.tmp").write_bytes(b"cut short")
    out = backups.take(_source(tmp_path / "live.db"), dest, keep=14)
    assert out.exists() and not list(dest.glob(".*tmp"))


def test_only_the_newest_copies_are_kept_and_their_checksums_go_too(tmp_path):
    dest = tmp_path / "copies"
    src = _source(tmp_path / "live.db")
    names = []
    for stamp in ("20261201-030000", "20261202-030000", "20261203-030000", "20261204-030000"):
        dest.mkdir(exist_ok=True)
        p = dest / f"gz-{stamp}.db"
        p.write_bytes(src.read_bytes())
        (dest / (p.name + ".sha256")).write_text(backups._sha256(p))
        names.append(p.name)
    gone = backups.prune(dest, keep=2)
    assert gone == names[:2]
    assert sorted(p.name for p in dest.glob("gz-*.db")) == names[2:]
    assert not (dest / (names[0] + ".sha256")).exists()


def test_a_copy_with_a_wrong_checksum_is_reported_not_hidden(tmp_path):
    dest = tmp_path / "copies"
    out = backups.take(_source(tmp_path / "live.db"), dest, keep=14)
    out.write_bytes(out.read_bytes() + b"x")  # changed after it was written
    assert backups.verify(out) == "bad"
    assert backups.list_copies(dest)[0]["checksum"] == "bad"


def test_retention_keeps_the_newest_copy_in_the_same_second(empty_db, tmp_path, monkeypatch):
    dest = tmp_path / "copies"
    monkeypatch.setattr(backups.time, "strftime", lambda _: "20261211-120000")
    first = backups.take(empty_db.path, dest, keep=1)
    second = backups.take(empty_db.path, dest, keep=1)
    assert second.name.endswith("-2.db") and second.is_file()
    assert not first.exists()
    assert backups.verify(second) == "ok"


def test_retention_goes_by_the_time_in_the_name_not_the_files_own(tmp_path):
    names = [f"gz-2026120{n}-030000.db" for n in (1, 2, 3)]
    for age, name in enumerate(names):   # as after copying the folder to another disk: the newest copy looks oldest
        p = tmp_path / name
        p.write_bytes(name.encode())
        (tmp_path / f"{name}.sha256").write_text(backups._sha256(p))
        os.utime(p, (1_800_000_000 - age, 1_800_000_000 - age))
    assert backups.prune(tmp_path, keep=1) == names[:2]
    assert (tmp_path / names[2]).exists()


def test_unchecked_file_cannot_replace_the_latest_good_copy(empty_db, tmp_path):
    dest = tmp_path / "copies"
    good = backups.take(empty_db.path, dest, keep=1)
    bad = dest / "gz-20261212-230000.db"
    bad.write_bytes(b"incomplete database")
    assert backups.last_copy(empty_db.conn, dest)["file"] == good.name
    assert backups.last_good_at(empty_db.conn, dest) == datetime.fromtimestamp(good.stat().st_mtime, UTC)
    assert backups.prune(dest, keep=1) == []
    good.write_bytes(b"damaged")
    assert backups.last_good_at(empty_db.conn, dest) is None


def test_run_now_records_the_result_and_the_last_good_copy_time(empty_db, tmp_path):
    values = {"backupDir": str(tmp_path / "copies"), "backupKeep": 7}
    result = backups.run_now(empty_db, values)
    assert result["ok"] and result["file"].startswith("gz-") and result["bytes"] > 0
    with empty_db.tx(write=False) as c:
        last = backups.status(c)
    assert last["ok"] and last["file"] == result["file"] and last["scheduled"] is False


def test_a_copy_put_in_the_folder_by_hand_is_the_last_copy(empty_db, tmp_path):
    folder = tmp_path / "copies"
    good = utc(2026, 12, 1, 9, 0)
    with empty_db.tx() as c:
        backups.record(c, at=good.isoformat(), ok=True, ok_at=good.isoformat(), file="old", bytes=1, dir="d",
                       scheduled=True, error="")
    out = backups.take(empty_db.path, folder, keep=14)  # what scripts/backup_db.py does: no record is written
    later = utc(2026, 12, 6, 10, 0).timestamp()
    os.utime(out, (later, later))
    with empty_db.tx(write=False) as c:
        last = backups.last_copy(c, folder)
        assert last["ok"] and last["file"] == out.name and last["scheduled"] is False
        assert backups.last_good_at(c, folder) == utc(2026, 12, 6, 10, 0)  # the scheduler counts it too


def test_the_apps_own_copy_is_not_mistaken_for_one_made_by_hand(empty_db, tmp_path):
    values = {"backupDir": str(tmp_path / "copies"), "backupKeep": 14}
    result = backups.run_now(empty_db, values, scheduled=True)  # the file is written after the record's time
    with empty_db.tx(write=False) as c:
        last = backups.last_copy(c, tmp_path / "copies")
    assert last["file"] == result["file"] and last["scheduled"] is True


def test_run_now_reports_a_folder_it_cannot_write_to(empty_db, tmp_path):
    blocker = tmp_path / "a-file"
    blocker.write_text("x")
    result = backups.run_now(empty_db, {"backupDir": str(blocker / "copies"), "backupKeep": 14})
    assert result["ok"] is False and "cannot write" in result["error"]


# ── the settings behind them ──

def test_zone_follows_settings_then_config():
    assert settings.zone({"displayTz": ""}, "America/Chicago") == "America/Chicago"
    assert settings.zone({"displayTz": "Europe/London"}, "America/Chicago") == "Europe/London"
    assert settings.zone({}, "America/Chicago") == "America/Chicago"


def test_display_zone_must_be_a_real_zone():
    assert settings.validate({"displayTz": "Europe/London"}) == {"displayTz": "Europe/London"}
    assert settings.validate({"displayTz": ""}) == {"displayTz": ""}
    with pytest.raises(settings.SettingsError):
        settings.validate({"displayTz": "Mars/Olympus_Mons"})
    with pytest.raises(settings.SettingsError):
        settings.validate({"displayTz": "../../etc/passwd"})


def test_backup_settings_are_checked():
    assert settings.validate({"backupAt": "03:30", "backupEvery": "Weekly", "backupKeep": 30}) == \
        {"backupAt": "03:30", "backupEvery": "Weekly", "backupKeep": 30}
    for bad in ({"backupAt": "25:00"}, {"backupAt": "3:30"}, {"backupEvery": "Hourly"}, {"backupKeep": 0},
                {"backupKeep": 366}, {"backupKeep": 7.5}, {"backupKeep": "7"}, {"backupKeep": True}):
        with pytest.raises(settings.SettingsError):
            settings.validate(bad)
    for n in (1, 5, 21, 365):                                      # any whole number of copies, not just the presets
        assert settings.validate({"backupKeep": n}) == {"backupKeep": n}


def test_a_failed_scheduled_copy_is_retried_after_the_back_off_not_every_check(empty_db, tmp_path):
    good = utc(2026, 12, 1, 9, 0)
    with empty_db.tx() as c:
        backups.record(c, at=good.isoformat(), ok=True, ok_at=good.isoformat(), file="x", bytes=1, dir="d",
                       scheduled=True, error="")
    blocked = tmp_path / "a-file"
    blocked.write_text("not a folder")
    values = {**settings.DEFAULTS, "backupDir": str(blocked / "copies")}
    failed = backups.run_now(empty_db, values, scheduled=True)
    assert failed["ok"] is False
    with empty_db.tx(write=False) as c:
        assert backups._last_ok(c) == good  # the failure did not move the last good copy
        assert backups._failed_recently(c, datetime.fromisoformat(failed["at"]) + timedelta(minutes=5))
        assert not backups._failed_recently(c, datetime.fromisoformat(failed["at"]) + timedelta(hours=2))


# ── the scheduler: an empty database is not copied, and the first copy waits for the next slot ──

class _Calls:
    def __init__(self):
        self.n = 0

    def run(self, db, values, *, scheduled=False, when=None):
        self.n += 1
        return {"ok": True, "scheduled": scheduled}


@pytest.fixture
def scheduler(monkeypatch, tmp_path):
    calls = _Calls()
    monkeypatch.setattr(backups, "run_now", calls.run)
    monkeypatch.setattr(backups, "DEFAULT_DIR", tmp_path / "copies")
    return calls


def _keeper(db):
    return backups.Keeper(db, SimpleNamespace(time=SimpleNamespace(display_tz="America/Chicago")))


def test_a_database_with_no_feeds_is_not_copied_on_schedule(empty_db, scheduler):
    asyncio.run(_keeper(empty_db).tick(now=utc(2026, 12, 8, 15, 0)))  # well past a 03:30 slot
    assert scheduler.n == 0
    with empty_db.tx(write=False) as c:
        assert backups.repo.meta_get(c, backups.SINCE_KEY) is None  # no anchor either: timing starts with feeds


def test_the_first_copy_waits_for_the_next_slot(seeded_db, scheduler):
    keeper = _keeper(seeded_db)
    asyncio.run(keeper.tick(now=utc(2026, 12, 7, 22, 56)))  # 16:56 Chicago: the 03:30 slot has passed
    assert scheduler.n == 0
    asyncio.run(keeper.tick(now=utc(2026, 12, 8, 9, 31)))  # 03:31 Chicago the next day: the slot is due
    assert scheduler.n == 1


def test_a_missed_slot_is_caught_up_once_the_schedule_has_a_start(seeded_db, scheduler):
    keeper = _keeper(seeded_db)
    asyncio.run(keeper.tick(now=utc(2026, 12, 7, 22, 56)))  # sets the start
    asyncio.run(keeper.tick(now=utc(2026, 12, 9, 16, 0)))  # the app was off through two slots: one catch-up copy
    assert scheduler.n == 1


def test_the_schedule_run_by_real_copies_waits_fails_and_retries(seeded_db, monkeypatch, tmp_path):
    good, blocker = tmp_path / "copies", tmp_path / "a-file"
    blocker.write_text("not a folder")
    monkeypatch.setattr(backups, "DEFAULT_DIR", blocker / "copies")  # cannot be written to, for now
    keeper = _keeper(seeded_db)
    t0 = utc(2026, 12, 8, 9, 31)  # 03:31 Chicago: the first slot after the start
    asyncio.run(keeper.tick(now=utc(2026, 12, 7, 22, 56)))  # the start: nothing yet
    asyncio.run(keeper.tick(now=t0))  # due, but the folder cannot be written to
    with seeded_db.tx(write=False) as c:
        assert backups.status(c)["ok"] is False
        first_failure = backups.status(c)["at"]
    asyncio.run(keeper.tick(now=t0 + timedelta(minutes=30)))  # backed off: no new attempt
    with seeded_db.tx(write=False) as c:
        assert backups.status(c)["at"] == first_failure
    monkeypatch.setattr(backups, "DEFAULT_DIR", good)  # the folder is fixed
    asyncio.run(keeper.tick(now=t0 + timedelta(minutes=61)))  # retried after the hour and copied
    assert len(backups.list_copies(good)) == 1
    asyncio.run(keeper.tick(now=t0 + timedelta(minutes=62)))  # the copy counts: no second copy today
    assert len(backups.list_copies(good)) == 1


def _set_setting(db, key, value):
    import json
    with db.tx() as c:
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES (?, ?)", (key, json.dumps(value)))


def test_switching_the_schedule_off_forgets_the_start(seeded_db, monkeypatch, tmp_path):
    monkeypatch.setattr(backups, "DEFAULT_DIR", tmp_path / "copies")
    keeper = _keeper(seeded_db)
    asyncio.run(keeper.tick(now=utc(2026, 12, 7, 22, 56)))  # Daily: the start is set
    with seeded_db.tx(write=False) as c:
        assert backups.repo.meta_get(c, backups.SINCE_KEY) is not None
    _set_setting(seeded_db, "backupEvery", "Off")
    asyncio.run(keeper.tick(now=utc(2026, 12, 7, 23, 0)))
    with seeded_db.tx(write=False) as c:
        assert backups.repo.meta_get(c, backups.SINCE_KEY) is None
    _set_setting(seeded_db, "backupEvery", "Daily")
    asyncio.run(keeper.tick(now=utc(2026, 12, 8, 9, 31)))  # on again: the start is now, so no copy yet
    assert backups.list_copies(tmp_path / "copies") == []
