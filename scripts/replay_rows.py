"""Replay the model's saved answers through today's support check, one article each (no model call).

    uv run python scripts/replay_rows.py --db COPY.db [--out rows.json]

Reads `model_outputs` and the article text from a copy of the inbox (read-only), rebuilds the proposal rows the way
`extract.StoryExtraction.rows` does, and runs `verify.check_row` on each. Prints the verdicts; `--out` keeps every
row with its quote before (`q0`) and after (`q1`: the sentence, when the check widened it) for closer study. Use it
before and after a change to the check: a rule that changes which rows pass needs its groups rechecked.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from collections import Counter
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from gz.pipeline import extract  # noqa: E402
from gz.pipeline.verify import check_row  # noqa: E402

CUTOFF = "2026-12-02T06:00:00Z"  # : articles first seen from here on are kept for the final test


@dataclass
class _Art:
    id: int
    feed: str
    title: str
    text: str
    at: str


def replay(db: str) -> list[dict]:
    # Filter in SQLite before loading either the article text or its model output.
    query = (
        "SELECT a.id, a.feed_id, a.title, a.text, a.published_at, o.data "
        "FROM model_outputs o JOIN articles a ON a.id=o.article_id "
        "WHERE a.first_seen_at < ? ORDER BY a.id, o.key"
    )
    with closing(sqlite3.connect(f"{Path(db).resolve().as_uri()}?mode=ro", uri=True)) as c:
        c.row_factory = sqlite3.Row
        return _replay(c.execute(query, (CUTOFF,)))


def _replay(articles: sqlite3.Cursor) -> list[dict]:
    out = []
    for a in articles:
        art = _Art(a["id"], a["feed_id"], a["title"], a["text"] or "", a["published_at"])
        for it in json.loads(a["data"]).get("facts", []):
            q = {"o": art.feed, "t": it.get("quote", "")}
            if it["kind"] == "claim":
                r, kind = {"kind": "claim", "t": it["text"], "o": [art.feed], "q": q}, "claim"
            elif it["kind"] == "figure" and not extract._not_a_count(it):
                r, kind = {"kind": "figure", "t": it["value"] or None, "label": it["label"], "o": [art.feed], "q": q,
                           "text": it["text"]}, "fig"
            else:
                r, kind = {"kind": "unique", "t": it["text"], "o": [art.feed], "q": q}, "unique"
            if not r["t"]:
                continue
            q0 = q["t"]
            verdict, info = check_row(r, kind, [art])
            out.append({"article": art.id, "kind": kind, "t": r["t"], "label": it.get("label", ""), "q0": q0,
                        "q1": r["q"]["t"], "verdict": verdict, "info": info})
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", required=True)
    ap.add_argument("--out")
    a = ap.parse_args()
    rows = replay(a.db)
    print(f"{len(rows)} rows:", dict(Counter(f"{r['verdict']}" + (f" ({r['info']['why']})" if r["info"].get("why") else "")
                                             for r in rows)))
    if a.out:
        Path(a.out).write_text(json.dumps(rows, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
