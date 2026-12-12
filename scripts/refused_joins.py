"""Sample and score the joins the grouping refused for the time gap.

    uv run python scripts/refused_joins.py sample --db COPY.db --out tests/golden/cluster/refused-joins.json
    uv run python scripts/refused_joins.py sheet tests/golden/cluster/refused-joins.json > sheet.md
    uv run python scripts/refused_joins.py score tests/golden/cluster/refused-joins.json

`sample` reads a copy of the inbox (never the live file; opened read-only) and draws refused joins stratified by
gap band, with the article and the story as it stood when the join was refused. The tracked JSON keeps outlets and
title fingerprints only; the headlines and leads go to a local, untracked file beside it (<name>-text.json), so the
labels do not depend on the inbox keeping those articles and the repo holds no outlet's words. `sheet` reads that
local file and prints the items without the gap or the score, for blind labelling. `score` reads the `label` of each item ("same", "different" or "unsure") and scores join rules by gap
band and score bar, on the tuning half (A) and the held-out half (B).
"""
from __future__ import annotations

import argparse
import json
import random
import sqlite3
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from golden_text import fingerprint  # noqa: E402

CUTOFF = "2026-12-02T06:00:00Z"  # Never read articles first seen at or after this before the final test
BANDS = [(36, 48), (48, 60), (60, 72)]


def _lead(r: sqlite3.Row, n: int) -> str:
    t = " ".join((r["text"] or r["summary"] or "").split())
    return t[:n] + ("…" if len(t) > n else "")


def sample(db: str, n: int, seed: int) -> dict:
    c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    c.row_factory = sqlite3.Row
    ev = []
    for r in c.execute("SELECT story_id, detail, at FROM story_events WHERE kind='refused_join' ORDER BY id"):
        d = json.loads(r["detail"])
        if not d["why"].endswith(" h apart"):
            continue
        g = int(d["why"].split()[0])
        band = next((b for b in BANDS if b[0] <= g < b[1]), None)
        if band:
            ev.append({**d, "gap_h": g, "band": f"{band[0]}-{band[1]}", "at": r["at"]})
    by = {f"{a}-{b}": [e for e in ev if e["band"] == f"{a}-{b}"] for a, b in BANDS}
    rng = random.Random(seed)
    picked = []
    for es in by.values():  # proportional to the band's share, at least one each
        k = max(1, round(n * len(es) / len(ev)))
        picked += rng.sample(es, min(k, len(es)))
    rng.shuffle(picked)
    picked = picked[:n]
    art_q = ("SELECT a.*, f.name outlet FROM articles a JOIN feeds f ON f.id=a.feed_id WHERE a.id=? AND a.first_seen_at < ?")
    items = []
    for e in picked:
        a = c.execute(art_q, (e["article"], CUTOFF)).fetchone()
        if a is None:
            continue
        # the story as it stood at the refusal: members seen before it, nearest in time to the article first
        mem = c.execute("SELECT a.*, f.name outlet FROM story_articles sa JOIN articles a ON a.id=sa.article_id "
                        "JOIN feeds f ON f.id=a.feed_id WHERE sa.story_id=? AND a.first_seen_at <= ? "
                        "AND a.first_seen_at < ? ORDER BY a.published_at", (e["story"], e["at"], CUTOFF)).fetchall()
        if not mem:
            continue
        near = sorted(mem, key=lambda m: abs(_ts(m["published_at"]) - _ts(a["published_at"])))[:6]
        items.append({
            "n": len(items) + 1, "half": "AB"[len(items) % 2], "article": e["article"], "story": e["story"],
            "gap_h": e["gap_h"], "band": e["band"], "sim": e["sim"], "refused_at": e["at"],
            "a": {"outlet": a["outlet"], "title": a["title"], "lead": _lead(a, 400)},
            "story_size": len(mem),
            "s": [{"outlet": m["outlet"], "title": m["title"], "lead": _lead(m, 250) if k < 2 else ""}
                  for k, m in enumerate(near)],
            "label": None, "reason": "",
        })
    return {"seed": seed, "source": Path(db).name, "population": len(ev), "bands": {b: len(v) for b, v in by.items()},
            "cutoff": CUTOFF, "items": items}


def split_text(doc: dict) -> tuple[dict, dict]:
    """The document to track (outlets and title fingerprints) and the text to keep local, keyed by item number."""
    text, items = {}, []
    for it in doc["items"]:
        text[str(it["n"])] = {"a": it["a"], "s": it["s"]}
        items.append({**it, "a": {"outlet": it["a"]["outlet"], "title_hash": fingerprint(it["a"]["title"])},
                      "s": [{"outlet": m["outlet"], "title_hash": fingerprint(m["title"])} for m in it["s"]]})
    return {**doc, "items": items}, text


def text_path(file: str) -> Path:
    return Path(file).with_name(Path(file).stem + "-text.json")


def _ts(iso: str) -> float:
    from datetime import datetime
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp()


def sheet(doc: dict) -> str:
    out = ["Same ongoing story (rule 14: the whole ongoing story)? Gap and score hidden.\n"]
    for it in doc["items"]:
        out.append(f"## {it['n']}\nARTICLE · {it['a']['outlet']} · {it['a']['title']}\n  {it['a']['lead']}\n"
                   f"STORY ({it['story_size']} articles), nearest members:")
        out += [f"  - {m['outlet']} · {m['title']}" + (f"\n    {m['lead']}" if m["lead"] else "") for m in it["s"]]
        out.append("")
    return "\n".join(out)


def score(doc: dict) -> str:
    items = [it for it in doc["items"] if it["label"]]
    lab = Counter(it["label"] for it in items)
    out = [f"labelled {len(items)} of {len(doc['items'])}: {dict(lab)}", ""]
    out.append("by band (all halves): same / different / unsure")
    for a, b in BANDS:
        band = [it for it in items if it["band"] == f"{a}-{b}"]
        c = Counter(it["label"] for it in band)
        out.append(f"  {a}-{b} h: {c['same']} / {c['different']} / {c['unsure']}  (n={len(band)})")
    out.append("")
    out.append("rule = join when gap < H and score >= bar; new joins: right% / wrong% (n) per half")
    for hi in (48, 60, 72):
        for bar in (0.922, 0.93, 0.94, 0.95, 0.96):
            row = []
            for half in "AB":
                j = [it for it in items if it["half"] == half and it["gap_h"] < hi and it["sim"] >= bar]
                c = Counter(it["label"] for it in j)
                row.append(f"{half}: {100 * c['same'] / len(j):5.1f}% / {100 * c['different'] / len(j):4.1f}% ({len(j):2d})"
                           if j else f"{half}:   n/a")
            out.append(f"  <{hi} h, >= {bar:.3f}   " + "   ".join(row))
    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sample")
    s.add_argument("--db", required=True)
    s.add_argument("--out", required=True)
    s.add_argument("--n", type=int, default=100)
    s.add_argument("--seed", type=int, default=20261201)
    for name in ("sheet", "score"):
        sub.add_parser(name).add_argument("file")
    a = ap.parse_args()
    if a.cmd == "sample":
        doc = sample(a.db, a.n, a.seed)
        doc, text = split_text(doc)
        with open(a.out, "w") as f:
            json.dump(doc, f, indent=1, ensure_ascii=False)
        with open(text_path(a.out), "w") as f:
            json.dump(text, f, indent=1, ensure_ascii=False)
        print(f"{len(doc['items'])} items from {doc['population']} gap refusals {doc['bands']} → {a.out}")
        return 0
    doc = json.load(open(a.file))
    if a.cmd == "sheet":
        if not text_path(a.file).exists():
            raise SystemExit(f"{text_path(a.file)} is local-only text and is not here; run `sample` to make one")
        text = json.load(open(text_path(a.file)))
        doc = {**doc, "items": [{**it, **text[str(it["n"])]} for it in doc["items"]]}
    print(sheet(doc) if a.cmd == "sheet" else score(doc))
    return 0


if __name__ == "__main__":
    sys.exit(main())
