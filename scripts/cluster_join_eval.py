"""Evaluate a CPU-only calibrated story join using stored vectors on frozen copies.

    OPENBLAS_NUM_THREADS=1 python scripts/cluster_join_eval.py

The threshold is selected by story-grouped cross-validation on old labels, after
excluding URLs in the evaluation sets. Only the selected threshold is run on
gold-test and the two sampled sets. The sampled sets cannot establish recall.
The app's matcher is the control and is not changed by the experiment.
"""
from __future__ import annotations

import hashlib
import json
import math
import sqlite3
import sys
import tempfile
from collections import Counter, defaultdict
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]

from cluster_gold import Gold, group, line, score  # noqa: E402

from gz.db import Database  # noqa: E402
from gz.llm import embed  # noqa: E402
from gz.pipeline import cluster  # noqa: E402
from gz.time import parse_iso  # noqa: E402

LABELS = ROOT / "tests/golden/cluster"
TRAIN = ("orig-revised", "added")
HELD_OUT = ("test", "fresh", "added-apart")
THRESHOLDS = (-1.0, -0.5, 0.0, 0.5, 1.0)
CANDIDATE_FLOOR = 0.83
FOLDS = 4


@dataclass
class Article:
    id: int
    folder: str
    title: str
    text: str
    at: datetime
    url: str
    vector: np.ndarray


@dataclass
class Dataset:
    path: Path
    sampled: bool
    articles: list[Article]
    gold: Gold
    model: str


def frozen(path: Path) -> sqlite3.Connection:
    c = sqlite3.connect(f"{path.as_uri()}?mode=ro&immutable=1", uri=True)
    c.row_factory = sqlite3.Row
    return c


def load(name: str) -> Dataset:
    labels = json.loads((LABELS / f"gold-{name}.json").read_text())
    path = ROOT / labels["db"]
    with closing(frozen(path)) as c:
        (model,) = c.execute("SELECT DISTINCT model FROM embeddings").fetchone()
        vectors = embed.load(c, model)
        ids = set(map(int, labels["title_hashes"]))
        subset = None if labels.get("sample") else set(labels.get("articles") or ids)
        rows = c.execute(
            "SELECT a.id, f.folder_id, a.title, a.text, a.summary, a.published_at, a.url "
            "FROM articles a JOIN feeds f ON f.id=a.feed_id ORDER BY a.published_at, a.id"
        )
        articles = [Article(i, folder, title, text or summary, parse_iso(at), url, vectors[i])
                    for i, folder, title, text, summary, at, url in rows
                    if i in vectors and (subset is None or i in subset)]
    gold = Gold(labels, [a.id for a in articles if a.id in ids], {a.id: a.folder for a in articles})
    return Dataset(path, bool(labels.get("sample")), articles, gold, model)


class Candidates:
    def __init__(self, articles: list[Article]):
        self.members: dict[str, list[Article]] = defaultdict(list)
        self.stories: dict[str, cluster._Story] = {}
        self.docs = cluster.tfidf({a.id: cluster.words(a.title, a.text) for a in articles})
        self.headlines = cluster.tfidf({a.id: cluster.words(a.title, "") for a in articles})
        self.entities = {a.id: cluster.entities(a.title, a.text) for a in articles}
        self.frequency = Counter(e for ents in self.entities.values() for e in ents)

    def add(self, story: str, a: Article) -> None:
        s = self.stories.get(story)
        if s is None:
            s = self.stories[story] = cluster._Story(story, a.folder, None, 0, a.at, a.at, set())
        s.add(a.vector, a.at, self.entities[a.id], self.docs[a.id])
        self.members[story].append(a)

    def near(self, a: Article) -> list[tuple[float, str, tuple]]:
        headline, doc, entities = self.headlines[a.id], self.docs[a.id], self.entities[a.id]
        results = []
        for sid, story in self.stories.items():
            if story.folder != a.folder:
                continue
            gap = cluster._gap_h(a.at, story)
            shared = entities & story.ents
            if gap > cluster.MAX_GAP_H or not shared:
                continue
            centroid = float(a.vector @ story.centroid)
            words = story.word_cosine(doc)
            baseline = centroid + cluster.LEX_WEIGHT * words
            if baseline < CANDIDATE_FLOOR:
                continue
            members = self.members[sid]
            closest_headline = max(sum(v * self.headlines[b.id].get(word, 0.0)
                                       for word, v in headline.items()) for b in members)
            closest_member = max(float(a.vector @ b.vector) for b in members)
            rare = max(math.log1p(len(self.docs) / self.frequency[e]) for e in shared)
            features = (centroid, closest_member, words, len(shared) / len(entities | story.ents),
                        rare, gap, math.log1p(story.n), closest_headline)
            results.append((baseline, sid, features))
        return sorted(results, reverse=True)


def examples(data: Dataset, excluded: set[str]) -> list[tuple]:
    gold = data.gold
    articles = [a for a in data.articles if a.id in gold.story and a.url not in excluded]
    candidates = Candidates(articles)
    out = []
    for a in articles:
        if cluster.stands_alone(a.title):
            continue
        correct = gold.story[a.id]
        for _, story, features in candidates.near(a)[:8]:
            family = gold.group(a.id)
            other = gold.umbrella.get(story, story)
            if story == correct or family != other:
                out.append((features, story == correct, family, other))
        candidates.add(correct, a)
    return out


@dataclass
class Calibration:
    center: np.ndarray
    scale: np.ndarray
    weights: np.ndarray

    def score(self, features: tuple) -> float:
        return float(self.weights[0] + ((np.array(features) - self.center) / self.scale) @ self.weights[1:])


def fit(rows: list[tuple]) -> Calibration:
    x = np.array([r[0] for r in rows])
    y = np.array([r[1] for r in rows], dtype=float)
    center, scale = x.mean(axis=0), x.std(axis=0)
    scale[scale < 1e-6] = 1
    x = np.column_stack((np.ones(len(x)), (x - center) / scale))
    weights = np.zeros(x.shape[1])
    for _ in range(300):
        estimated = 1 / (1 + np.exp(-x @ weights))
        weights -= 0.15 * (x.T @ (estimated - y) / len(x) + 0.005 * weights)
    return Calibration(center, scale, weights)


def fold(key: str) -> int:
    return hashlib.sha256(key.encode()).digest()[0] % FOLDS


def threshold(rows: list[tuple]) -> float | None:
    predictions = []
    for i in range(FOLDS):
        training = [r for r in rows if fold(r[2]) != i and fold(r[3]) != i]
        check = [r for r in rows if fold(r[2]) == i and fold(r[3]) == i]
        model = fit(training)
        predictions.extend((model.score(features), correct) for features, correct, *_ in check)
    choices = []
    for t in THRESHOLDS:
        tp = sum(s >= t and y for s, y in predictions)
        fp = sum(s >= t and not y for s, y in predictions)
        missed = sum(s < t and y for s, y in predictions)
        precision = tp / max(1, tp + fp)
        recall = tp / max(1, tp + missed)
        f1 = 2 * tp / max(1, 2 * tp + fp + missed)
        print(f"tuning threshold {t:4.1f}: P {precision:.3f} R {recall:.3f} F1 {f1:.3f}")
        if precision >= 0.95:
            choices.append((f1, t))
    return max(choices)[1] if choices else None


def calibrated(articles: list[Article], model: Calibration, minimum: float) -> dict[int, str]:
    candidates = Candidates(articles)
    predicted = {}
    for a in articles:
        alone = cluster.stands_alone(a.title)
        ranked = [(model.score(features), base, sid) for base, sid, features in candidates.near(a)] if not alone else []
        best = max(ranked, default=None)
        sid = best[2] if best and best[0] >= minimum else f"s{a.id}"
        predicted[a.id] = sid
        if not alone:
            candidates.add(sid, a)
    return predicted


def control(data: Dataset) -> dict[int, str]:
    vectors = {a.id: a.vector for a in data.articles}
    with tempfile.TemporaryDirectory(prefix="gz-join-eval-") as tmp:
        path = Path(tmp) / "group.db"
        with closing(frozen(data.path)) as source, closing(sqlite3.connect(path)) as target:
            source.backup(target)
        with closing(Database(path)) as db:
            with db.tx() as c:
                c.execute("DELETE FROM story_articles")
                c.execute("DELETE FROM stories")
                c.execute("DELETE FROM articles WHERE id NOT IN (SELECT value FROM json_each(?))",
                          (json.dumps(list(vectors)),))
                c.execute("UPDATE articles SET waiting=1")
            return group(db, vectors, cluster.Params())


def main() -> None:
    trials = {name: load(name) for name in HELD_OUT}
    exclusion = {a.url for d in trials.values() for a in d.articles if a.id in d.gold.story}
    training = [load(name) for name in TRAIN]
    if len({d.model for d in [*training, *trials.values()]}) != 1:
        raise SystemExit("The stored embedding models differ.")
    rows = [r for d in training for r in examples(d, exclusion)]
    print(f"{len(rows)} training pairs, {sum(r[1] for r in rows)} positive", flush=True)
    minimum = threshold(rows)
    if minimum is None:
        print("No tuning threshold reached 0.95 precision. No held-out prediction run.")
        return
    model = fit(rows)
    print(f"Frozen threshold: {minimum:.1f}", flush=True)
    for name, data in trials.items():
        base = score(data.gold, control(data))
        candidate = score(data.gold, calibrated(data.articles, model, minimum))
        if data.sampled:
            print(f"{name}: labelled-frame precision {base['precision']:.3f} → {candidate['precision']:.3f}, "
                  f"grab-bags {len(base['grab_bags'])} → {len(candidate['grab_bags'])}; sample cannot score recall.",
                  flush=True)
        else:
            print(line(f"{name} control", base), flush=True)
            print(line(f"{name} calibrated", candidate), flush=True)


if __name__ == "__main__":
    main()
