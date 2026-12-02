"""Incremental story clustering. No LLM: embeddings from the embed server, word counts, then numpy.

A story is a whole ongoing story: an article belongs if what it is mainly about reports, reacts to or follows
from an event in it. Each unassigned article (oldest first) joins the best existing story whose articles fall
inside the rolling window and are in the same folder, if
  1. score(article, story) >= sim, where score is the cosine to the story's average embedding plus
     LEX_WEIGHT times the TF-IDF cosine to the story's words, and
  2. the sanity check passes (when enabled): the article shares at least one named entity with the
     story and lies within 36 h of it.
Otherwise it starts a new story "s<article id>". Assigned articles never move, so story IDs are stable
across runs. Stories are never merged or split silently; a refused join is logged as a story event.

Why words as well as embeddings: embeddings put articles on one topic close together (every security flaw
looks like every other). Rare shared words ("Java4Shell", a surname) tell one story from its topic.
Roundups, shopping posts and recurring columns (`stands_alone`) never join a story and nothing joins theirs.
Measured on hand-labelled real articles with scripts/cluster_gold.py.

"Named entity" without an LLM: capitalized tokens (and acronyms/numbers with letters) from the headline
and the opening of the text, lower-cased, minus stopwords and generic headline words. Title Case
headlines make this generous, which is fine: the check only refuses joins that share *nothing*.
"""
from __future__ import annotations

import html
import math
import re
import sqlite3
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from functools import cached_property
from itertools import combinations

import numpy as np

from .. import repo
from ..time import parse_iso, to_iso
from .text import STOP

MAX_GAP_H = 36
SIM = 0.922         # join score needed. Chosen on labelled real articles; not a plain cosine (can exceed 1)
LEX_WEIGHT = 0.1    # how much the word overlap adds to the embedding cosine
TITLE_WEIGHT = 3    # a headline word counts this many times
LEX_CHARS = 600     # how much of the text's opening is counted
LEX_STOP = frozenset("""a about after again against all also am an and any are as at be because been before being below
between both but by can could did do does doing down during each few for from further had has have having he her here hers
him his how i if in into is it its just me more most my new no nor not now of off on once only or other our out over own
said says same she should so some such than that the their them then there these they this those through to too under
until up us very was we were what when where which while who whom why will with would you your one two first last year
years week day days time may might get got make made like back""".split())
_LEX = re.compile(r"[a-z0-9][a-z0-9\-]{1,}")

# Headlines of pages that are about no single story. These only ever keep articles apart.
ROUNDUP = re.compile(r"\b(?:weekly (?:recap|roundup|digest)|(?:a )?week in (?:security|review|tech|photos)|news wrap|"
                      r"morning (?:briefing|risk report|rundown)|evening news|full broadcast|day in photos|in photos:|world news)\b|"
                      r"\+ ?\d+ more stories\b", re.I)
_COMMERCE = re.compile(r"\b(?:promo codes?|coupons?(?: codes?)?|discount codes?)\b", re.I)
# Shopping posts read alike whatever they sell. Each branch needs a sign of a price cut, not just "deal" or a sum:
# trade deals, takeovers and "$600 billion" stay ordinary news.
_MONEY = r"[$£€] ?\d[\d,]*(?:\.\d+)?(?![\d,.]| ?(?:[bm]\b|bn\b|tn\b|billion|million|trillion))"
_EVENT = r"\b(?:black friday|cyber monday|prime day)\b"
_SHOP = r"(?:amazon|best buy|walmart|target|newegg)\b"
_OFFER = rf"(?:\bdeals\b|\bdeal\b|\bsale\b|\bdiscounts?\b|\blow price\b|{_MONEY})"
_SHOPPING = re.compile("|".join((
    rf"{_MONEY} off\b",
    r"\b\d{1,2}% off\b(?! (?:its|their|his|her)\b)",
    rf"\bsaves? (?:up to |over |more than )?(?:{_MONEY}|\d{{1,2}}%)",
    rf"{_EVENT}.*{_OFFER}|{_OFFER}.*{_EVENT}",
    r"\b(?:best|top)\b[^:;]{0,60}\bdeals\b(?! (?:in|of the) )",
    rf"\b(?:all-time|record|new)[- ]low (?:price\b|{_MONEY})",
    r"\blowest(?:[- ]ever)? price\b",
    rf"\b(?:drops?|falls?|down) to (?:a )?(?:new |record |all-time )?(?:low of )?(?:just |only )?{_MONEY}.*\b{_SHOP}",
    rf"\b(?:now|just|only) {_MONEY} (?:at|on) {_SHOP}",
    rf"\bgrab this {_MONEY}",
    rf"\bnew price low\b|\brecord low on {_SHOP}",
    r"\bgift guide\b|\bon sale now\b",
    r"^deals\s*[–—:-]|\bdeals and freebies\b|\bflash (?:sale|deals?)\b|\bdeals? price\b",
)), re.I)
# Recurring posts built from one template: the next day's or the next show's reads the same and is a different thing.
_RECURRING = re.compile("|".join((
    r"\b(?:wordle|quordle|globle|nyt (?:connections|strands|mini)|crossword)\b.*\b(?:hints?|answers?)\b",
    r"\bhints?(?: and|,| &) answers?\b|\banswers?(?: and|,| &) hints?\b|\bhints today\b",
    r"\b(?:puzzle|game|framed) answer today\b|\banswer today\b.*\b(?:solution|hints?)\b",
    r"\bwho is (?:leaving|joining) or (?:joining|leaving)\b",
    # game code pages ("Beach Smash codes (March 2026)"): one per game, refreshed monthly, alike in wording
    r"\bcodes? \((?:january|february|march|april|may|june|july|august|september|october|november|december) \d{4}\)",
)), re.I)


def stands_alone(title: str) -> bool:
    """A roundup, a coupon or shopping post, a recurring puzzle or cast column, or two headlines joined by a
    semicolon (a digest of separate stories). These stay single items in the headline lists."""
    if any(p.search(title) for p in (ROUNDUP, _COMMERCE, _SHOPPING, _RECURRING)):
        return True
    return sum(len(part.split()) >= 4 for part in title.split(";")) >= 2


def words(title: str, text: str) -> Counter[str]:
    raw = " ".join([title] * TITLE_WEIGHT + [(text or "")[:LEX_CHARS]])
    plain = html.unescape(re.sub(r"<[^>]+>", " ", raw)).lower()
    return Counter(w for w in _LEX.findall(plain) if w not in LEX_STOP)


def tfidf(docs: Mapping[int, Counter[str]]) -> dict[int, dict[str, float]]:
    """Unit-length TF-IDF vectors: a word found in few of these documents counts for more."""
    df = Counter(w for d in docs.values() for w in d)
    out = {}
    for i, d in docs.items():
        v = {w: (1 + math.log(n)) * math.log((len(docs) + 1) / (df[w] + 1)) for w, n in d.items()}
        norm = math.sqrt(sum(x * x for x in v.values())) or 1.0
        out[i] = {w: x / norm for w, x in v.items()}
    return out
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
    sim: float = SIM
    window_h: float = 72
    sanity: bool = True
    max_gap_h: float = MAX_GAP_H

    @classmethod
    def from_settings(cls, s: Mapping) -> Params:
        return cls(sim=float(s.get("sim", SIM)), window_h=float(s.get("window", 72)),
                   sanity=bool(s.get("sanity", True)))


@dataclass
class _Story:
    id: str
    folder: str
    vsum: np.ndarray | None
    n: int
    first: datetime
    last: datetime
    ents: set[str]
    lex: dict[str, float] = field(default_factory=dict)  # sum of the members' unit TF-IDF vectors

    @cached_property
    def centroid(self) -> np.ndarray | None:
        if self.vsum is None or self.n == 0:
            return None
        nrm = np.linalg.norm(self.vsum)
        return self.vsum / nrm if nrm else None

    @cached_property
    def word_norm(self) -> float:
        return math.sqrt(sum(x * x for x in self.lex.values()))

    def word_cosine(self, doc: Mapping[str, float]) -> float:
        norm = self.word_norm
        return sum(x * self.lex.get(w, 0.0) for w, x in doc.items()) / norm if norm else 0.0

    def add(self, v: np.ndarray | None, at: datetime, ents: set[str], doc: Mapping[str, float]) -> None:
        self.__dict__.pop("centroid", None)
        self.__dict__.pop("word_norm", None)
        for w, x in doc.items():
            self.lex[w] = self.lex.get(w, 0.0) + x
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
    q = ("SELECT a.id, a.title, a.text, a.summary, a.published_at, f.folder_id FROM articles a JOIN feeds f ON f.id=a.feed_id "
         "WHERE a.waiting=1 ORDER BY a.published_at, a.id")
    todo = c.execute(q).fetchall()
    if article_ids is not None:
        keep = set(article_ids)
        todo = [r for r in todo if r["id"] in keep]
    res = Result()
    if not todo:
        return res
    window = timedelta(hours=p.window_h)
    t0 = parse_iso(todo[0]["published_at"]) - window
    # Start with recent stories; a join in output order would scan the article archive.
    stories: dict[str, _Story] = {}
    rows = c.execute("SELECT s.id, s.folder_id, a.id aid, a.title, a.text, a.summary, a.published_at FROM stories s "
                     "CROSS JOIN story_articles sa ON sa.story_id=s.id CROSS JOIN articles a ON a.id=sa.article_id "
                     "WHERE s.last_at >= ? ORDER BY a.published_at, a.id", (to_iso(t0),)).fetchall()
    # word weights are relative to the articles in play now: those of recent stories and those waiting
    docs = tfidf({**{r["aid"]: words(r["title"], r["text"] or r["summary"]) for r in rows},
                  **{r["id"]: words(r["title"], r["text"] or r["summary"]) for r in todo}})
    closed: set[str] = set()  # stories started by a page that stands alone
    for r in rows:
        at = parse_iso(r["published_at"])
        s = stories.get(r["id"])
        if r["id"] in closed:
            continue
        if s is None:
            if stands_alone(r["title"]):
                closed.add(r["id"])
                continue
            s = stories[r["id"]] = _Story(r["id"], r["folder_id"], None, 0, at, at, set())
        s.add(vectors.get(r["aid"]), at, entities(r["title"], r["text"]), docs[r["aid"]])

    for r in todo:
        aid, at = r["id"], parse_iso(r["published_at"])
        v = vectors.get(aid)
        ents = entities(r["title"], r["text"])
        if v is None:
            res.no_vector.append(aid)
            continue
        doc, alone = docs[aid], stands_alone(r["title"])
        best, best_sim = None, -1.0
        for s in stories.values() if not alone else ():
            if s.folder != r["folder_id"]:
                continue
            if s.last < at - window or s.first > at + window:
                continue
            cen = s.centroid
            if cen is None:
                continue
            sim = float(np.dot(v, cen))
            # The word cosine is at most one. Allow slack for floating-point rounding.
            if sim + LEX_WEIGHT * 1.000001 <= best_sim:
                continue
            sim += LEX_WEIGHT * s.word_cosine(doc)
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
            best.add(v, at, ents, doc)
            res.joined.append((aid, best.id, best_sim))
        else:
            sid = f"s{aid}"
            repo.create_story(c, sid, r["folder_id"], at)
            repo.add_to_story(c, sid, aid, at, sim=None)
            if not alone:
                stories[sid] = _Story(sid, r["folder_id"], v.copy(), 1, at, at, set(ents), dict(doc))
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
