"""Run the real extract -> verify -> diff stages on hand-picked correct same-event stories and print the result.

Why: on the real corpus the clustering makes mega-stories (see notes.md), so the diff stage can't be judged
there. tests/golden/diff/stories.json lists correct 2-4 outlet stories. This copies the frozen corpus,
rebuilds those as the only stories, relaxes the cutoff and window (the product extracts a story only when
`cutoff` independent outlets cover it, within `window` hours), and runs the pipeline with the configured prompt.

Needs the chat and embed servers up:
    GZ_PROFILE=gpu scripts/llama.sh start chat     # or the CPU profile; the GPU one is much faster
    scripts/llama.sh start embed
    uv run python scripts/diff_probe.py                  # prints each story's shared / unique / figures / claims
    uv run python scripts/diff_probe.py --prompt v8      # try another prompt version
"""
from __future__ import annotations

import argparse
import asyncio
import json
import shutil
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from gz.config import get_config  # noqa: E402
from gz.db import Database  # noqa: E402
from gz.llm import prompts, services  # noqa: E402
from gz.pipeline.runner import Runner  # noqa: E402


def build_probe_db(corpus: Path, spec: dict, out: Path, cutoff: int = 2, window_h: int = 240) -> None:
    """Copy `corpus` to `out` and make the stories in `spec` the only stories. Refuses a corpus whose article
    ids no longer match the titles in the spec (the ids belong to one frozen snapshot)."""
    for suffix in ("", "-wal", "-shm"):
        Path(f"{out}{suffix}").unlink(missing_ok=True)
    src = sqlite3.connect(corpus)
    src.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    src.close()
    shutil.copy(corpus, out)
    db = sqlite3.connect(out)
    for st in spec["stories"]:
        for a in st["articles"]:
            row = db.execute("select title from articles where id=?", (a["id"],)).fetchone()
            if not row or row[0] != a["title"]:
                raise SystemExit(f"{corpus} is not the corpus these stories were picked from: article {a['id']} "
                                 f"is {row[0] if row else 'missing'!r}, expected {a['title']!r}")
    for table in ("story_facts", "story_articles", "story_events", "facts", "stories"):  # explicit: no FK cascade here
        db.execute(f"delete from {table}")
    for n, st in enumerate(spec["stories"], 1):
        ids = [a["id"] for a in st["articles"]]
        db.execute("insert into stories(id,folder_id,topic,created_at,last_at,tier,lead_article_id,seq,extracted,extract_sig) "
                   "values(?,?,NULL,'2026-11-22T00:00:00Z','2026-11-24T00:00:00Z','C',?,?,0,NULL)", (st["id"], "news", ids[0], 2000 + n))
        for a in ids:
            db.execute("insert into story_articles(story_id,article_id,sim,joined_at) values(?,?,1.0,'2026-11-24T00:00:00Z')", (st["id"], a))
    for key, val in (("cutoff", cutoff), ("window", window_h)):
        db.execute("insert into settings(key,value) values(?,?) on conflict(key) do update set value=excluded.value", (key, json.dumps(val)))
    db.commit()
    db.close()


def show(db_path: Path, spec: dict) -> None:
    db = sqlite3.connect(db_path)
    for st in spec["stories"]:
        row = db.execute("select facts from story_facts where story_id=?", (st["id"],)).fetchone()
        print(f"\n######## {st['id']}  {st['event']}\n  outlets: {', '.join(a['feed'] for a in st['articles'])}")
        if not row:
            print("  (not extracted)")
            continue
        sf = json.loads(row[0])
        print(f"  shared {len(sf['shared'])}  unique {len(sf['unique'])}  figures-differ {len(sf['numbers'])}  "
              f"claims {len(sf['claims'])}  dropped {len(sf['dropped'])}")
        for s in sf["shared"]:
            print("  SHARED  ", "+".join(s["o"]), "|", s["t"][:120])
        for n in sf["numbers"]:
            print("  FIGURES ", n["label"], "=>", [(v["v"][:28], "+".join(v["o"])) for v in n["vals"]])
        for u in sf["unique"]:
            print("  unique  ", "+".join(u["o"]), "|", u["t"][:115])
        for c in sf["claims"]:
            print("  claim   ", "+".join(c["o"]), "|", c.get("who", "")[:24], "|", c["t"][:90])
        for d in sf["dropped"]:
            print("  dropped ", d["o"], d.get("why"), "|", d["t"][:90])


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", default="data/corpus.db")
    ap.add_argument("--stories", default="tests/golden/diff/stories.json")
    ap.add_argument("--out", default="data/diff-probe.db")
    ap.add_argument("--prompt", help="prompt version (default: [chat] prompt)")
    ap.add_argument("--cutoff", type=int, default=2)
    ap.add_argument("--window", type=int, default=240, help="hours; the product default is 72")
    args = ap.parse_args()
    cfg = get_config()
    if args.prompt:
        prompts.get(args.prompt)
        cfg.chat.prompt = args.prompt
    spec = json.loads((ROOT / args.stories).read_text())
    out = ROOT / args.out
    build_probe_db(ROOT / args.corpus, spec, out, args.cutoff, args.window)
    llm = services.build(cfg)
    for name, client in (("chat", llm.chat), ("embed", llm.embed_client)):
        st = await client.status()
        if not st.ok:
            raise SystemExit(f"{name} server {client.base} is {st.state}: scripts/llama.sh start {name}")
    db = Database(out)
    run_id = await Runner(db, cfg, services={"llm": llm}).run(trigger="diff-probe", stages=["extract", "verify", "diff"], force=True)
    for r in db.conn.execute("SELECT level, stage, html_safe_text FROM run_log WHERE run_id=? AND stage != 'extract' ORDER BY id", (run_id,)):
        print(f"[{r[1]:7}] {r[2][:200]}")
    await llm.aclose()
    print(f"\nprompt {prompts.active().VERSION}")
    show(out, spec)


if __name__ == "__main__":
    asyncio.run(main())
