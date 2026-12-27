"""The reconciling pass: stories that split are joined afterwards, logged, and can be undone."""
from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import numpy as np
import pytest

from gz import groups, repo
from gz.db import Database
from gz.models import Article, Feed, Folder
from gz.pipeline import cluster

T0 = datetime(2026, 11, 20, 12, tzinfo=UTC)
V = np.ones(8) / np.sqrt(8)  # every Zorblax article reads alike
OTHER = np.eye(8)[0]


@pytest.fixture
def db(tmp_path):
    d = Database(tmp_path / "m.db")
    with d.tx() as c:
        for fo in ("news", "tech"):
            repo.upsert_folder(c, Folder(id=fo, name=fo))
        for fid, fo in (("a", "news"), ("b", "news"), ("c", "tech")):
            repo.upsert_feed(c, Feed(id=fid, folder=fo, name=fid, url=f"https://{fid}.test/rss"))
    return d


def add(db, aid, feed, title, hours):
    with db.tx() as c:
        repo.insert_article(c, Article(id=aid, feed=feed, title=title, text=f"{title}. Officials gave details.",
                                       url=f"https://x.test/{aid}", at=T0 + timedelta(hours=hours)), explicit_id=True)


def grouped(db, arts):
    for aid, feed, title, hours in arts:
        add(db, aid, feed, title, hours)
    vecs = {aid: (OTHER if "Budget" in title else V) for aid, _, title, _ in arts}
    with db.tx() as c:
        cluster.cluster_new(c, vecs, cluster.Params())
    return vecs


def members(db) -> dict[str, list[int]]:
    out: dict[str, list[int]] = {}
    for sid, aid in db.conn.execute("SELECT story_id, article_id FROM story_articles ORDER BY article_id"):
        out.setdefault(sid, []).append(aid)
    return out


SPLIT = [(1, "a", "Zorblax recall widens to Europe", 0), (2, "b", "Zorblax recall widens across Europe", 1),
         (3, "a", "Zorblax recall: regulators fine maker", 50),      # 49 h on: the gate refused it
         (4, "c", "Zorblax recall widens to Europe", 2),             # another folder
         (5, "b", "City Budget vote delayed", 3)]


def test_a_piece_refused_by_the_time_gate_is_found_and_merged_into_the_older_story(db):
    vecs = grouped(db, SPLIT)
    assert members(db) == {"s1": [1, 2], "s3": [3], "s4": [4], "s5": [5]}
    with db.tx() as c:
        ms = cluster.merge_candidates(c, vecs, rare=10)
    assert [(m.into, m.src) for m in ms] == [("s1", "s3")]  # never across folders, never the unrelated story
    assert "zorblax" in ms[0].shared and ms[0].score >= cluster.MERGE_SIM
    with db.tx() as c:
        ev = cluster.apply_merge(c, ms[0])
    assert members(db) == {"s1": [1, 2, 3], "s4": [4], "s5": [5]}
    kind, detail = db.conn.execute("SELECT kind, detail FROM story_events WHERE id=?", (ev,)).fetchone()
    assert kind == "merge" and json.loads(detail)["from"] == "s3"
    assert db.conn.execute("SELECT last_at FROM stories WHERE id='s1'").fetchone()[0] >= "2026-11-22"


def rows_of_s3(c) -> dict:
    return {t: [tuple(r) for r in c.execute(f"SELECT * FROM {t} WHERE {key}='s3'")]
            for t, key in (("stories", "id"), ("story_articles", "story_id"), ("read_state", "story_id"),
                           ("story_facts", "story_id"))}


def test_undo_puts_back_the_story_its_read_state_and_its_facts(db):
    vecs = grouped(db, SPLIT)
    with db.tx() as c:
        c.execute("INSERT INTO read_state(story_id, read_at) VALUES('s3', '2026-11-23T00:00:00Z')")
        c.execute("INSERT INTO story_facts(story_id, facts, sig, created_at) VALUES('s3', '{\"unique\": []}', 'x', "
                  "'2026-11-23T00:00:00Z')")
        before = rows_of_s3(c)
        s1_before = tuple(c.execute("SELECT * FROM stories WHERE id='s1'").fetchone())
        ev = cluster.apply_merge(c, cluster.merge_candidates(c, vecs, rare=10)[0])
    assert db.conn.execute("SELECT COUNT(*) FROM story_facts WHERE story_id='s3'").fetchone()[0] == 0
    with db.tx() as c:
        assert cluster.undo_merge(c, ev) == "s3"
        after = rows_of_s3(c)
    assert after == before
    assert members(db) == {"s1": [1, 2], "s3": [3], "s4": [4], "s5": [5]}
    assert tuple(db.conn.execute("SELECT * FROM stories WHERE id='s1'").fetchone())[:4] == s1_before[:4]
    with db.tx() as c, pytest.raises(ValueError, match="exists already"):
        cluster.undo_merge(c, ev)


def test_a_merge_explains_the_move_and_undo_restores_each_original_join(db):
    vecs = grouped(db, [*SPLIT, (6, "b", "Zorblax recall: regulators fine maker again", 51)])
    before = groups.grouping(db.conn, "s3")
    assert before["articles"][1]["rule"]["method"] == "similarity"
    with db.tx() as c:
        m, = cluster.merge_candidates(c, vecs, rare=10)
        event = cluster.apply_merge(c, m)
        merged = groups.grouping(c, "s1")
        assert sum(a["first"] for a in merged["articles"]) == 1
        assert merged["rule"] is None
        for a in merged["articles"][-2:]:
            assert a["rule"] == {"method": "merge", "score": m.score} and a["sim"] is None
        cluster.undo_merge(c, event)
        assert groups.grouping(c, "s3") == before


def test_merges_never_chain(db):
    """Three pieces of one story. A story is either kept or merged away, never both, so nothing chains; a piece whose
    best match was another piece may stay apart (the price of that, accepted: see merge_candidates)."""
    vecs = grouped(db, [*SPLIT, (6, "b", "Zorblax recall: maker appeals the fine", 100)])
    with db.tx() as c:
        ms = cluster.merge_candidates(c, vecs, rare=10)
    assert ms and {m.into for m in ms}.isdisjoint({m.src for m in ms})
    assert len({m.src for m in ms}) == len(ms)  # each story merged away once
    assert all(m.into < m.src or m.into == "s1" for m in ms)  # into the older story


def test_a_common_name_alone_is_not_enough(db):
    vecs = grouped(db, SPLIT)
    with db.tx() as c:
        assert cluster.merge_candidates(c, vecs, rare=1) == []  # "zorblax" is in two stories of the folder: not rare
