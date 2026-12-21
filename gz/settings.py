"""User-editable, non-secret settings. Stored as JSON in the `settings` table."""
from __future__ import annotations

import re
import sqlite3
from collections.abc import Mapping
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import repo
from .config import IngestCfg

# The defaults unless a real service needs otherwise. web/js/state.js holds the same list,
# which "Reset settings" saves; a test keeps the two equal.
DEFAULTS: dict[str, Any] = {
    "theme": "dark", "clock": "24h", "displayTz": "",  # "" follows [time] display_tz in config/gz.toml
    "hue": 32, "sat": 92, "glow": 1,
    "readerSize": "standard", "uiScale": 100, "readFont": "serif", "readLeading": "standard",
    "readWidth": "standard", "paraGap": "standard", "listDensity": "comfortable",
    "uiFont": "sans", "headFont": "serif",
    "provider": "local", "trunc": 1500,  # provider: "api_server" is the server in [chat_api] (gz/llm/api.py)
    "apiTokens": 500_000,  # a run using the API server reads no further story past this many tokens; 0 is no limit
    "minSources": 5,  # independent outlets before a group of articles is listed as a story
    "ovTop": 10,  # stories Overview lists in each category
    "ovRank": "trending",  # how Overview orders them (web/js/render/overview.js, OV_RANKS)
    "storyStaleAfter": 72,  # hours since a story's last article before Trending starts to fade it (overview.js)
    "digestSort": "outlets",  # how the Daily digest orders each folder's stories (web/js/render/digest.js, SORTS)
    "coverageSort": "outlets", "coverageMinSources": 0, "coverageSources": {},
    "developerTools": False,
    "cutoff": 5, "cap": 10, "v": 2, "gate": "normalized", "showDropped": True,
    "summaryStyle": "written",  # how the Summary card reads: the model's checked sentences, or the lines they shorten
    "window": 72, "keepSaved": True, "deleteAfter": 0, "furnitureDays": 14, "sim": 0.922, "embedder": "multilingual-e5-small", "sanity": True,
    "reader": "Built-in", "readerUrl": "", "fulltext": "own", "schedule": "Hourly",
    "extractEvery": "Every 3 hours",  # whole runs, model work included; fetches between them (scheduler.py)
    # Fetching limits: 0 keeps what config/gz.toml (or the environment) says, see ingest_cfg.
    "fetchTimeout": 0, "fetchTotal": 0, "fetchPerHost": 0, "fetchGap": 0, "fetchPages": 0, "fetchImages": 0,
    "headlineImages": True, "staleAfter": 48,
    "folderTones": {}, "folderRules": {}, "mute": [],
    # Settings → Filters & alerts (web/js/alerts.js): stories muted one by one, and whether muted stories fold into
    # one line or are hidden; words to be alerted to, from how many outlets, and stories followed
    "muteStories": [], "muteMode": "fold", "alerts": [], "alertMin": 3, "alertDesktop": False, "follow": [],
    "chatServer": "always",  # Settings → Model: "runs" stops the chat server between runs (gz/keeper.py)
    # Settings → Data → Backups (gz/backups.py). "" for the folder means data/backups inside the repo.
    "backupEvery": "Daily", "backupAt": "03:30", "backupKeep": 7, "backupDir": "",
    "folderOrder": [],  # folder ids in the order they were dragged into; any not listed follow, A to Z
    "mySources": [],  # feeds you read; Blindspots lists what they missed
    "sideCollapsed": False, "syncRead": True, "syncStars": True,
}
CHOICES = {
    "theme": {"dark", "light", "system"},
    "readerSize": {"small", "standard", "large"},
    "readFont": {"sans", "serif", "mono"},
    "readLeading": {"tight", "standard", "airy"},
    "readWidth": {"narrow", "standard", "wide"},
    "paraGap": {"compact", "standard", "roomy"},
    "listDensity": {"comfortable", "compact"},
    "uiFont": {"sans", "system", "mono"},
    "headFont": {"serif", "sans", "mono"},
    "clock": {"24h", "12h"},
    "provider": {"local", "api_server", "off"},
    "apiTokens": {0, 100_000, 250_000, 500_000, 1_000_000, 2_000_000},
    "gate": {"normalized", "strict"},
    "summaryStyle": {"written", "lines"},
    "schedule": {"Every 30 min", "Hourly", "Every 3 hours"},
    "extractEvery": {"Every fetch", "Hourly", "Every 3 hours", "Every 6 hours", "Twice a day"},
    "fulltext": {"reader", "own", "feed"},
    "window": {48, 72},
    "ovTop": {5, 10, 15, 20},
    "ovRank": {"trending", "covered", "rising", "newest"},
    "storyStaleAfter": {24, 48, 72, 168},  # hours
    "digestSort": {"outlets", "fewest", "newest", "oldest", "updated"},
    "coverageSort": {"outlets", "newest", "gaps"},
    "coverageMinSources": {0, *range(2, 11)},  # 0 follows the app's minimum
    "deleteAfter": {0, 14, 30, 90},  # days, for articles and run history; 0 keeps everything
    "furnitureDays": {7, 14, 30, 90},  # how far back the check for page furniture saved as article text compares
    "fetchTimeout": {0, 10, 20, 30, 60},  # seconds
    "fetchTotal": {0, 4, 8, 16},
    "fetchPerHost": {0, 1, 2, 4},
    "fetchGap": {0, 1, 2, 5, 10},  # seconds; the page never offers less than 1, which stays polite to a site
    "fetchPages": {0, 100, 300, 600, 1200},
    "fetchImages": {0, 100, 300, 600, 1200},
    "staleAfter": {24, 48, 168, 336},  # hours without a new item
    "muteMode": {"fold", "hide"},
    "chatServer": {"always", "runs"},
    "backupEvery": {"Off", "Daily", "Weekly"},
    "alertMin": {2, 3, 5, 8},  # independent outlets a matching story needs before it alerts
}
# which [ingest] value each fetching limit stands in for
INGEST = {"fetchTimeout": "timeout_s", "fetchTotal": "total_concurrency", "fetchPerHost": "per_host_concurrency",
          "fetchGap": "fulltext_rate_per_host_s", "fetchPages": "fulltext_max_per_run",
          "fetchImages": "images_max_per_run"}
# Bounds, with an optional step measured from the lower bound.
RANGES = {"minSources": (2, 10), "cutoff": (2, 8), "cap": (1, 30), "sim": (0.5, 0.99), "trunc": (100, 8000), "glow": (0, 2),
          "hue": (0, 360), "sat": (0, 100), "uiScale": (90, 120, 5),
          "backupKeep": (1, 365)}  # copies kept, a whole number; the oldest go first
WHOLE = {"backupKeep"}
# Removed settings: the first API-key option (which never called an API), ntfy notifications, the film grain, and "perFolder" (folders are now always grouped apart). A page loaded before
# they went still sends them when it saves, and refusing them would lose that save, so they are ignored. A key itself ("apiKey") is refused: it must not seem to be stored.
RETIRED = {"apiProvider", "apiBase", "apiModel", "perFolder", "ntfy", "ntfyChanges", "grain"}


class SettingsError(ValueError):
    pass


_HHMM = re.compile(r"([01]\d|2[0-3]):[0-5]\d")


def _zone(v: str) -> str:
    """"" (follow config) or an IANA time zone name the system knows."""
    if v == "":
        return v
    try:
        ZoneInfo(v)
    except (ZoneInfoNotFoundError, ValueError) as e:
        raise SettingsError(f"displayTz: unknown time zone {v!r}") from e
    return v


def _typed(k: str, v: Any) -> Any:
    d = DEFAULTS[k]
    if isinstance(d, bool):
        if not isinstance(v, bool):
            raise SettingsError(f"{k}: expected true/false")
        return v
    if isinstance(d, (int, float)):
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            raise SettingsError(f"{k}: expected a number")
        lo, hi, *steps = RANGES.get(k, (float("-inf"), float("inf")))
        if not lo <= v <= hi:
            raise SettingsError(f"{k}: {v} outside {lo}–{hi}")
        if k in WHOLE and v != int(v):
            raise SettingsError(f"{k}: expected a whole number")
        if steps and (v - lo) % steps[0]:
            raise SettingsError(f"{k}: must be in steps of {steps[0]} from {lo}")
        return v
    if isinstance(d, str):
        if not isinstance(v, str) or len(v) > 500:
            raise SettingsError(f"{k}: expected a short string")
        if k == "displayTz":
            return _zone(v)
        if k == "backupAt" and not _HHMM.fullmatch(v):
            raise SettingsError("backupAt: expected a time as HH:MM, 24-hour")
        return v
    if isinstance(d, list):
        if not isinstance(v, list) or not all(isinstance(x, str) and len(x) <= 100 for x in v) or len(v) > 200:
            raise SettingsError(f"{k}: expected a list of short strings")
        return v
    if isinstance(d, dict):
        if not isinstance(v, dict):
            raise SettingsError(f"{k}: expected an object")
        if k == "coverageSources":
            if any(not isinstance(folder, str) or not isinstance(feeds, list) or
                   any(not isinstance(feed, str) or not feed for feed in feeds) for folder, feeds in v.items()):
                raise SettingsError(f"{k}: expected feed IDs by folder")
            return {folder: list(dict.fromkeys(feeds)) for folder, feeds in v.items() if feeds}
        return v
    raise SettingsError(k)


def validate(values: dict[str, Any]) -> dict[str, Any]:
    out = {}
    for k, v in values.items():
        if k in RETIRED:
            continue
        if k not in DEFAULTS:
            raise SettingsError(f"unknown setting: {k}")
        v = _typed(k, v)
        if k in CHOICES and v not in CHOICES[k]:
            raise SettingsError(f"{k}: must be one of {sorted(CHOICES[k], key=str)}")
        out[k] = v
    return out


def zone(values: Mapping[str, Any], config_zone: str) -> str:
    """The display time zone: the one chosen in Settings → Appearance, else the one in config/gz.toml."""
    return values.get("displayTz") or config_zone


def ingest_cfg(base: IngestCfg, values: Mapping[str, Any]) -> IngestCfg:
    """The [ingest] config with the limits chosen in Settings in place of its own."""
    return base.model_copy(update={field: values[k] for k, field in INGEST.items() if values.get(k)})


def load(c: sqlite3.Connection) -> dict[str, Any]:
    s = {**DEFAULTS, **{k: v for k, v in repo.settings_get(c).items() if k in DEFAULTS}}
    if s["provider"] == "api":  # saved by the removed option; the local server did the work then too
        s["provider"] = "local"
    return s


def save(c: sqlite3.Connection, values: dict[str, Any]) -> dict[str, Any]:
    checked = validate(values)
    if checked.get("fulltext") == "feed" and repo.settings_get(c).get("fulltext") != "feed":
        c.execute("UPDATE feeds SET etag=NULL, last_modified=NULL")
    repo.settings_put(c, checked)
    return load(c)
