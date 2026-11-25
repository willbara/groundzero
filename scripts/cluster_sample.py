"""Judge grouping precision on a collection too big to label in full: every story of 4+ and a random sample of
the smaller ones. Labels are made blind: `draw` pools the chosen stories' articles in shuffled order.

    uv run python scripts/cluster_sample.py draw SAMPLE.json PREDICTED.json --db data/X.db --sheet SHEET.txt --seed N
    uv run python scripts/cluster_sample.py score SAMPLE.json LABELS.json

PREDICTED.json is {story: [article ids]}. `draw` keeps the chosen stories in SAMPLE.json: don't open it before
labelling. LABELS.json has the same "stories" / "umbrellas" / "roundups" / "unsure" keys as gold-*.json.
Precision and grab-bags only: a sample of predicted stories says nothing about recall.
"""
from __future__ import annotations

import argparse
import html
import json
import random
import re
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]

from cluster_gold import Gold, score  # noqa: E402

BIG = 4            # every story at least this large is judged
SMALL_SAMPLE = 60  # of the stories of 2 to BIG-1
SEED = 20261125
LEAD = 220         # characters of the text shown under each headline


def draw(predicted: dict[str, list[int]], seed: int = SEED, n: int = SMALL_SAMPLE) -> dict:
    big = sorted(s for s, m in predicted.items() if len(m) >= BIG)
    small = sorted(s for s, m in predicted.items() if 2 <= len(m) < BIG)
    picked = random.Random(seed).sample(small, min(n, len(small)))
    return {"seed": seed, "small_stories": len(small), "small_articles": sum(len(predicted[s]) for s in small),
            "big": {s: predicted[s] for s in big}, "sample": {s: predicted[s] for s in sorted(picked)}}


def estimate(sample: dict, labels: dict, boots: int = 10_000) -> dict:
    """B-cubed precision over all stories of 2+: the large ones exactly, the rest from the sampled ones."""
    chosen = {**sample["big"], **sample["sample"]}
    gold = Gold(labels, sorted(a for m in chosen.values() for a in m))

    def totals(members: list[int]) -> tuple[float, int]:
        """Sum and count of per-article precision in one predicted story (unsure articles are not scored)."""
        kept = [a for a in members if a in gold.story]
        if not kept:
            return 0.0, 0
        judged = [[r for b in kept if (r := gold.relation(a, b)) is not None] for a in kept]
        return sum(sum(j) / len(j) for j in judged), len(kept)

    big = [totals(m) for m in sample["big"].values()]
    small = [totals(m) for m in sample["sample"].values()]
    big_sum, big_n = map(sum, zip(*big, strict=True)) if big else (0.0, 0)
    # unsure articles shrink the small stratum in proportion
    kept_share = sum(n for _, n in small) / max(1, sum(len(m) for m in sample["sample"].values()))
    small_n = sample["small_articles"] * kept_share

    def overall(rows: list[tuple[float, int]]) -> tuple[float, float]:
        mean = sum(s for s, _ in rows) / max(1, sum(n for _, n in rows))
        return (big_sum + mean * small_n) / (big_n + small_n), mean

    precision, small_precision = overall(small)
    rng = random.Random(sample["seed"])
    spread = sorted(overall([rng.choice(small) for _ in small])[0] for _ in range(boots))
    mixed = score(gold, {a: s for s, m in chosen.items() for a in m})["grab_bags"]
    return {"precision": precision, "low": spread[int(0.025 * boots)], "high": spread[int(0.975 * boots)],
            "big_precision": big_sum / max(1, big_n), "small_precision": small_precision, "grab_bags": mixed,
            "unsure": len(gold.unsure), "judged": len(gold.story) + len(gold.unsure)}


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("draw")
    d.add_argument("sample")
    d.add_argument("predicted")
    d.add_argument("--db", required=True)
    d.add_argument("--sheet", required=True)
    d.add_argument("--seed", type=int, default=SEED, help="choose and record it before drawing")
    s = sub.add_parser("score")
    s.add_argument("sample")
    s.add_argument("labels")
    args = ap.parse_args()
    if args.cmd == "score":
        sample = json.loads(Path(args.sample).read_text())
        r = estimate(sample, json.loads(Path(args.labels).read_text()))
        print(f"{r['judged']} articles judged, {r['unsure']} unsure")
        print(f"precision {r['precision']:.3f} (95% interval {r['low']:.3f} to {r['high']:.3f}) · stories of {BIG}+ "
              f"{r['big_precision']:.3f} (all {len(sample['big'])}) · smaller {r['small_precision']:.3f} "
              f"({len(sample['sample'])} of {sample['small_stories']})")
        print(f"grab-bags among the stories of {BIG}+: {len(r['grab_bags'])} {r['grab_bags']}")
        return
    if Path(args.sample).exists():
        raise SystemExit(f"{args.sample} exists: a sample is drawn once")
    out = draw(json.loads(Path(args.predicted).read_text()), args.seed)
    Path(args.sample).write_text(json.dumps(out) + "\n")
    ids = sorted(a for m in {**out["big"], **out["sample"]}.values() for a in m)
    random.Random(out["seed"] + 1).shuffle(ids)
    c = sqlite3.connect(f"file:{(ROOT / args.db).resolve()}?mode=ro", uri=True)
    lines = []
    for i in ids:
        title, text = c.execute("SELECT title, text FROM articles WHERE id=?", (i,)).fetchone()
        lead = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", text or "")).split())[:LEAD]
        lines.append(f"{i}\t{' '.join(title.split())}\n\t{lead}")
    Path(args.sheet).write_text("\n".join(lines) + "\n")
    print(f"{len(out['big'])} stories of {BIG}+ and {len(out['sample'])} of {out['small_stories']} smaller ones · "
          f"{len(ids)} articles on the sheet")


if __name__ == "__main__":
    main()
