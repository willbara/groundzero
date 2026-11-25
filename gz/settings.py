"""User-editable, non-secret settings (the demo's `S`). Stored as JSON in the `settings` table.

Secrets never live here: the API key is written to config/secrets.toml (gitignored, mode 600) and the
API only ever reports `api_key_set: bool`.
"""
from __future__ import annotations

import os
import sqlite3
import tomllib
from pathlib import Path
from typing import Any

from . import repo
from .config import CONFIG_DIR

# The demo's DEFAULTS (minus apiKey) unless a real service needs otherwise. web/js/state.js holds the same list,
# which "Reset settings" saves; a test keeps the two equal.
DEFAULTS: dict[str, Any] = {
    "theme": "dark", "clock": "24h", "hue": 32, "sat": 92, "grain": 0.08, "glow": 1,
    "provider": "local", "ollamaUrl": "http://example.lan:11434", "model": "qwen3:4b", "numCtx": 2048, "trunc": 1000,
    "apiProvider": "Anthropic", "apiBase": "https://api.anthropic.com", "apiModel": "claude-haiku-5-5",
    "cutoff": 3, "cap": 10, "v": 2, "gate": "normalized", "showDropped": True,
    "window": 72, "keepSaved": True, "deleteAfter": 0, "furnitureDays": 14, "sim": 0.922, "embedder": "multilingual-e5-small", "sanity": True, "perFolder": False,
    "reader": "Built-in", "readerUrl": "", "fulltext": "own", "schedule": "Hourly",
    "ntfy": "",  # off: topics on a public server such as ntfy.sh can be read by anyone who knows the name
    "folderTones": {}, "folderRules": {}, "mute": [],
    "sideCollapsed": False, "syncRead": True, "syncStars": True, "ntfyChanges": True,
}
CHOICES = {
    "theme": {"dark", "light", "system"},
    "clock": {"24h", "12h"},
    "provider": {"local", "api", "off"},
    "gate": {"normalized", "strict"},
    "schedule": {"Every 30 min", "Hourly", "Every 3 hours"},
    "fulltext": {"reader", "own", "feed"},
    "window": {48, 72},
    "deleteAfter": {0, 14, 30, 90},  # days, for articles and run history; 0 keeps everything
    "furnitureDays": {7, 14, 30, 90},  # how far back the check for page furniture saved as article text compares
}
RANGES = {"cutoff": (2, 8), "cap": (1, 30), "sim": (0.5, 0.99), "trunc": (100, 8000), "grain": (0, 1), "glow": (0, 2),
          "hue": (0, 360), "sat": (0, 100)}
SECRET_KEYS = {"apiKey"}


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
        if k in SECRET_KEYS or k == "api_key_set":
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
    return s


def save(c: sqlite3.Connection, values: dict[str, Any]) -> dict[str, Any]:
    repo.settings_put(c, validate(values))
    return load(c)


# ── the one secret ──────────────────────────────────────────────────────────

def secrets_path() -> Path:
    return CONFIG_DIR / "secrets.toml"


def api_key_set(cfg) -> bool:
    if cfg.api_key and cfg.api_key.get_secret_value():
        return True
    p = secrets_path()
    if p.exists():
        try:
            return bool(tomllib.loads(p.read_text()).get("api_key"))
        except tomllib.TOMLDecodeError:
            return False
    return False


def write_api_key(key: str) -> None:
    """Store (or clear, with "") the API key in config/secrets.toml, readable only by this user."""
    p = secrets_path()
    data: dict[str, Any] = {}
    if p.exists():
        try:
            data = tomllib.loads(p.read_text())
        except tomllib.TOMLDecodeError:
            data = {}
    if key:
        data["api_key"] = key
    else:
        data.pop("api_key", None)
    lines = [f"{k} = {_toml_str(v)}" for k, v in data.items() if isinstance(v, str)]
    p.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write("# Secrets for Groundzero. Gitignored. Never returned by any endpoint.\n" + "\n".join(lines) + "\n")
    os.chmod(p, 0o600)


def _toml_str(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'
