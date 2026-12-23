"""Prepare and score the final blind fact-group test on a frozen copy of the inbox.

    python scripts/fact_final.py inventory COPY.db
    python scripts/fact_final.py pool COPY.db POOL_DIR           # once: unused stories, split into dev and final
    python scripts/fact_final.py freeze COPY.db RUN_DIR --pool POOL_DIR/pool.json --split final --stories 60 [--skip 100]
    python scripts/fact_final.py propose COPY.db RUN_DIR
    # Complete proposed-verdicts.json using proposed-sheet.json before running the check.
    python scripts/fact_final.py check COPY.db RUN_DIR
    # Review surviving subsets of wrong groups listed in subset-sheet.json, if any.
    python scripts/fact_final.py score COPY.db RUN_DIR

Inventory, pool and freeze select stories using metadata only. A story is unused when no article of it has a
model output, it has no saved facts, no development file names its id or the URL of one of its articles, and none of
its articles is in a development database (by URL). Archived development files count too: data/used-archives.txt lists
their folders, and the copies of the whole inbox that are not named like one ("not-used: PATH"). Any
first-seen time qualifies (I said 2026-12-02: the cut-off is not needed, what matters is that the stories were
never used). The pool is written once and split at random into a dev half
(for tuning) and a final half (judged once), each in random order; --skip passes over the ones already drawn. The same articles share one extraction call
between the current and old article choices. Judging sheets hide the choice each
group came from and the check's answers.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import itertools
import json
import random
import re
import sqlite3
import sys
from collections import Counter
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from gz import config, repo, settings  # noqa: E402
from gz.llm import embed, prompts, services  # noqa: E402
from gz.pipeline import diff, extract, facts_job, groupcheck, verify  # noqa: E402
from gz.pipeline.digest import Settings, derive  # noqa: E402

CUTOFF = "2026-12-02T06:00:00Z"  # was the line between seen and unseen; now only the shuffle seed
POOL_SEED = 20261202
PASS_MARKS = {"groups": 80, "links": 150, "wrong": 0.05, "right_kept": 0.75, "cross_story": 0, "invalid_source": 0}
VERDICTS = {"right", "detail", "points", "label", "different_story"}
FROZEN_FILES = (
    "scripts/fact_final.py", "config/models.toml", "gz/llm/schema.py", "gz/pipeline/extract.py",
    "gz/pipeline/diff.py", "gz/pipeline/related.py", "gz/pipeline/verify.py", "gz/pipeline/figures.py",
    "gz/pipeline/groupcheck.py", "gz/pipeline/tally.py", "gz/pipeline/digest.py",
)


def connect(db: Path) -> sqlite3.Connection:
    c = sqlite3.connect(f"{db.resolve().as_uri()}?mode=ro", uri=True)
    c.row_factory = sqlite3.Row
    return c


DEV_FILES = ("data", "tests/golden", "docs")
DEV_SUFFIXES = {".json", ".jsonl", ".md", ".txt", ".py", ".csv"}
ARCHIVES = "data/used-archives.txt"  # local: folders of development files moved out of the repo, one a line
WHOLE_INBOX = ("inbox", "gz")  # the live database and its copies: being collected is not being used
NOT_USED = "not-used:"  # in ARCHIVES: a copy of the whole inbox under another name
POOL = "pool.json"  # a story in a pool is not used until a run draws it; the run's own files name it then


def archived() -> tuple[list[Path], set[Path]]:
    """The folders ARCHIVES lists, and the inbox copies it says are not development data. Stops if the list, a folder
    or a copy is missing (a drive not mounted): the scan would then pass stories already judged as unused."""
    listing = ROOT / ARCHIVES
    if not listing.is_file():
        raise SystemExit(f"{ARCHIVES} is missing. List the folders that hold archived development files, one a line; "
                         "leave it empty if there are none.")
    lines = [x.strip() for x in listing.read_text().splitlines() if x.strip() and not x.strip().startswith("#")]
    folders = [Path(x).expanduser() for x in lines if not x.startswith(NOT_USED)]
    copies = {ROOT / Path(x.removeprefix(NOT_USED).strip()).expanduser() for x in lines if x.startswith(NOT_USED)}
    if gone := [str(p) for p in folders if not p.is_dir()] + [str(p) for p in copies if not p.is_file()]:
        raise SystemExit(f"Not found: {', '.join(gone)}. Mount the drive, or correct {ARCHIVES}.")
    return folders, copies


def used_in_development() -> tuple[set[str], set[str]]:
    """Story ids and article URLs in development files and databases, in the repo and the archives.
    Over-counts: ids from other databases share the s<number> form, so some unused stories are left out too."""
    ids, urls = set(), set()
    archives, copies = archived()
    roots = [*(ROOT / root for root in DEV_FILES), *archives]
    files = [p for root in roots for p in root.rglob("*") if p.is_file() and p.suffix in DEV_SUFFIXES]
    for path in files:
        if path.name == POOL:
            continue
        text = path.read_text(errors="ignore")
        ids |= set(re.findall(r"\bs\d{1,6}\b", text))
        urls |= set(re.findall(r"https?://[^\s\"'<>\\)\]]+", text))  # training data names articles, not stories
    for root in (ROOT / "data", *archives):
        for path in root.rglob("*.db"):
            if path in copies or path.name.startswith(WHOLE_INBOX) or "backups" in path.relative_to(root).parts:
                continue
            with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro&immutable=1", uri=True)) as d:
                if d.execute("SELECT 1 FROM sqlite_master WHERE name='articles'").fetchone():
                    urls |= {u for (u,) in d.execute("SELECT url FROM articles")}
    return ids, urls


def eligible(c: sqlite3.Connection, ids: set[str] = frozenset(), urls: set[str] = frozenset()) -> list[tuple[str, int]]:
    """A metadata upper bound. Text, vectors, copy detection and article selection come later."""
    rows = c.execute(
        "SELECT sa.story_id, COUNT(DISTINCT a.feed_id) AS outlets, json_group_array(a.url) AS urls "
        "FROM story_articles sa JOIN articles a ON a.id=sa.article_id "
        "WHERE NOT EXISTS (SELECT 1 FROM story_facts sf WHERE sf.story_id=sa.story_id) "
        "GROUP BY sa.story_id HAVING NOT EXISTS (SELECT 1 FROM model_outputs o JOIN story_articles seen "
        "ON seen.article_id=o.article_id WHERE seen.story_id=sa.story_id) ORDER BY outlets DESC, sa.story_id",
    )
    return [(r["story_id"], r["outlets"]) for r in rows
            if r["story_id"] not in ids and urls.isdisjoint(json.loads(r["urls"]))]


def make_pool(c: sqlite3.Connection, db: Path) -> dict:
    ids, urls = used_in_development()
    stories = [(sid, n) for sid, n in eligible(c, ids, urls) if n >= 3]
    rng, split = random.Random(POOL_SEED), {"dev": [], "final": []}
    for n in sorted({min(n, 6) for _, n in stories}):  # split each size band in half
        band = sorted(sid for sid, m in stories if min(m, 6) == n)
        rng.shuffle(band)
        split["dev"] += band[: len(band) // 2]
        split["final"] += band[len(band) // 2:]
    for half in split.values():  # else the first stories drawn would all be the ones with the fewest outlets
        rng.shuffle(half)
    return {"db": digest(db), "seed": POOL_SEED, "excluded_ids": len(ids), "excluded_urls": len(urls), **split}


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def frozen(c: sqlite3.Connection, path: Path) -> dict:
    cfg = config.get_config()
    # A SQLite backup made with the backup API is a single file. Refuse a copy with an active WAL.
    if (wal := path.with_name(path.name + "-wal")).exists() and wal.stat().st_size:
        raise ValueError("Use a closed SQLite backup copy with no active WAL.")
    return {
        "cutoff": CUTOFF, "marks": PASS_MARKS, "db": digest(path), "settings": settings.load(c),
        "chat": cfg.chat.model_dump(exclude={"url"}), "embed": cfg.embed.model_dump(exclude={"url"}),  # where it runs is no part of it
        "files": {p: digest(ROOT / p) for p in (*FROZEN_FILES, f"gz/llm/prompts/{cfg.chat.prompt}.py")},
    }


def read(path: Path):
    return json.loads(path.read_text())


def write(path: Path, data) -> None:
    with path.open("x", encoding="utf-8") as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


def old_picks(story, feeds, hint):
    """Former newest-first selection from data/choice-test/pool.py, including roundups."""
    readable = [a for a in story.arts if a.feed in feeds and not story.copy_of.get(a.feed)
                and not extract.coverage_only(feeds[a.feed], hint)]
    best = {}
    for a in sorted(extract._one_development(readable),
                    key=lambda a: (extract.QUALITY_RANK.get(a.quality, 3), -a.at.timestamp())):
        best.setdefault(a.feed, a)
    return list(best.values())[:extract.MAX_ARTICLES]


def uid(story: str, lines: list[dict]) -> str:
    return f"{story}:{groupcheck.key(lines)}"


def sheet(groups: dict) -> tuple[list[dict], dict]:
    order = sorted(groups)
    random.Random(CUTOFF).shuffle(order)
    return (
        [{"id": i, "lines": [{"outlet": x["outlet"], "text": x["t"]} for x in groups[i]["lines"]]} for i in order],
        {i: {"verdict": "", "reason": ""} for i in order},
    )


async def propose(c: sqlite3.Connection, run: Path, plan: dict) -> None:
    chosen = plan["stories"]
    arts = [repo.article_from_row(r) for r in c.execute(
        repo._ART_SQL + " WHERE sa.story_id IN (SELECT value FROM json_each(?))", (json.dumps(chosen),),
    )]
    feeds = {f.id: f for f in repo.list_feeds(c)}
    stories = repo.list_stories(c, with_facts=False, ids=chosen)
    run_settings = {**plan["settings"], **plan.get("overrides", {})}
    view = derive(stories, arts, list(feeds.values()), Settings.from_dict(run_settings), check_facts=False)
    cfg = config.get_config()
    llm = services.build(cfg)
    groups, by_arm, errors = {}, {"current": [], "old": []}, []
    try:
        opt = await facts_job.options(llm, cfg, run_settings)
        sys_tokens = len(await llm.chat.tokenize(prompts.active().SYSTEM))
        sem = asyncio.Semaphore(max(1, opt.parallel))
        hint = set(json.loads(repo.meta_get(c, "paywall_hint") or "[]"))
        names = {f.id: f.name for f in feeds.values()}
        followed = repo.followed(c)
        for story in view.stories.values():
            vecs = embed.load(c, cfg.embed.name, [a.id for a in story.arts])
            picks, _ = extract.pick_articles(story, feeds, hint, vecs, latest=story.id in followed)
            if len(picks) < 3:
                continue
            control = old_picks(story, feeds, hint)
            union = list({a.id: a for a in picks + control}.values())
            outputs = await extract.extract_story(llm.chat, story, union, names, opt, sys_tokens, sem)
            results = {a.article.id: a for a in outputs}
            errors.extend(a.article.id for a in outputs if a.error)
            for arm, articles in (("current", picks), ("old", control)):
                reading = [results[a.id] for a in articles]
                rows = extract.StoryResult(story, articles, [], reading).rows()
                diff.verify_rows(rows, story.arts)
                fv = await facts_job._embed(llm, [r["t"] for r in rows if r["kind"] == "unique" and r["status"] == "verified"])
                lv = await facts_job._embed(llm, [r["label"] for r in rows if r["kind"] == "figure" and r["status"] == "verified"])
                result = diff.build(rows, fv, lv, story.arts, story.feeds)
                for lines in groupcheck.asked_about(result, story.arts):
                    key = uid(story.id, lines)
                    enriched = [{**x, "outlet": names[x["o"]]} for x in lines]
                    groups[key] = {"story": story.id, "lines": enriched,
                                   "invalid_source": [list(groupcheck.seen(x)) for x in enriched
                                                      if not verify.line_ok(story.arts, x)]}
                    by_arm[arm].append(key)
    finally:
        await llm.aclose()
    review, blank = sheet(groups)
    write(run / "proposals.json", {"groups": groups, "arms": by_arm, "read_errors": errors, "chat_model": opt.model})
    write(run / "proposed-sheet.json", review)
    write(run / "proposed-verdicts.json", blank)
    print(f"{len(groups)} proposed groups across both choices, {len(errors)} extraction errors")


def read_verdicts(path: Path, expected: set[str]) -> dict:
    if not expected and not path.exists():
        return {}
    entries = read(path)
    if (entries.keys() != expected or any(
        not isinstance(v, dict) or v.get("verdict") not in VERDICTS
        or not isinstance(v.get("reason"), str) or not v["reason"].strip() for v in entries.values()
    )):
        raise ValueError(f"Every group needs a verdict and reason in {path.name}.")
    return entries


async def check(run: Path, proposed: dict, verdicts: dict) -> None:
    cfg = config.get_config()
    llm = services.build(cfg)
    try:
        opt = await facts_job.options(llm, cfg, {})
        if opt.model != proposed["chat_model"]:
            raise ValueError("Group check must use the same loaded chat model as the proposal stage.")
        groups = proposed["groups"]
        group_lists = {groupcheck.key(g["lines"]): g["lines"] for g in groups.values()}
        verdict = await groupcheck.check(llm.chat, list(group_lists.values()), await facts_job._slots(llm))
    finally:
        await llm.aclose()
    outcomes, subsets = {}, {}
    for arm, keys in proposed["arms"].items():
        by_story = {}
        for key in dict.fromkeys(keys):
            g = groups[key]
            line_key = groupcheck.key(g["lines"])
            by_story.setdefault(g["story"], {})[line_key] = verdict["groups"][line_key]
        outcomes[arm] = {}
        for key in dict.fromkeys(keys):
            g = groups[key]
            row = {"o": list(dict.fromkeys(x["o"] for x in g["lines"])), "lines": g["lines"]}
            saved = {"v": verdict["v"], "groups": by_story[g["story"]]}
            shown, _ = groupcheck.approve([row], saved)
            lines = shown[0]["lines"] if shown else []
            response = saved["groups"][groupcheck.key(g["lines"])]
            subset = None
            if lines and len(lines) < len(g["lines"]) and verdicts[key]["verdict"] != "right":
                subset = uid(g["story"], lines)
                if subset not in verdicts:
                    subsets[subset] = {"lines": lines}
            outcomes[arm][key] = {"lines": lines, "error": response.get("error"), "subset": subset}
    write(run / "outcomes.json", {"judgments": digest(run / "proposed-verdicts.json"), "arms": outcomes})
    review, blank = sheet(subsets)
    if review:
        write(run / "subset-sheet.json", review)
        write(run / "subset-verdicts.json", blank)


def score(run: Path, proposed: dict, verdicts: dict) -> None:
    checked = read(run / "outcomes.json")
    if checked["judgments"] != digest(run / "proposed-verdicts.json"):
        raise ValueError("The blind verdicts changed after the group check.")
    subset_ids = {o["subset"] for arm in checked["arms"].values() for o in arm.values()
                  if o["subset"] and o["subset"] not in verdicts}
    subsets = read_verdicts(run / "subset-verdicts.json", subset_ids)
    print(f"Article extraction errors: {len(proposed['read_errors'])}")
    for arm, phase in proposed["arms"].items():
        outcomes = checked["arms"][arm]
        keys = set(phase)
        shown = {i for i in keys if outcomes[i]["lines"]}
        links = {(proposed["groups"][i]["story"], *sorted((groupcheck.seen(a), groupcheck.seen(b))))
                 for i in shown for a, b in itertools.combinations(outcomes[i]["lines"], 2) if a["o"] != b["o"]}
        labels = Counter((verdicts | subsets)[outcomes[i]["subset"] or i]["verdict"] for i in shown)
        wrong = (len(shown) - labels["right"]) / max(1, len(shown))
        right = {i for i in keys if verdicts[i]["verdict"] == "right"}
        kept = len(right & shown) / max(1, len(right))
        invalid = sum(list(groupcheck.seen(line)) in proposed["groups"][i]["invalid_source"]
                      for i in shown for line in outcomes[i]["lines"])
        errors = sum(bool(outcomes[i]["error"]) for i in keys)
        ready = len(shown) >= PASS_MARKS["groups"] and len(links) >= PASS_MARKS["links"] and not errors
        blocked = labels["different_story"] > PASS_MARKS["cross_story"] or invalid > PASS_MARKS["invalid_source"]
        passed = wrong <= PASS_MARKS["wrong"] and kept >= PASS_MARKS["right_kept"]
        status = "fail" if blocked else ("pass" if passed else "fail") if ready else "inconclusive"
        print(f"{arm}: {status}, {len(shown)} groups, {len(links)} links, {wrong:.1%} wrong, "
              f"{kept:.1%} right kept, {labels['different_story']} cross-story, "
              f"{invalid} invalid lines, {errors} group-check errors")
    outcomes = checked["arms"]["current"]
    picked = sorted(i for i, o in outcomes.items() if o["lines"])
    review, _ = sheet({i: outcomes[i] for i in random.Random(CUTOFF + "spot").sample(picked, min(25, len(picked)))})
    write(run / "spot-check.json", review)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for action in ("inventory", "pool", "freeze", "propose", "check", "score"):
        command = sub.add_parser(action)
        command.add_argument("db", type=Path)
        if action != "inventory":
            command.add_argument("run", type=Path)
        if action == "freeze":
            command.add_argument("--stories", type=int, required=True)
            command.add_argument("--skip", type=int, default=0, help="stories of this half already drawn by earlier runs")
            command.add_argument("--pool", type=Path, required=True)
            command.add_argument("--split", choices=("dev", "final"), required=True)
            command.add_argument("--set", nargs="*", default=[], metavar="KEY=JSON",
                                 help="settings that ship but differ from the copy's saved ones, e.g. trunc=1500")
    args = parser.parse_args()
    with closing(connect(args.db)) as c:
        if args.action == "inventory":
            pop = Counter(min(n, 6) for _, n in eligible(c, *used_in_development()))
            print("Unused stories by raw outlets (6 means 6+):", dict(sorted(pop.items())))
            return
        run = args.run
        if args.action == "pool":
            run.mkdir(parents=True, exist_ok=True)
            pool = make_pool(c, args.db)
            write(run / "pool.json", pool)
            print(f"{len(pool['dev'])} dev and {len(pool['final'])} final stories")
            return
        fingerprint = frozen(c, args.db)
        if args.action == "freeze":
            pool = read(args.pool)
            if pool["db"] != fingerprint["db"]:
                raise SystemExit("The pool was drawn from another database.")
            ids = pool[args.split][max(0, args.skip):]
            if not 1 <= args.stories <= len(ids):
                raise SystemExit(f"Requested {args.stories} stories, with only {len(ids)} metadata candidates left.")
            run.mkdir(parents=True, exist_ok=True)
            overrides = {k: json.loads(v) for k, v in (s.split("=", 1) for s in args.set)}
            if unknown := set(overrides) - set(fingerprint["settings"]):
                raise SystemExit(f"unknown settings: {sorted(unknown)}")
            write(run / "candidate.json", {**fingerprint, "split": args.split, "overrides": overrides,
                                           "stories": ids[:args.stories]})
            return
        plan = read(run / "candidate.json")
        if any(plan[k] != value for k, value in fingerprint.items()):
            raise SystemExit("Frozen database, code or configuration changed.")
        if args.action == "propose":
            if (run / "proposals.json").exists():
                raise SystemExit("Proposals already exist.")
            asyncio.run(propose(c, run, plan))
        else:
            proposed = read(run / "proposals.json")
            verdicts = read_verdicts(run / "proposed-verdicts.json", set(proposed["groups"]))
            if args.action == "check":
                if (run / "outcomes.json").exists():
                    raise SystemExit("Group-check outcomes already exist.")
                asyncio.run(check(run, proposed, verdicts))
            else:
                score(run, proposed, verdicts)


if __name__ == "__main__":
    main()
