"""Score story grouping on real articles against hand labels (tests/golden/cluster/gold-*.json).

It groups a throwaway copy of the labelled database from scratch with the app's own clustering code
(gz/pipeline/cluster.py), in publish order, so what is scored is what the app would do: folders kept apart.
Results recorded before 2026-11-25 were scored with folders combined. Everything is
printed twice: with true stories as labelled, and with each folder's part of a story as a true story of its own
(the app never joins across folders; the pass marks use this one, the user, 2026-11-25). Files of sampled labels (gold-added*, gold-fresh) are refused: see
scripts/cluster_sample.py.

    uv run python scripts/cluster_gold.py tests/golden/cluster/gold-corpus.json          # today's defaults
    uv run python scripts/cluster_gold.py LABELS --sim 0.78 0.88 0.9                    # other thresholds
    uv run python scripts/cluster_gold.py LABELS --old                                  # also the old live setting
    uv run python scripts/cluster_gold.py LABELS --before-fix                           # also without the 2026-11-25 rules
    uv run python scripts/cluster_gold.py LABELS --detail                               # mixed and split stories
    uv run python scripts/cluster_gold.py LABELS --review                               # labels as a sheet (no server)

Needs the embed server. What the numbers mean (singletons are not rewarded):
  precision  for each article put in a story with others: the share of that story that belongs with it
  recall     for each article of a true story of 2+: the share of its true story that landed with it
  grab-bags  predicted stories of 4+ where under half belong to the commonest true story
Pairs of articles from different stories under one "umbrella" count neither way; "unsure" ones are not scored.
"""
from __future__ import annotations

import argparse
import asyncio
import collections
import json
import re
import sqlite3
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REVIEWS = ROOT / "tests" / "golden" / "reviews"
OLD_SIM = 0.88
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from golden_text import fingerprint  # noqa: E402

from gz import repo  # noqa: E402
from gz.config import get_config  # noqa: E402
from gz.db import Database  # noqa: E402
from gz.llm import embed, services  # noqa: E402
from gz.pipeline import cluster  # noqa: E402


class Gold:
    def __init__(self, labels: dict, ids: list[int], folders: dict[int, str] | None = None):
        """With `folders` ({article: folder}), each folder's part of a story, and of an umbrella, is its own."""
        self.unsure = set(labels["unsure"])
        story = {i: k for k, v in labels["stories"].items() for i in v}
        umbrella = {k: u for u, ks in labels["umbrellas"].items() for k in ks}
        # every other article, and every roundup, is a story of its own
        self.story, self.umbrella = {}, {}
        for i in ids:
            if i in self.unsure:
                continue
            key = story.get(i, f"#{i}")
            part = f"{folders[i]}/" if folders else ""
            self.story[i] = part + key
            if key in umbrella:
                self.umbrella[part + key] = part + umbrella[key]
        self.size = collections.Counter(self.story.values())

    def relation(self, a: int, b: int) -> int | None:
        """1 same story, 0 different stories, None counts neither way (same umbrella)."""
        x, y = self.story[a], self.story[b]
        if x == y:
            return 1
        return None if self.umbrella.get(x) and self.umbrella.get(x) == self.umbrella.get(y) else 0

    def group(self, a: int) -> str:
        return self.umbrella.get(self.story[a], self.story[a])


def score(gold: Gold, predicted: dict[int, str]) -> dict:
    clusters: dict[str, list[int]] = collections.defaultdict(list)
    for a, c in predicted.items():
        if a in gold.story:
            clusters[c].append(a)
    precision, recall, mixed = [], [], []
    tp = fp = 0
    for members in clusters.values():
        if len(members) >= 2:
            for a in members:
                judged = [gold.relation(a, b) for b in members if gold.relation(a, b) is not None]
                precision.append(sum(judged) / len(judged))
            for i, a in enumerate(members):
                for b in members[i + 1:]:
                    r = gold.relation(a, b)
                    tp += r == 1
                    fp += r == 0
        if len(members) >= 4:
            top = collections.Counter(gold.group(a) for a in members).most_common(1)[0]
            if top[1] * 2 < len(members):
                mixed.append(sorted(members))
    where = {a: c for c, members in clusters.items() for a in members}
    for a, s in gold.story.items():
        if gold.size[s] >= 2 and a in where:
            recall.append(sum(gold.story[b] == s for b in clusters[where[a]]) / gold.size[s])
    pairs = sum(n * (n - 1) // 2 for n in gold.size.values())
    mean = lambda v: sum(v) / len(v) if v else 0.0  # noqa: E731
    p, r = mean(precision), mean(recall)
    return {"precision": p, "recall": r, "f": 2 * p * r / (p + r) if p + r else 0.0, "pair_precision": tp / (tp + fp) if tp + fp else 1.0,
            "pair_recall": tp / pairs if pairs else 1.0, "stories_2plus": sum(len(m) >= 2 for m in clusters.values()),
            "largest": max(map(len, clusters.values())), "grab_bags": mixed, "clusters": clusters}


def header() -> str:
    return (f"{'grouping':34} {'precision':>9} {'recall':>7} {'F':>6} {'pair P':>7} {'pair R':>7} {'stories 2+':>10} "
            f"{'largest':>7} {'grab-bags':>9}")


def line(name: str, s: dict) -> str:
    return (f"{name:34} {s['precision']:>9.3f} {s['recall']:>7.3f} {s['f']:>6.3f} {s['pair_precision']:>7.3f} "
            f"{s['pair_recall']:>7.3f} {s['stories_2plus']:>10} {s['largest']:>7} {len(s['grab_bags']):>9}")


def copy_of(labels: dict, out: Path) -> Database:
    """A throwaway copy of the labelled database with no stories. Refuses a database the labels don't fit."""
    src = sqlite3.connect(f"file:{(ROOT / labels['db']).resolve()}?mode=ro", uri=True)
    titles = dict(src.execute("SELECT id, title FROM articles"))
    wrong = [i for i, h in labels["title_hashes"].items() if fingerprint(titles.get(int(i))) != h]
    if wrong:
        raise SystemExit(f"{labels['db']} is not the database these labels were made on (articles {wrong[:5]}...)")
    dst = sqlite3.connect(out)
    src.backup(dst)
    # vectors too: a live database holds some made from text that has since changed
    for table in ("story_facts", "story_events", "facts", "story_articles", "stories", "embeddings"):
        dst.execute(f"DELETE FROM {table}")
    if ids := labels.get("articles"):  # labels may cover only some articles: group just those
        dst.execute(f"DELETE FROM articles WHERE id NOT IN ({','.join('?' * len(ids))})", ids)
    dst.commit()
    dst.close()
    src.close()
    db = Database(out)
    with db.tx() as c:
        repo.drop_page_furniture(c)  # what the app's full-text stage does before anything is embedded
    return db


async def embedded(db: Database) -> tuple[list[int], dict]:
    llm = services.build(get_config())
    st = await llm.embed_client.status()
    if not st.ok:
        raise SystemExit(f"embed server {llm.embed_client.base} is {st.state}: scripts/llama.sh start embed")
    ids = [r[0] for r in db.conn.execute("SELECT id FROM articles ORDER BY id")]
    await llm.embedder.ensure(db, ids)
    vecs = embed.load(db.conn, llm.embedder.model)
    await llm.aclose()
    return ids, vecs


def group(db: Database, vecs: dict, p: cluster.Params) -> dict[int, str]:
    with db.tx() as c:
        for table in ("story_articles", "story_events", "stories"):
            c.execute(f"DELETE FROM {table}")
        cluster.cluster_new(c, vecs, p)
    return dict(db.conn.execute("SELECT article_id, story_id FROM story_articles").fetchall())


def group_merged(db: Database, vecs: dict, p: cluster.Params, sim: float, horizon: float, rare: float
                 ) -> tuple[dict[int, str], int]:
    """The app's grouping, then the reconciling pass (cluster.merge_candidates / apply_merge) over all of it."""
    group(db, vecs, p)
    with db.tx() as c:
        merges = cluster.merge_candidates(c, vecs, sim=sim, horizon_h=horizon, rare=rare)
        for m in merges:
            cluster.apply_merge(c, m)
    return dict(db.conn.execute("SELECT article_id, story_id FROM story_articles").fetchall()), len(merges)


def group_old(db: Database, vecs: dict) -> dict[int, str]:
    """The live setting before the retune: within each folder, cosine to the story's average only, join at
    OLD_SIM, no roundup rule. Entity/time check and window as they are now (they did not change)."""
    was = cluster.LEX_WEIGHT, cluster.stands_alone
    cluster.LEX_WEIGHT, cluster.stands_alone = 0.0, lambda title: False
    try:
        return group(db, vecs, cluster.Params(sim=OLD_SIM))
    finally:
        cluster.LEX_WEIGHT, cluster.stands_alone = was


def group_before_fix(db: Database, vecs: dict) -> dict[int, str]:
    """Today's method without the shopping-post and recurring-column rules (3a33cfb's title rules)."""
    was = cluster._SHOPPING, cluster._RECURRING
    cluster._SHOPPING = cluster._RECURRING = re.compile(r"(?!)")  # matches nothing
    try:
        return group(db, vecs, cluster.Params())
    finally:
        cluster._SHOPPING, cluster._RECURRING = was


def detail(gold: Gold, s: dict, db: Database) -> None:
    title = dict(db.conn.execute("SELECT id, title FROM articles").fetchall())
    for members in sorted(s["clusters"].values(), key=len, reverse=True):
        groups = collections.Counter(gold.group(a) for a in members)
        if len(members) >= 4 and len(groups) > 1:
            print(f"\nmixed story of {len(members)}: " + ", ".join(f"{k} x{n}" for k, n in groups.most_common(6)))
            for a in [a for a in members if gold.group(a) != groups.most_common(1)[0][0]][:8]:
                print(f"    stray {a}: {title[a][:100]}")
    where = {a: c for c, m in s["clusters"].items() for a in m}
    print("\nlarger true stories and the pieces they ended up in:")
    stories: dict[str, list[int]] = collections.defaultdict(list)
    for a, k in gold.story.items():
        if gold.size[k] >= 4:
            stories[k].append(a)
    for k, members in sorted(stories.items(), key=lambda kv: -len(kv[1])):
        pieces = sorted(collections.Counter(where[a] for a in members).values(), reverse=True)
        print(f"    {k:22} {len(members):>3} articles -> {pieces[:10]}")


def write_review(labels: dict, path: Path) -> None:
    """The labels with their headlines, to check by eye: cluster-<labels>-REVIEW.md in tests/golden/reviews/.
    The headlines come from the labelled database, which is local-only; the sheet is not tracked."""
    src = sqlite3.connect(f"file:{(ROOT / labels['db']).resolve()}?mode=ro", uri=True)
    t = {i: title for i, title in src.execute("SELECT id, title FROM articles")}
    src.close()
    under = {k: u for u, ks in labels["umbrellas"].items() for k in ks}
    out = [f"# Grouping labels: {path.stem}", "", labels["about"], "",
           "**What to check:** does every headline in a story belong to it (its main subject reports, reacts to or "
           "follows from an event in it)? Are two listed stories really one, or one really two? Is anything marked "
           "unscored actually clear? Articles not listed anywhere are stories of their own."]
    for key, ids in sorted(labels["stories"].items(), key=lambda kv: (-len(kv[1]), kv[0])):
        if len(ids) < 2:
            continue
        tag = f" (umbrella: {under[key]})" if key in under else ""
        out += ["", f"## {key}: {len(ids)} articles{tag}", ""] + [f"- [ ] {i}: {t[i]}" for i in ids]
    for name, key in (("Roundups (belong to no story)", "roundups"), ("Arguable, left out of scoring", "unsure")):
        out += ["", f"## {name}", ""] + [f"- [ ] {i}: {t[i]}" for i in labels[key]]
    target = REVIEWS / f"cluster-{path.stem}-REVIEW.md"
    target.write_text("\n".join(out) + "\n")
    print(f"wrote {target}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("labels")
    ap.add_argument("--sim", type=float, nargs="*", help="thresholds to score (default: the app's default)")
    ap.add_argument("--detail", action="store_true")
    ap.add_argument("--old", action="store_true", help="also score the live setting from before the retune")
    ap.add_argument("--review", action="store_true", help="write the labels as a readable sheet")
    ap.add_argument("--before-fix", action="store_true", help="also score without the 2026-11-25 title rules")
    ap.add_argument("--merge", action="store_true", help="also score the reconciling pass")
    ap.add_argument("--merge-sim", type=float, nargs="*", default=[cluster.MERGE_SIM])
    ap.add_argument("--merge-horizon", type=float, nargs="*", default=[cluster.MERGE_HORIZON_H])
    ap.add_argument("--merge-rare", type=float, nargs="*", default=[cluster.MERGE_RARE])
    args = ap.parse_args()
    labels = json.loads(Path(args.labels).read_text())
    if args.review:
        write_review(labels, Path(args.labels))
        return
    if drawn := labels.get("sample"):  # labels of a sample of one grouping's stories: other groupings can't be compared
        raise SystemExit(f"{args.labels} labels only a sample of predicted stories, so it says nothing about recall.\n"
                         f"Its precision: uv run python scripts/cluster_sample.py score tests/golden/cluster/{drawn} "
                         f"{args.labels}")
    with tempfile.TemporaryDirectory() as d:
        db = copy_of(labels, Path(d) / "eval.db")
        ids, vecs = asyncio.run(embedded(db))
        folders = dict(db.conn.execute("SELECT a.id, f.folder_id FROM articles a JOIN feeds f ON f.id=a.feed_id"))
        runs: list[tuple[str, dict[int, str]]] = []
        if args.old:
            runs.append((f"old live setting, sim {OLD_SIM}", group_old(db, vecs)))
        if args.before_fix:
            runs.append(("before the fix (3a33cfb)", group_before_fix(db, vecs)))
        for sim in args.sim or [cluster.Params().sim]:
            runs.append((f"app code, sim {sim:.3f}", group(db, vecs, cluster.Params(sim=sim))))
        if args.merge:
            for ms in args.merge_sim:
                for mh in args.merge_horizon:
                    for mr in args.merge_rare:
                        predicted, n = group_merged(db, vecs, cluster.Params(), ms, mh, mr)
                        mixed = {s for s in set(predicted.values())
                                 if len({folders[a] for a, x in predicted.items() if x == s}) > 1}
                        runs.append((f"+merge {ms:.3f}/{mh:.0f}h/rare{mr:g} ({n}{', MIXED' if mixed else ''})", predicted))
        print(f"{len(ids)} articles")
        for title, gold in (("stories as labelled (one story may span folders)", Gold(labels, ids)),
                            ("each folder's part of a story counted as its own story (the pass marks use this)",
                             Gold(labels, ids, folders))):
            print(f"\n{title}: {sum(n >= 2 for n in gold.size.values())} true stories of 2+\n{header()}")
            for name, predicted in runs:
                s = score(gold, predicted)
                print(line(name, s))
                if args.detail and name.startswith("app code"):
                    detail(gold, s, db)


if __name__ == "__main__":
    main()
