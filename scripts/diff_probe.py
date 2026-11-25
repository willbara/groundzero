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

To compare two versions of the diff code on identical model output, save the rows once and replay them
(a replay needs only the embed server):
    uv run python scripts/diff_probe.py --seed 1 --save-rows tests/golden/diff/rows-v4-s1.json
    uv run python scripts/diff_probe.py --rows tests/golden/diff/rows-v4-s1.json
"""
from __future__ import annotations

import argparse
import asyncio
import copy
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from gz import repo  # noqa: E402
from gz.config import get_config  # noqa: E402
from gz.db import Database  # noqa: E402
from gz.llm import prompts, services  # noqa: E402
from gz.pipeline import diff, tally  # noqa: E402
from gz.pipeline.runner import Runner  # noqa: E402


def read_only(corpus: Path) -> sqlite3.Connection:
    """The corpus is a frozen snapshot: nothing here may open it for writing."""
    db = sqlite3.connect(f"file:{corpus.resolve()}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    return db


def check_ids(db: sqlite3.Connection, spec: dict, corpus: Path) -> None:
    for st in spec["stories"]:
        for a in st["articles"]:
            row = db.execute("select title from articles where id=?", (a["id"],)).fetchone()
            if not row or row[0] != a["title"]:
                raise SystemExit(f"{corpus} is not the corpus these stories were picked from: article {a['id']} "
                                 f"is {row[0] if row else 'missing'!r}, expected {a['title']!r}")


def build_probe_db(corpus: Path, spec: dict, out: Path, cutoff: int = 2, window_h: int = 240) -> None:
    """Copy `corpus` to `out` and make the stories in `spec` the only stories. Refuses a corpus whose article
    ids no longer match the titles in the spec (the ids belong to one frozen snapshot)."""
    for suffix in ("", "-wal", "-shm"):
        Path(f"{out}{suffix}").unlink(missing_ok=True)
    src = read_only(corpus)
    check_ids(src, spec, corpus)
    db = sqlite3.connect(out)
    src.backup(db)
    src.close()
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


async def replay(corpus: Path, spec: dict, rows: dict[str, list[dict]], embedder,
                 checked_rows: dict[str, list[dict]] | None = None) -> dict[str, dict]:
    """Today's support check and diff over saved model rows: {story id: shaped facts}. No chat model.
    `checked_rows`, if given, receives each story's rows with the check's verdicts."""
    db = read_only(corpus)
    check_ids(db, spec, corpus)
    out = {}
    for st in spec["stories"]:
        if st["id"] not in rows:
            continue
        arts = [repo.get_article(db, a["id"]) for a in st["articles"]]
        checked = diff.verify_rows(copy.deepcopy(rows[st["id"]]), arts)
        if checked_rows is not None:
            checked_rows[st["id"]] = checked
        facts = [r["t"] for r in checked if r["kind"] == "unique" and r["status"] == "verified"]
        labels = [r["label"] for r in checked if r["kind"] == "figure" and r["status"] == "verified"]
        fv = await embedder.embed_texts(facts) if facts else None
        lv = await embedder.embed_texts(labels) if labels else None
        out[st["id"]] = diff.build(checked, fv, lv, arts, tally.sources_of(arts, {}).order)
    db.close()
    return out


def stored_facts(db_path: Path) -> dict[str, dict]:
    db = sqlite3.connect(db_path)
    return {sid: json.loads(facts) for sid, facts in db.execute("select story_id, facts from story_facts")}


def record_rows(spec: dict) -> dict[str, list[dict]]:
    """Keep a copy of each story's raw model rows as they enter the support check. The database drops a
    figure's sentence, so it can't be rebuilt from there."""
    story_of = {a["id"]: st["id"] for st in spec["stories"] for a in st["articles"]}
    saved: dict[str, list[dict]] = {}
    real = diff.verify_rows

    def spy(rows, arts):
        saved[story_of[arts[0].id]] = copy.deepcopy(rows)
        return real(rows, arts)

    diff.verify_rows = spy
    return saved


def write_rows(path: Path, prompt: str, seed: int, rows: dict[str, list[dict]]) -> None:
    stories = ",\n".join(
        f'  {json.dumps(sid)}: [\n' + ",\n".join("   " + json.dumps(r, ensure_ascii=False) for r in rows[sid]) + "\n  ]"
        for sid in sorted(rows))
    path.write_text(f'{{"prompt": {json.dumps(prompt)}, "seed": {seed},\n "stories": {{\n{stories}\n }}}}\n')


def show(shaped: dict[str, dict], spec: dict) -> None:
    for st in spec["stories"]:
        sf = shaped.get(st["id"])
        print(f"\n######## {st['id']}  {st['event']}\n  outlets: {', '.join(a['feed'] for a in st['articles'])}")
        if sf is None:
            print("  (not extracted)")
            continue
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
    ap.add_argument("--seed", type=int, help="sampling seed (default: [chat] seed)")
    ap.add_argument("--save-rows", help="write the raw model rows to this JSON file")
    ap.add_argument("--rows", help="replay saved rows through today's check and diff instead of extracting")
    args = ap.parse_args()
    cfg = get_config()
    if args.seed is not None:
        cfg.chat.seed = args.seed
    if args.prompt:
        prompts.get(args.prompt)
        cfg.chat.prompt = args.prompt
    spec = json.loads((ROOT / args.stories).read_text())
    if args.rows:
        saved = json.loads((ROOT / args.rows).read_text())
        llm = services.build(cfg)
        shaped = await replay(ROOT / args.corpus, spec, saved["stories"], llm.embedder)
        await llm.aclose()
        print(f"replay of {args.rows} (prompt {saved['prompt']}, seed {saved['seed']})")
        show(shaped, spec)
        return
    rows = record_rows(spec)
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
    print(f"\nprompt {prompts.active().VERSION}, seed {cfg.chat.seed}")
    if args.save_rows:
        write_rows(ROOT / args.save_rows, prompts.active().VERSION, cfg.chat.seed, rows)
    show(stored_facts(out), spec)


if __name__ == "__main__":
    asyncio.run(main())
