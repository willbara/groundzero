#!/usr/bin/env python3
"""Add the feeds listed in config/feeds-example.tsv to a running Groundzero, through its API. Feeds already there
(same URL) are left alone, so it is safe to run again. A missing folder is created (OPML import does that).

  uv run python scripts/add_feeds.py [--base http://127.0.0.1:8000] [--file config/feeds-example.tsv]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from xml.sax.saxutils import quoteattr

import httpx

ROOT = Path(__file__).resolve().parents[1]
FIELDS = ("folder", "name", "type", "country", "ft", "sel", "paywall", "url")


def read(path: Path) -> list[dict]:
    rows = [ln.split("\t") for ln in path.read_text().splitlines() if ln.strip() and not ln.startswith("#")]
    bad = [r for r in rows if len(r) != len(FIELDS)]
    if bad:
        sys.exit(f"{path}: expected {len(FIELDS)} tab-separated fields: {bad[0]}")
    return [dict(zip(FIELDS, r, strict=True)) for r in rows]


def opml(rows: list[dict]) -> str:
    folders: dict[str, list[dict]] = {}
    for r in rows:
        folders.setdefault(r["folder"], []).append(r)
    body = "".join(
        f"<outline text={quoteattr(name)}>"
        + "".join(f"<outline text={quoteattr(r['name'])} xmlUrl={quoteattr(r['url'])}/>" for r in fs)
        + "</outline>" for name, fs in folders.items())
    return f'<?xml version="1.0"?><opml version="2.0"><body>{body}</body></opml>'


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--base", default="http://127.0.0.1:8000")
    ap.add_argument("--file", type=Path, default=ROOT / "config" / "feeds-example.tsv")
    args = ap.parse_args()
    rows = {r["url"]: r for r in read(args.file)}
    with httpx.Client(base_url=args.base, timeout=60) as http:
        res = http.post("/api/opml", content=opml(list(rows.values())).encode(), headers={"Content-Type": "text/xml"})
        res.raise_for_status()
        out = res.json()
        have = {f["id"]: f for f in http.get("/api/state").raise_for_status().json()["feeds"]}
        for fid in out["feeds"]:  # only the ones just added: later edits made in the app are kept
            r = rows[have[fid]["url"]]
            http.patch(f"/api/feeds/{fid}", json={"type": r["type"], "country": r["country"],
                                                  "cfg": {k: r[k] for k in ("ft", "sel", "paywall")}}).raise_for_status()
    print(f"added {out['added']} · already there {out['skipped']} · invalid {out['invalid']}"
          + (f" · new folders: {', '.join(out['new_folders'])}" if out["new_folders"] else ""))


if __name__ == "__main__":
    main()
