"""Time: UTC everywhere in storage and logic; a display time zone only at the edges.

The demo used bare "HH:MM" strings, which breaks a 48–72 h window and anything crossing midnight.
Here every timestamp is an aware UTC datetime, stored as ISO-8601 text ("2026-11-23T23:15:00Z").
"""
from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

DEFAULT_TZ = "America/Chicago"


def utc_now() -> datetime:
    return datetime.now(UTC)


def to_iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        raise ValueError("naive datetime; Groundzero stores aware UTC only")
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(s: str | None) -> datetime | None:
    if not s:
        return None
    dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def local_hhmm_to_utc(hhmm: str, day: date, tz: str = DEFAULT_TZ) -> datetime:
    """'17:15' on a local calendar day → aware UTC datetime (used to import the demo fixture)."""
    h, m = (int(x) for x in hhmm.split(":"))
    return datetime(day.year, day.month, day.day, h, m, tzinfo=ZoneInfo(tz)).astimezone(UTC)


def fmt_hhmm(dt: datetime, tz: str = DEFAULT_TZ) -> str:
    return dt.astimezone(ZoneInfo(tz)).strftime("%H:%M")


def fmt_clock(dt: datetime, now: datetime, tz: str = DEFAULT_TZ, h12: bool = False) -> str:
    """A time for a reader, as the web UI writes it: 24- or 12-hour, with the day when it isn't now's day."""
    loc, today = dt.astimezone(ZoneInfo(tz)), now.astimezone(ZoneInfo(tz)).date()
    t = f"{loc.hour % 12 or 12}:{loc:%M} {'AM' if loc.hour < 12 else 'PM'}" if h12 else f"{loc:%H:%M}"
    ago = abs((today - loc.date()).days)
    return t if ago == 0 else f"{loc:%a} {t}" if ago < 7 else f"{loc:%b} {loc.day} {t}"


def local_day_start(dt: datetime, tz: str = DEFAULT_TZ) -> datetime:
    """UTC instant of local midnight on dt's local day."""
    loc = dt.astimezone(ZoneInfo(tz))
    return datetime(loc.year, loc.month, loc.day, tzinfo=ZoneInfo(tz)).astimezone(UTC)


def minutes_since(dt: datetime, origin: datetime) -> float:
    return (dt - origin) / timedelta(minutes=1)


def long_date(dt: datetime, tz: str = DEFAULT_TZ) -> str:
    """'Monday 23 November 2026' in the display zone."""
    loc = dt.astimezone(ZoneInfo(tz))
    return f"{loc.strftime('%A')} {loc.day} {loc.strftime('%B %Y')}"


def tz_abbrev(dt: datetime, tz: str = DEFAULT_TZ) -> str:
    return dt.astimezone(ZoneInfo(tz)).tzname() or tz
