"""Story grouping with an optional grouping model (config `[grouping]`), in place of cluster.cluster_new.

Same order and same promises as cluster.py: oldest first, each article joins a story in its folder and window or
starts one, and assigned articles never move. What differs is the score. Each article is compared with the closest
articles of the nearby stories, pair by pair: vectors, shared words and names (rare ones count more), numbers, the
time between them, and how crowded their topic is. A story's score is the mean of its three best pairs.

`pairs.npz` in the model's folder holds the pair score's numbers, the bar, and the name its vectors are kept under.
"""
from __future__ import annotations

import math
import re
import sqlite3
from collections import Counter
from collections.abc import Iterable, Mapping
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np

from .. import repo
from ..time import parse_iso, to_iso
from . import cluster

NEAR = 40        # the closest articles whose stories are looked at
PER_STORY = 6    # the articles of each compared
BEST = 3         # the pairs a story is scored by
NAME_CHARS = 600
_NUM = re.compile(r"\b\d[\d,.]*\b")

# Several headlines in one title: each part is a headline of its own, or a market column lists its subjects.
_VERB = re.compile(r"\b(?:is|are|was|were|has|have|will|to|says?|said|\w{3,}(?:s|ed))\b")
_COLUMN = re.compile(r"\|\s*(?:morning|evening|daily|weekly)\b", re.I)
# Posts repeated under one title, or one title and a date.
_REPEATED = re.compile(r"^open thread\b|^latest news bulletin\b|\bnews quiz\b", re.I)


def _digest(title: str) -> bool:
    if _COLUMN.search(title) and len(re.split(r",\s+|\s+and\s+", _COLUMN.split(title)[0])) >= 3:
        return True
    parts = [p.strip() for p in re.split(r",\s+(?:and\s+|plus\s+)?|\s+\|\s+", title)]
    if len(parts) < 3 or any(len(p.split()) < 3 for p in parts):
        return False
    return all(p[:1].isupper() and _VERB.search(" ".join(p.split()[1:])) for p in parts)


def stands_alone(title: str) -> bool:
    return cluster.stands_alone(title) or bool(_REPEATED.search(title)) or _digest(title)


class Score:
    def __init__(self, file: Path):
        with np.load(file, allow_pickle=False) as z:
            self.name, self.prefix, self.bar = str(z["name"]), str(z["prefix"]), float(z["bar"])
            self._mean, self._scale, self._w1, self._b1, self._w2, self._b2 = (
                z[k] for k in ("mean", "scale", "w1", "b1", "w2", "b2"))

    def __call__(self, x: np.ndarray) -> np.ndarray:
        h = (x[None] - self._mean[:, None]) / self._scale[:, None] @ self._w1.transpose(0, 2, 1) + self._b1[:, None]
        t = (h / math.sqrt(2)) ** 2   # GELU, with a close form of erf
        h = .5 * h * (1 + np.sign(h) * np.sqrt(1 - np.exp(-t * (4 / np.pi + .147 * t) / (1 + .147 * t))))
        return (np.einsum("mij,mj->mi", h, self._w2) + self._b2[:, None]).mean(0)


def _dot(a: Mapping[str, float], b: Mapping[str, float]) -> float:
    if len(b) < len(a):
        a, b = b, a
    return sum(v * b[w] for w, v in a.items() if w in b)


class _Articles:
    """The articles in play. How rare a name is, and how crowded a topic, is counted among them."""

    def __init__(self, rows: Mapping[int, sqlite3.Row], vectors: Mapping[int, np.ndarray]):
        self.rows = rows
        self.ids = [i for i in rows if i in vectors]
        self.at_row = {i: x for x, i in enumerate(self.ids)}
        self.vecs = np.stack([vectors[i] for i in self.ids]).astype(np.float32)
        self.folder = np.array([rows[i]["folder_id"] for i in self.ids])
        text = {i: r["text"] or r["summary"] or "" for i, r in rows.items()}
        self.words = cluster.tfidf({i: cluster.words(r["title"], text[i]) for i, r in rows.items()})
        self.title_words = cluster.tfidf({i: Counter(w for w in cluster._LEX.findall(r["title"].lower())
                                                     if w not in cluster.LEX_STOP) for i, r in rows.items()})
        self.heads = {i: cluster._keys(cluster.entities(r["title"])) for i, r in rows.items()}
        self.names = {i: cluster._keys(cluster.entities(r["title"], text[i], NAME_CHARS)) for i, r in rows.items()}
        self.nums = {i: set(_NUM.findall(f"{r['title']} {text[i][:NAME_CHARS]}")) for i, r in rows.items()}
        self.hours = {i: parse_iso(r["published_at"]).timestamp() / 3600 for i, r in rows.items()}
        seen = Counter(w for i in rows for w in self.names[i] | self.heads[i])
        top = math.log(len(rows) + 1)
        self.rare = {w: math.log((len(rows) + 1) / (n + 1)) / top for w, n in seen.items()}
        self.crowd = dict(zip(self.ids, self._crowding().tolist(), strict=True))

    def _crowding(self) -> np.ndarray:
        """Each article's mean similarity to its ten closest in the folder."""
        out = np.zeros(len(self.ids))
        for f in set(self.folder.tolist()):
            where = np.nonzero(self.folder == f)[0]
            k = min(10, len(where) - 1)
            if k < 1:
                continue
            v = self.vecs[where]
            for x in range(0, len(where), 1024):
                close = v[x:x + 1024] @ v.T
                close[np.arange(len(close)), np.arange(x, x + len(close))] = -1
                out[where[x:x + 1024]] = np.partition(close, -k, axis=1)[:, -k:].mean(1)
        return out

    def pair(self, a: int, b: int, cos: float) -> tuple[float, ...]:
        heads, names = self.heads[a] & self.heads[b], self.names[a] & self.names[b]
        x, y = self.crowd[a], self.crowd[b]
        return (cos, _dot(self.words[a], self.words[b]), _dot(self.title_words[a], self.title_words[b]),
                sum(map(self.rare.__getitem__, heads)), sum(map(self.rare.__getitem__, names)),
                len(heads), min(len(names), 10),
                min(abs(self.hours[a] - self.hours[b]), 96) / 24, 2 * cos - x - y, min(x, y), max(x, y),
                min(len(self.nums[a] & self.nums[b]), 5), float(self.rows[a]["feed_id"] == self.rows[b]["feed_id"]))


def cluster_new(c: sqlite3.Connection, vectors: Mapping[int, np.ndarray], p: cluster.Params, score: Score,
                article_ids: Iterable[int] | None = None) -> cluster.Result:
    """Assign every unassigned article (or those in `article_ids`) to a story. Writes to the DB."""
    cols = "a.id, a.title, a.text, a.summary, a.published_at, a.feed_id, f.folder_id"
    todo = c.execute(f"SELECT {cols} FROM articles a JOIN feeds f ON f.id=a.feed_id "
                     "WHERE a.waiting=1 ORDER BY a.published_at, a.id").fetchall()
    if article_ids is not None:
        keep = set(article_ids)
        todo = [r for r in todo if r["id"] in keep]
    res = cluster.Result(no_vector=[r["id"] for r in todo if r["id"] not in vectors])
    todo = [r for r in todo if r["id"] in vectors]
    if not todo:
        return res
    window = timedelta(hours=p.window_h)
    # Both the stored score and the displayed threshold use the same scale.
    rule = {"method": "pairs", "join_score": 1 / (1 + math.exp(-score.bar)), "window_h": p.window_h}
    since = to_iso(parse_iso(todo[0]["published_at"]) - window)
    rows = c.execute(f"SELECT s.id sid, {cols} FROM stories s CROSS JOIN story_articles sa ON sa.story_id=s.id "
                     "CROSS JOIN articles a ON a.id=sa.article_id CROSS JOIN feeds f ON f.id=a.feed_id "
                     "WHERE s.last_at >= ? ORDER BY a.published_at, a.id", (since,)).fetchall()
    arts = _Articles({r["id"]: r for r in (*rows, *todo)}, vectors)
    story_of = np.full(len(arts.ids), -1)   # each article's story, as a place in `ids`
    ids: list[str] = []
    spans: list[tuple[datetime, datetime]] = []
    place: dict[str, int] = {}
    closed: set[str] = set()   # stories started by a page that stands alone

    def put(sid: str, aid: int, at: datetime) -> None:
        if sid not in place:
            place[sid] = len(ids)
            ids.append(sid)
            spans.append((at, at))
        k = place[sid]
        spans[k] = min(spans[k][0], at), max(spans[k][1], at)
        if aid in arts.at_row:
            story_of[arts.at_row[aid]] = k

    for r in rows:
        if r["sid"] not in place and r["sid"] not in closed and stands_alone(r["title"]):
            closed.add(r["sid"])
        if r["sid"] not in closed:
            put(r["sid"], r["id"], parse_iso(r["published_at"]))

    def best_story(aid: int, folder: str, at: datetime) -> tuple[int, float] | None:
        cos = arts.vecs @ arts.vecs[arts.at_row[aid]]
        near = np.nonzero((story_of >= 0) & (arts.folder == folder))[0]
        near = near[np.argsort(-cos[near], kind="stable")]
        # Count only articles of eligible stories toward NEAR. A busy story outside the
        # window can otherwise consume every place before we consider a recent match.
        found: dict[int, list[int]] = {}
        start, end = at - window, at + window
        eligible = 0
        # Keep collecting each candidate's closest members after the shortlist closes.
        for x, k in zip(near.tolist(), story_of[near].tolist(), strict=True):
            if eligible < NEAR:
                first, last = spans[k]
                if last < start or first > end:
                    continue
                eligible += 1
                group = found.setdefault(k, [])
            else:
                group = found.get(k)
            if group is not None and len(group) < PER_STORY:
                group.append(x)
        pairs = [(k, x) for k, g in found.items() for x in g]
        if not pairs:
            return None
        got: dict[int, list[float]] = {}
        z = score(np.array([arts.pair(aid, arts.ids[x], float(cos[x])) for _, x in pairs], np.float32))
        for (k, _), v in zip(pairs, z, strict=True):
            got.setdefault(k, []).append(float(v))
        return max(((k, sum(sorted(v)[-BEST:]) / min(len(v), BEST)) for k, v in got.items()), key=lambda t: t[1])

    for r in todo:
        aid, at = r["id"], parse_iso(r["published_at"])
        alone = stands_alone(r["title"])
        best = None if alone else best_story(aid, r["folder_id"], at)
        if best and best[1] >= score.bar:
            sid, sim = ids[best[0]], 1 / (1 + math.exp(-best[1]))   # kept as a share from 0 to 1
            repo.add_to_story(c, sid, aid, at, sim=round(sim, 4), rule=rule)
            res.joined.append((aid, sid, sim))
        else:
            sid = f"s{aid}"
            repo.create_story(c, sid, r["folder_id"], at)
            repo.add_to_story(c, sid, aid, at, sim=None)
            res.created.append(sid)
        if not alone:
            put(sid, aid, at)
    return res
