"""Incremental story clustering. No LLM: embeddings from the embed server, then numpy.

Each unassigned article (oldest first) joins the most similar existing story in its folder (when
clustering per folder) whose articles fall inside the rolling window, if
  1. cosine(article, story centroid) >= sim, and
  2. the sanity check passes (when enabled): the article shares at least one named entity with the
     story and lies within 36 h of it.
Otherwise it starts a new story "s<article id>". Assigned articles never move, so story IDs are stable
across runs. Stories are never merged or split silently; a refused join is logged as a story event.

"Named entity" without an LLM: capitalized tokens (and acronyms/numbers with letters) from the headline
and the opening of the text, lower-cased, minus stopwords and generic headline words. Title Case
headlines make this generous, which is fine: the check only refuses joins that share *nothing*.
"""
from __future__ import annotations

import re
import sqlite3
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from itertools import combinations

import numpy as np

from .. import repo
from ..time import parse_iso, to_iso
from .text import STOP

MAX_GAP_H = 36
GENERIC = frozenset("""a an the this that these those it its he she they we you i his her their our my your
mr mrs ms dr st new news live update updates breaking watch video photos opinion analysis report reports exclusive
how why what when where who which while after before as at by for from in into of on over to with without about
and or but not no yes says said say will would could should may might can just more most first last
monday tuesday wednesday thursday friday saturday sunday today tonight yesterday week year
january february march april may june july august september october november december""".split())
_ENT = re.compile(r"\b(?:[A-Z][A-Za-z0-9'’.\-]*[A-Za-z0-9]|[A-Z])\b|\b[0-9]+[A-Za-z]+[A-Za-z0-9]*\b")


def entities(title: str, text: str = "", text_chars: int = 400) -> set[str]:
    out = set()
    for tok in _ENT.findall(f"{title}\n{(text or '')[:text_chars]}"):
        t = re.sub(r"['’]s$", "", tok).strip(".").lower()
        if len(t) >= 2 and t not in GENERIC and t not in STOP:
            out.add(t)
    return out


@dataclass
class Params:
    sim: float = 0.78
    window_h: float = 72
    per_folder: bool = True
    sanity: bool = True
    max_gap_h: float = MAX_GAP_H

    @classmethod
    def from_settings(cls, s: Mapping) -> Params:
        return cls(sim=float(s.get("sim", 0.78)), window_h=float(s.get("window", 72)),
                   per_folder=bool(s.get("perFolder", True)), sanity=bool(s.get("sanity", True)))


@dataclass
class _Story:
    id: str
    folder: str
    vsum: np.ndarray | None
    n: int
    first: datetime
    last: datetime
    ents: set[str]

    def centroid(self) -> np.ndarray | None:
        if self.vsum is None or self.n == 0:
            return None
        nrm = np.linalg.norm(self.vsum)
        return self.vsum / nrm if nrm else None

    def add(self, v: np.ndarray | None, at: datetime, ents: set[str]) -> None:
        if v is not None:
            self.vsum = v.copy() if self.vsum is None else self.vsum + v
            self.n += 1
        self.first, self.last = min(self.first, at), max(self.last, at)
        self.ents |= ents


@dataclass
class Result:
    joined: list[tuple[int, str, float]] = field(default_factory=list)    # (article, story, sim)
    created: list[str] = field(default_factory=list)
    refused: list[dict] = field(default_factory=list)
    no_vector: list[int] = field(default_factory=list)


def _gap_h(at: datetime, s: _Story) -> float:
    if s.first <= at <= s.last:
        return 0.0
    return min(abs((at - s.first).total_seconds()), abs((at - s.last).total_seconds())) / 3600


def cluster_new(c: sqlite3.Connection, vectors: Mapping[int, np.ndarray], p: Params,
                article_ids: Iterable[int] | None = None) -> Result:
    """Assign every unassigned article (or those in `article_ids`) to a story. Writes to the DB."""
    q = ("SELECT a.id, a.title, a.text, a.published_at, f.folder_id FROM articles a JOIN feeds f ON f.id=a.feed_id "
         "LEFT JOIN story_articles sa ON sa.article_id=a.id WHERE sa.story_id IS NULL ORDER BY a.published_at, a.id")
    todo = c.execute(q).fetchall()
    if article_ids is not None:
        keep = set(article_ids)
        todo = [r for r in todo if r["id"] in keep]
    res = Result()
    if not todo:
        return res
    window = timedelta(hours=p.window_h)
    t0 = parse_iso(todo[0]["published_at"]) - window
    # existing stories with articles in the window
    stories: dict[str, _Story] = {}
    rows = c.execute("SELECT s.id, s.folder_id, a.id aid, a.title, a.text, a.published_at FROM stories s "
                     "JOIN story_articles sa ON sa.story_id=s.id JOIN articles a ON a.id=sa.article_id "
                     "WHERE s.last_at >= ? ORDER BY a.published_at, a.id", (to_iso(t0),)).fetchall()
    for r in rows:
        at = parse_iso(r["published_at"])
        s = stories.get(r["id"])
        if s is None:
            s = stories[r["id"]] = _Story(r["id"], r["folder_id"], None, 0, at, at, set())
        s.add(vectors.get(r["aid"]), at, entities(r["title"], r["text"]))

    for r in todo:
        aid, at = r["id"], parse_iso(r["published_at"])
        v = vectors.get(aid)
        ents = entities(r["title"], r["text"])
        if v is None:
            res.no_vector.append(aid)
            continue
        best, best_sim = None, -1.0
        for s in stories.values():
            if p.per_folder and s.folder != r["folder_id"]:
                continue
            if s.last < at - window or s.first > at + window:
                continue
            cen = s.centroid()
            if cen is None:
                continue
            sim = float(np.dot(v, cen))
            if sim > best_sim:
                best, best_sim = s, sim
        join = best is not None and best_sim >= p.sim
        if join and p.sanity:
            shared = ents & best.ents
            gap = _gap_h(at, best)
            if not shared or gap > p.max_gap_h:
                why = "no shared named entity" if not shared else f"{gap:.0f} h apart"
                res.refused.append({"article": aid, "story": best.id, "sim": round(best_sim, 3), "why": why})
                repo.log_story_event(c, best.id, "refused_join", res.refused[-1])
                join = False
        if join:
            repo.add_to_story(c, best.id, aid, at, sim=round(best_sim, 4))
            best.add(v, at, ents)
            res.joined.append((aid, best.id, best_sim))
        else:
            sid = f"s{aid}"
            repo.create_story(c, sid, r["folder_id"], at)
            repo.add_to_story(c, sid, aid, at, sim=None)
            stories[sid] = _Story(sid, r["folder_id"], v.copy(), 1, at, at, set(ents))
            res.created.append(sid)
    return res


# ── evaluation: pairwise precision / recall / F1 against reference labels ────

def pair_scores(pred: Mapping[int, str], gold: Mapping[int, str]) -> dict[str, float]:
    """Pairs of articles placed together. Items missing from either mapping count as singletons."""
    ids = sorted(set(pred) | set(gold))

    def pairs(m: Mapping[int, str]) -> set[tuple[int, int]]:
        groups: dict[str, list[int]] = {}
        for i in ids:
            if i in m and m[i] is not None:
                groups.setdefault(m[i], []).append(i)
        return {pr for g in groups.values() for pr in combinations(sorted(g), 2)}

    P, G = pairs(pred), pairs(gold)
    tp = len(P & G)
    prec = tp / len(P) if P else 1.0
    rec = tp / len(G) if G else 1.0
    f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
    return {"precision": round(prec, 4), "recall": round(rec, 4), "f1": round(f1, 4), "pred_pairs": len(P),
            "gold_pairs": len(G), "tp": tp}
