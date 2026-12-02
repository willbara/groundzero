"""One table for an extraction prompt screen on the corpus: per prompt, over its GPU seeds.

    uv run python scripts/prompt_screen.py v4l8 v11 v12 ...     # reads bench rows and fact dumps for Qwen 4B

Columns, mean [min-max] over seeds: verified share (the bench's gate), core and all must-haves covered
(scripts/coverage.py, today's gate), kept facts, and the shape counts' worst run against the rule
(pronoun-led ≤1, date as figure ≤2, claim without a speaker ≤3). "out chars" is the mean characters of text, quote and
who per article, over all proposed facts: a stand-in for output length (the 15% rule).
"""
from __future__ import annotations

import json
import statistics as st
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from coverage import GOLD, regate, score, shape  # noqa: E402

MODEL = "qwen3.5-4b-q4_k_m"
SEEDS = ("", "-s1", "-s2", "-s3")
LIMITS = {"pronoun_led": 1, "date_as_figure": 2, "claim_no_who": 3}


def rng(v: list[float], f: str = "{:.1f}") -> str:
    return f"{f.format(st.mean(v))} [{f.format(min(v))}-{f.format(max(v))}]"


def main() -> None:
    gold = json.loads(GOLD.read_text())
    print(f"{'prompt':6} {'n':>2} {'verified %':>18} {'core %':>18} {'all %':>18} {'kept':>16} {'out chars':>10}  "
          f"shape worst (pron/date/who) runs passing")
    for p in sys.argv[1:]:
        rows = []
        for s in SEEDS:
            dump = ROOT / "data" / "bench" / f"facts-{MODEL}-{p}-gpu{s}.json"
            bench = ROOT / "tests" / "golden" / "bench" / f"latest-{p}-gpu{s}.json"
            if not dump.exists() or not bench.exists():
                continue
            facts = regate(json.loads(dump.read_text()))
            b = json.loads(bench.read_text())
            b = b["rows"][0] if "rows" in b else b[0]
            sc, sh = score(gold, facts), shape(facts)
            arts = len({f["article_id"] for f in facts}) or 1
            rows.append({"ver": b["verified_pct"], "core": 100 * sc["core"][0] / sc["core"][1],
                         "all": 100 * sc["all"][0] / sc["all"][1], "kept": sh["kept"],
                         "chars": sum(len(f["text"]) + len(f["quote"]) + len(f.get("who") or "") for f in facts) / arts,
                         **{k: sh[k] for k in LIMITS}})
        if not rows:
            print(f"{p:6} no runs")
            continue
        worst = "/".join(str(max(r[k] for r in rows)) for k in LIMITS)
        ok = sum(all(r[k] <= lim for k, lim in LIMITS.items()) for r in rows)
        print(f"{p:6} {len(rows):>2} {rng([r['ver'] for r in rows]):>18} {rng([r['core'] for r in rows]):>18} "
              f"{rng([r['all'] for r in rows]):>18} {rng([r['kept'] for r in rows], '{:.0f}'):>16} "
              f"{st.mean(r['chars'] for r in rows):>10.0f}  {worst:>9} {ok}/{len(rows)}")


if __name__ == "__main__":
    main()
