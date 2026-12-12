"""Logging: plain text to the console, JSON lines to data/logs/gz.log (rotated) when enabled."""
from __future__ import annotations

import json
import logging
import logging.handlers
from datetime import UTC, datetime
from pathlib import Path


class JsonFormatter(logging.Formatter):
    def format(self, r: logging.LogRecord) -> str:
        d = {"ts": datetime.fromtimestamp(r.created, UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")[:-4] + "Z",
             "level": r.levelname.lower(), "logger": r.name, "msg": r.getMessage()}
        for k in ("run_id", "stage", "feed", "story"):
            if hasattr(r, k):
                d[k] = getattr(r, k)
        if r.exc_info:
            d["exc"] = self.formatException(r.exc_info)
        return json.dumps(d, ensure_ascii=False)


def setup(level: str = "info", json_file: Path | None = None) -> None:
    root = logging.getLogger()
    root.setLevel(level.upper())
    for h in list(root.handlers):
        root.removeHandler(h)
    console = logging.StreamHandler()
    console.setFormatter(logging.Formatter("%(asctime)s %(levelname)-5s %(name)s: %(message)s", "%H:%M:%S"))
    root.addHandler(console)
    if json_file:
        attach_file(json_file)


def attach_file(path: Path, level: str = "info") -> None:
    """Add the JSON file to a server that uvicorn started itself (scripts/dev.sh), where `setup` never ran: the app's
    own messages and uvicorn's, not each request. Once only."""
    root = logging.getLogger()
    if any(getattr(h, "baseFilename", None) == str(path) for h in root.handlers):
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    fh = logging.handlers.RotatingFileHandler(path, maxBytes=5_000_000, backupCount=5, encoding="utf-8")
    fh.setFormatter(JsonFormatter())
    root.addHandler(fh)
    for noisy in ("httpx", "httpcore"):   # one line per health check and model call would bury everything else
        logging.getLogger(noisy).setLevel(logging.WARNING)
    if root.level == logging.NOTSET or root.level > logging.getLevelName(level.upper()):
        root.setLevel(level.upper())
    uv = logging.getLogger("uvicorn")
    if not uv.propagate:   # uvicorn's own configuration keeps its messages out of the root logger (access lines have their own)
        uv.addHandler(fh)
