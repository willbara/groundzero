"""User-editable, non-secret settings (the demo's `S`). Stored as JSON in the `settings` table."""
from __future__ import annotations

import sqlite3
from typing import Any

from . import repo

# The demo's DEFAULTS (minus its API-key option, which isn't built) unless a real service needs otherwise. web/js/state.js holds the same list,
# which "Reset settings" saves; a test keeps the two equal.
DEFAULTS: dict[str, Any] = {
    "theme": "dark", "clock": "24h", "hue": 32, "sat": 92, "grain": 0.08, "glow": 1,
    "provider": "local", "ollamaUrl": "http://example.lan:11434", "model": "qwen3:4b", "numCtx": 2048, "trunc": 1000,
    "minSources": 5,  # independent outlets before a group of articles is listed as a story
    "ovTop": 10,  # stories Overview lists in each category
    "cutoff": 5, "cap": 10, "v": 2, "gate": "normalized", "showDropped": True,
    "window": 72, "keepSaved": True, "deleteAfter": 0, "furnitureDays": 14, "sim": 0.922, "embedder": "multilingual-e5-small", "sanity": True,
    "reader": "Built-in", "readerUrl": "", "fulltext": "own", "schedule": "Hourly",
    "ntfy": "",  # off: topics on a public server such as ntfy.sh can be read by anyone who knows the name
    "folderTones": {}, "folderRules": {}, "mute": [],
    "mySources": [],  # feeds you read; Blindspots lists what they missed
    "sideCollapsed": False, "syncRead": True, "syncStars": True, "ntfyChanges": True,
}
CHOICES = {
    "theme": {"dark", "light", "system"},
    "clock": {"24h", "12h"},
    "provider": {"local", "off"},
    "gate": {"normalized", "strict"},
    "schedule": {"Every 30 min", "Hourly", "Every 3 hours"},
    "fulltext": {"reader", "own", "feed"},
    "window": {48, 72},
    "ovTop": {5, 10, 15, 20},
    "deleteAfter": {0, 14, 30, 90},  # days, for articles and run history; 0 keeps everything
    "furnitureDays": {7, 14, 30, 90},  # how far back the check for page furniture saved as article text compares
}
RANGES = {"minSources": (2, 10), "cutoff": (2, 8), "cap": (1, 30), "sim": (0.5, 0.99), "trunc": (100, 8000), "grain": (0, 1), "glow": (0, 2),
          "hue": (0, 360), "sat": (0, 100)}
# Removed settings: the API-key option, and "perFolder" (folders are now always grouped apart). A page loaded before
# they went still sends them when it saves, and refusing them would lose that save, so they are ignored. A key itself ("apiKey") is refused: it must not seem to be stored.
RETIRED = {"apiProvider", "apiBase", "apiModel", "perFolder"}


class SettingsError(ValueError):
    pass


def _typed(k: str, v: Any) -> Any:
    d = DEFAULTS[k]
    if isinstance(d, bool):
        if not isinstance(v, bool):
            raise SettingsError(f"{k}: expected true/false")
        return v
    if isinstance(d, (int, float)):
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            raise SettingsError(f"{k}: expected a number")
        lo, hi = RANGES.get(k, (float("-inf"), float("inf")))
        if not lo <= v <= hi:
            raise SettingsError(f"{k}: {v} outside {lo}–{hi}")
        return v
    if isinstance(d, str):
        if not isinstance(v, str) or len(v) > 500:
            raise SettingsError(f"{k}: expected a short string")
        return v
    if isinstance(d, list):
        if not isinstance(v, list) or not all(isinstance(x, str) and len(x) <= 100 for x in v) or len(v) > 200:
            raise SettingsError(f"{k}: expected a list of short strings")
        return v
    if isinstance(d, dict):
        if not isinstance(v, dict):
            raise SettingsError(f"{k}: expected an object")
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


def load(c: sqlite3.Connection) -> dict[str, Any]:
    s = {**DEFAULTS, **{k: v for k, v in repo.settings_get(c).items() if k in DEFAULTS}}
    if s["provider"] == "api":  # saved by the removed option; the local server did the work then too
        s["provider"] = "local"
    return s


def save(c: sqlite3.Connection, values: dict[str, Any]) -> dict[str, Any]:
    repo.settings_put(c, validate(values))
    return load(c)
