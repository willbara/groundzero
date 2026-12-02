"""Judge and score a limit_test.py or prompt_test.py run (arms: the limit, or the prompt version).

    uv run python scripts/limit_score.py sheet RUN_DIR       # writes RUN_DIR/sheet.txt: every distinct shown group,
                                                             # by story, with no sign of which limit made it
    uv run python scripts/limit_score.py score RUN_DIR [BASE] # reads RUN_DIR/verdicts.json {group id: "R"|"W..."};
                                                             # BASE: the arm the others are compared with

Group id: the first 10 hex of SHA-1 over the sorted (outlet, sentence) lines. Rule 11: a group is right only if
every line makes the same specific point.
"""
from __future__ import annotations

import hashlib
import json
import statistics as st
import sys
from pathlib import Path


def gid(lines) -> str:
    return hashlib.sha1(json.dumps(sorted(map(tuple, lines)), ensure_ascii=False).encode()).hexdigest()[:10]


def runs(d: Path) -> list[dict]:
    return [r for p in sorted(d.glob("*-*.json")) if "seed" in (r := json.loads(p.read_text()))]


def arm(r: dict):
    return r.get("arm", r.get("limit"))


def sheet(d: Path) -> None:
    by_story: dict[str, dict] = {}
    titles = {}
    for r in runs(d):
        for sid, s in r["stories"].items():
            titles[sid] = s["title"]
            for g in s["groups"]:
                by_story.setdefault(sid, {})[gid(g)] = g
    out = []
    for sid in sorted(by_story):
        out.append(f"# {sid} | {titles[sid]}")
        for k, g in sorted(by_story[sid].items()):
            out.append(f"  [{k}]")
            out += [f"     {o[:14]:14} {' '.join(t.split())[:260]}" for o, t in g]
    (d / "sheet.txt").write_text("\n".join(out))
    print(f"{sum(map(len, by_story.values()))} distinct groups in {len(by_story)} stories")


def score(d: Path) -> None:
    v = {k: x for k, x in json.loads((d / "verdicts.json").read_text()).items() if not k.startswith("_")}
    res: dict = {}
    for r in runs(d):
        cap = r.get("limit") or 8
        gs = [gid(g) for s in r["stories"].values() for g in s["groups"]]
        right = sum(v[g] == "R" for g in gs)
        items = [n for s in r["stories"].values() for n in s["items"]]
        out = [n for s in r["stories"].values() for n in s["out_tokens"]]
        voices = sum(s["voices"] for s in r["stories"].values())
        res.setdefault(arm(r), []).append({"seed": r["seed"], "shown": len(gs), "right": right, "wrong": len(gs) - right,
                                "voices": voices, "items/article": st.mean(items), "out tokens": st.mean(out),
                                "at cap": sum(n >= cap for n in items) / len(items),
                                "cut off": sum(s["cut_off"] for s in r["stories"].values()), "s": r["extract_s"]})
    for lim, rows in res.items():
        print(f"{lim}")
        for x in rows:
            print(f"  seed {x['seed']}: shown {x['shown']}, right {x['right']}, wrong {x['wrong']} "
                  f"({100 * x['wrong'] / max(1, x['shown']):.1f}%), voices {x['voices']}, "
                  f"items/article {x['items/article']:.2f}, at cap {100 * x['at cap']:.0f}%, "
                  f"out tokens {x['out tokens']:.0f}, cut off {x['cut off']}, GPU {x['s']:.0f}s")
    base = next((k for k in res if str(k) == (sys.argv[3] if len(sys.argv) > 3 else "")), next(iter(res)))
    rb = [x["right"] for x in res[base]]
    for k in res:
        rk = [x["right"] for x in res[k]]
        w = [100 * x["wrong"] / max(1, x["shown"]) for x in res[k]]
        tot = sum(x["wrong"] for x in res[k]), sum(x["shown"] for x in res[k])
        print(f"{k}: right {min(rk)}–{max(rk)} ({100 * (st.mean(rk) / st.mean(rb) - 1):+.1f}% vs {base}; "
              f"ranges overlap: {min(rk) <= max(rb) and min(rb) <= max(rk)}), wrong {min(w):.1f}–{max(w):.1f}% "
              f"({tot[0]}/{tot[1]})")


if __name__ == "__main__":
    {"sheet": sheet, "score": score}[sys.argv[1]](Path(sys.argv[2]))
