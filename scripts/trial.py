"""Run and measure a live extraction trial on the inbox (docs/research/TRIAL.md).

    scripts/inbox.sh stop
    uv run python scripts/trial.py start     # new articles only from now; model set to Local
    scripts/inbox.sh start                  # also starts the chat server and the sampler
    uv run python scripts/trial.py report   # any time, read-only

    uv run python scripts/trial.py stop     # model Off, limit removed; then restart the inbox

`sample` is the sampler the inbox starts: memory and GPU use once a minute.
"""
from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import sqlite3
import statistics
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from gz import repo  # noqa: E402
from gz.config import get_config  # noqa: E402
from gz.db import Database  # noqa: E402
from gz.pipeline import trial  # noqa: E402
from gz.time import parse_iso, to_iso, utc_now  # noqa: E402

DB = ROOT / "data" / "inbox.db"
FINAL_TEST_CUTOFF = "2026-12-02T06:00:00Z"  # Articles from here on are for the final test
UNITS = ["gz-inbox", "gz-inbox-embed", "gz-inbox-chat"]
CPU_SEC_PER_ARTICLE = 26.8  # measured on the emulated CPU target
EVERY_S = 60


def sh(*cmd: str) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=20, cwd=ROOT).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def start(args) -> None:
    if sh("systemctl", "--user", "is-active", "gz-inbox") == "active":
        sys.exit("stop the inbox first (scripts/inbox.sh stop), so no run is under way")
    print(sh(sys.executable, "scripts/backup_db.py", "--db", str(DB)))
    db = Database(DB)
    if trial.window(db.conn):
        sys.exit(f"a trial is already on since {repo.meta_get(db.conn, trial.SINCE)}")
    now = to_iso(utc_now())
    with db.tx() as c:  # one transaction: the model is never on without the limit
        repo.meta_set(c, trial.SINCE, now)
        repo.meta_set(c, trial.UNTIL, args.until)
        repo.settings_put(c, {"provider": "local"})
    settings = {k: json.loads(v) for k, v in db.conn.execute("SELECT key, value FROM settings")}
    trial.append(DB, "events.jsonl", {
        "at": now, "event": "start", "until": args.until, "commit": sh("git", "rev-parse", "--short", "HEAD"),
        "uncommitted": sh("git", "status", "--short").splitlines(),
        "model": str((ROOT / "models" / "chat.gguf").resolve().name),
        "settings": {k: settings.get(k) for k in ("cutoff", "cap", "window", "trunc", "minSources", "schedule")}})
    db.close()
    print(f"trial on: runs read articles first seen from {now} to {args.until}. Now: scripts/inbox.sh start")


def stop(_args) -> None:
    db = Database(DB)
    with db.tx() as c:
        repo.settings_put(c, {"provider": "off"})
        repo.meta_set(c, trial.SINCE, None)
        repo.meta_set(c, trial.UNTIL, None)
    trial.append(DB, "events.jsonl", {"at": to_iso(utc_now()), "event": "stop"})
    db.close()
    print("model off and limit removed. Now: scripts/inbox.sh stop && scripts/inbox.sh start")


def _num(s: str) -> float | None:
    try:
        return float(s)
    except ValueError:
        return None


def one_sample() -> dict:
    out: dict = {"at": to_iso(utc_now()), "units": {}}
    for u in UNITS:
        got = dict(line.split("=", 1) for line in sh(
            "systemctl", "--user", "show", u, "-p", "ActiveState,MemoryCurrent,MemoryPeak,MainPID,NRestarts,CPUUsageNSec"
        ).splitlines() if "=" in line)
        pid = got.get("MainPID", "0")
        try:  # resident memory split: the model file's pages are reclaimable, the rest is not
            status = dict(line.split(":", 1) for line in Path(f"/proc/{pid}/status").read_text().splitlines())
            got.update({k: status[k].split()[0] for k in ("RssAnon", "RssFile")})  # KiB
        except (OSError, KeyError):
            pass
        out["units"][u] = got
    gpu = sh("nvidia-smi", "--query-gpu=memory.used,utilization.gpu,power.draw", "--format=csv,noheader,nounits")
    if gpu:
        out["gpu"] = dict(zip(("used_mib", "util_pct", "watts"), (_num(x.strip()) for x in gpu.split(",")), strict=False))
        apps = sh("nvidia-smi", "--query-compute-apps=pid,used_memory", "--format=csv,noheader,nounits")
        pid = out["units"]["gz-inbox-chat"].get("MainPID")
        out["gpu"]["chat_mib"] = next((_num(m.strip()) for p, _, m in (x.partition(",") for x in apps.splitlines())
                                       if p.strip() == pid), None)
    return out


def sample(_args) -> None:
    while True:
        trial.append(DB, "samples.jsonl", one_sample())
        time.sleep(EVERY_S)


def _jsonl(name: str, since: str, end: str = "~") -> list[dict]:
    p = trial.directory(DB) / name
    if not p.exists():
        return []
    out = []
    for line in p.read_text(encoding="utf-8").splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue  # a line cut off by a stop
        if since <= row["at"] < end:
            out.append(row)
    return out


def _spread(xs: list[float], unit: str = "") -> str:
    if not xs:
        return "none"
    xs = sorted(xs)
    return f"median {statistics.median(xs):.1f}{unit} · 95th {xs[int(0.95 * (len(xs) - 1))]:.1f}{unit} · max {xs[-1]:.1f}{unit}"


def _key(a: dict) -> tuple:
    return a["id"], hashlib.sha1(f"{a['title']}\n{a['text']}".encode()).hexdigest()


def report(_args) -> None:
    c = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    c.row_factory = sqlite3.Row
    meta = lambda k: repo.meta_get(c, k)  # noqa: E731
    since, until = meta(trial.SINCE), meta(trial.UNTIL)
    if not since:
        events = _jsonl("events.jsonl", "")
        starts = [e for e in events if e["event"] == "start"]
        if not starts:
            sys.exit("no trial has been started")
        since, until = starts[-1]["at"], starts[-1]["until"]
    # a stopped trial ends at its stop; nothing after it (runs with the model off, later restarts) is counted
    stops = [e["at"] for e in _jsonl("events.jsonl", "") if e["event"] == "stop" and e["at"] > since]
    end = min(stops) if stops else "~"
    tz = ZoneInfo(get_config().time.display_tz)
    local = lambda s: parse_iso(s).astimezone(tz).strftime("%b %-d, %-I:%M %p")  # noqa: E731
    hours = ((parse_iso(end) if stops else utc_now()) - parse_iso(since)).total_seconds() / 3600
    print(f"Trial from {local(since)}; automatic reading stops {local(until) if until else 'never'}; "
          + (f"stopped {local(end)} after {hours:.1f} h" if stops else f"{hours:.1f} h so far"))

    runs = c.execute("SELECT * FROM runs WHERE started_at >= ? AND started_at < ? ORDER BY id", (since, end)).fetchall()
    stats = [json.loads(r["stats"] or "{}") for r in runs]
    print(f"\nRUNS {len(runs)} · {dict(Counter(r['status'] or 'running' for r in runs))}")
    walls = []
    for r in runs:
        t = {x[0]: x[1] for x in c.execute("SELECT stage, MIN(ts) FROM run_log WHERE run_id=? GROUP BY stage", (r["id"],))}
        if "extract" in t and "verify" in t and json.loads(r["stats"] or "{}").get("extracted"):
            walls.append((parse_iso(t["verify"]) - parse_iso(t["extract"])).total_seconds())
    print("  whole run:", _spread([s["took_s"] for s in stats if "took_s" in s], " s"))
    print("  extract step, runs that extracted:", _spread(walls, " s"))
    gaps = [(parse_iso(b["started_at"]) - parse_iso(a["started_at"])).total_seconds() / 60
            for a, b in zip(runs, runs[1:], strict=False)]
    print("  minutes between starts:", _spread(gaps))
    for r in c.execute("SELECT run_id, stage, level, html_safe_text t FROM run_log WHERE ts >= ? AND ts < ? "
                       "AND level IN ('err')", (since, end)):
        print(f"  error in run {r['run_id']} {r['stage']}: {r['t'][:200]}")
    total = lambda k: sum(s.get(k, 0) for s in stats)  # noqa: E731
    print(f"\nINTAKE new {total('new')} · edited {total('revised')} · feed errors {total('errors')} · "
          f"full text {total('fulltext_ok')}/{total('fulltext_tried')}")

    calls = c.execute("SELECT l.*, a.first_seen_at seen FROM llm_calls l LEFT JOIN articles a ON a.id=l.article_id "
                      "WHERE l.kind='extract' AND l.at >= ? AND l.at < ?", (since, end)).fetchall()
    auto = [x for x in calls if x["run_id"] is not None]
    outside = [x for x in auto if x["seen"] and (x["seen"] < since or (until and x["seen"] >= until))]
    bad = [x for x in calls if not x["ok"]]
    print(f"\nMODEL CALLS {len(calls)} · {len(auto)} by runs, {len(calls) - len(auto)} by Extract facts")
    print(f"  MARK 1, run calls on articles outside the window (must be 0): {len(outside)}")
    print(f"  MARK 2, runs that ended in error (must be 0): {sum(r['status'] == 'err' for r in runs)}")
    print(f"  MARK 3, failed calls (at most 1%): {len(bad)}" + (f" = {100 * len(bad) / len(calls):.1f}%" if calls else ""))
    for why, n in Counter(x["error"][:120] for x in bad if x["error"]).most_common(5):
        print(f"    {n} x {why}")
    ok = [x for x in calls if x["ok"]]
    secs = [(x["prompt_ms"] + x["gen_ms"]) / 1000 for x in ok]
    print("  seconds per call:", _spread(secs, " s"))
    if ok:
        print(f"  tokens per call: {statistics.mean(x['prompt_tokens'] for x in ok):.0f} in, "
              f"{statistics.mean(x['completion_tokens'] for x in ok):.0f} out")
        print(f"  CPU estimate for these calls at {CPU_SEC_PER_ARTICLE} s each: {len(calls) * CPU_SEC_PER_ARTICLE / 60:.0f} min "
              f"({len(calls) * CPU_SEC_PER_ARTICLE / 60 / max(hours, 1) * 24:.0f} min per 24 h; unmeasured on the i5)")

    recs = _jsonl("extractions.jsonl", since, end)
    last: dict[str, dict] = {}
    seen_text: dict[tuple, list] = {}
    why, repeats, same, same_items, wasted_s, churn, waits, sent = Counter(), 0, 0, 0, 0.0, [], [], set()
    reused = 0
    for rec in recs:
        prev = last.get(rec["story_id"])
        if prev:
            repeats += 1
            old, new = {a["id"]: _key(a) for a in prev["articles"]}, {a["id"]: _key(a) for a in rec["articles"]}
            added, removed = new.keys() - old.keys(), old.keys() - new.keys()
            changed = {i for i in old.keys() & new.keys() if old[i] != new[i]}
            why[" + ".join(n for n, x in (("article added", added), ("article dropped", removed),
                                          ("article text changed", changed)) if x) or "same input"] += 1
            kinds = ("shared", "unique", "claims")
            churn.append("  ".join(f"{k} {len(prev['facts'].get(k, []))}->{len(rec['facts'].get(k, []))}" for k in kinds))
        for a in rec["articles"]:
            if a.get("reused"):  # the saved answer was used: no call was made
                reused += 1
                continue
            if a["id"] not in sent and a["first_seen_at"]:
                waits.append((parse_iso(rec["at"]) - parse_iso(a["first_seen_at"])).total_seconds() / 3600)
            sent.add(a["id"])
            k = _key(a)
            if k in seen_text and not a["error"]:
                same += 1
                same_items += a["items"] == seen_text[k]
                wasted_s += (a["prompt_ms"] + a["gen_ms"]) / 1000
            if not a["error"]:
                seen_text[k] = a["items"]
        last[rec["story_id"]] = rec
    arts = [a for r in recs for a in r["articles"]]
    print(f"\nEXTRACTIONS {len(recs)} saved · {len(last)} stories · {repeats} repeats "
          f"({sum(r['on_demand'] for r in recs)} by Extract facts)")
    print("  why a story was read again:", dict(why) or "no repeats yet")
    print(f"  unchanged articles not read again (saved answer used): {reused} of {len(arts)}")
    print(f"  calls on text already read word for word: {same} of {len(arts) - reused} ({wasted_s:.0f} s of model time); "
          f"same output as before in {same_items}")
    for line in churn[-10:]:
        print("   ", line)
    print(f"  cut to the token limit {sum(a['truncated'] for a in arts)} · did not fit {sum(a['ctx_cut'] for a in arts)} · "
          f"hit the output limit {sum(a['cut_off'] for a in arts)} · no facts returned {sum(not a['items'] and not a['error'] for a in arts)}")
    print("  hours from first seen to first read:", _spread(waits))
    rows = [x for r in recs for x in r["rows"]]
    print("\nSUPPORT CHECK (every version)", dict(Counter(x["status"] for x in rows)), "· dropped because",
          dict(Counter(x["why"] for x in rows if x["status"] == "dropped")))
    print("COMPARISON (latest version of each story, before display rules)",
          {k: sum(len(r["facts"].get(k, [])) for r in last.values()) for k in ("shared", "unique", "claims")},
          f"· stories with a matched row {sum(bool(r['facts'].get('shared')) for r in last.values())} of {len(last)}")
    matched = [g for r in last.values() for g in r["facts"].get("shared", [])]  # only matches by meaning keep members
    print(f"  matched rows made by meaning {sum('members' in g for g in matched)} · "
          f"by an equal number {sum('members' not in g for g in matched)}")

    edits = c.execute("SELECT r.*, a.text_quality q, a.feed_id feed FROM article_revisions r JOIN articles a ON a.id=r.article_id "
                      "WHERE r.seen_at >= ? AND r.seen_at < ?", (since, end)).fetchall()
    first_read: dict[int, str] = {}
    for x in calls:
        first_read[x["article_id"]] = min(x["at"], first_read.get(x["article_id"], x["at"]))
    later = [e for e in edits if e["article_id"] in first_read and e["seen_at"] > first_read[e["article_id"]]]
    visible = [e for e in edits if e["field"] == "title" or e["q"] != "F"]
    small = sum(difflib.SequenceMatcher(None, e["old"] or "", e["new"] or "", autojunk=False).ratio() >= 0.95 for e in edits)
    print(f"\nEDITS {len(edits)} on {len({e['article_id'] for e in edits})} articles · {dict(Counter(e['field'] for e in edits))} · "
          f"{small} minor (95% alike)")
    print(f"  change what the model would read: {len(visible)} · made after the model read the article: {len(later)}")
    names = dict(c.execute("SELECT id, name FROM feeds"))
    print("  most edits:", ", ".join(f"{names.get(f, f)} {n}" for f, n in Counter(e["feed"] for e in edits).most_common(5)))
    print("  not seen: changes to a page's body. Only feed headlines and summaries are compared; a page is fetched once.")

    samples = _jsonl("samples.jsonl", since, end)
    print(f"\nRESOURCES {len(samples)} samples")
    for u in UNITS:
        got = [s["units"].get(u, {}) for s in samples]
        def gib(k, div, got=got):
            return max((int(g[k]) / div for g in got if str(g.get(k, "")).isdigit()), default=0)

        down = sum(g.get("ActiveState") != "active" for g in got)
        print(f"  {u}: peak {gib('MemoryPeak', 2**30):.2f} GiB (cgroup, includes cached files) · own memory up to "
              f"{gib('RssAnon', 2**20):.2f} GiB · restarts {gib('NRestarts', 1):.0f} · samples not active {down}")
    gpu = [s["gpu"] for s in samples if s.get("gpu")]
    if gpu:
        top = lambda k: max((g[k] for g in gpu if g.get(k) is not None), default=0)  # noqa: E731
        print(f"  GPU memory up to {top('used_mib'):.0f} MiB in all, {top('chat_mib'):.0f} MiB by the chat server")
    pauses = [(a["at"], b["at"]) for a, b in zip(samples, samples[1:], strict=False)
              if (parse_iso(b["at"]) - parse_iso(a["at"])).total_seconds() > 5 * EVERY_S]
    print("  gaps (asleep or stopped):", "; ".join(f"{local(a)} to {local(b)}" for a, b in pauses) or "none")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("start")
    s.add_argument("--until", default=FINAL_TEST_CUTOFF)
    s.set_defaults(fn=start)
    for name, fn in (("stop", stop), ("sample", sample), ("report", report)):
        sub.add_parser(name).set_defaults(fn=fn)
    args = ap.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
