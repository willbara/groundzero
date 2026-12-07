"""Database copies (gz/backups.py): the folder, the schedule, how a copy is written and checked, how many are kept,
and the zone and backup settings that feed them."""
from __future__ import annotations

import os
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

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
        (dest / (p.name + ".sha256")).write_text("x")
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
    for bad in ({"backupAt": "25:00"}, {"backupAt": "3:30"}, {"backupEvery": "Hourly"}, {"backupKeep": 5}):
        with pytest.raises(settings.SettingsError):
            settings.validate(bad)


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
