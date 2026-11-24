from __future__ import annotations

from datetime import UTC, datetime, timedelta

import numpy as np
import pytest

from gz import repo
from gz.db import Database
from gz.models import Article, Feed, Folder
from gz.pipeline import cluster

T0 = datetime(2026, 11, 23, 12, 0, tzinfo=UTC)


def test_entities():
    e = cluster.entities("Orvane board reinstates Mara Quint as CEO", "The company's shares rose on Monday.")
    assert {"orvane", "mara", "quint", "ceo"} <= e and "monday" not in e and "the" not in e
    assert cluster.entities("After the storm, what now?") == set()  # only capitalized, non-generic tokens count
    assert "cop31" in cluster.entities("UN climate talks at COP31 collapse")


def test_pair_scores():
    gold = {1: "a", 2: "a", 3: "a", 4: "b", 5: "b", 6: None}
    assert cluster.pair_scores(gold, gold)["f1"] == 1.0
    pred = {1: "x", 2: "x", 3: "y", 4: "z", 5: "z", 6: "z"}
    s = cluster.pair_scores(pred, gold)
    # pred pairs: (1,2) (4,5) (4,6) (5,6); gold pairs: (1,2) (1,3) (2,3) (4,5)
    assert (s["tp"], s["pred_pairs"], s["gold_pairs"]) == (2, 4, 4) and s["precision"] == 0.5 and s["recall"] == 0.5


@pytest.fixture
def db(tmp_path):
    d = Database(tmp_path / "c.db")
    with d.tx() as c:
        for fo in ("news", "tech"):
            repo.upsert_folder(c, Folder(id=fo, name=fo))
        for fid, fo in (("a", "news"), ("b", "news"), ("c", "tech")):
            repo.upsert_feed(c, Feed(id=fid, folder=fo, name=fid, url=f"https://{fid}.test/rss"))
    return d


def add(db, aid, feed, title, hours, text=""):
    with db.tx() as c:
        repo.insert_article(c, Article(id=aid, feed=feed, title=title, text=text, url=f"https://x.test/{aid}",
                                       at=T0 + timedelta(hours=hours)), explicit_id=True)


def unit(*xs):
    v = np.zeros(8, dtype=np.float32)
    for i, x in enumerate(xs):
        v[i] = x
    return v / np.linalg.norm(v)


def assigned(db):
    return dict(db.conn.execute("SELECT article_id, story_id FROM story_articles").fetchall())


def test_join_new_per_folder_and_stable_ids(db):
    add(db, 1, "a", "Orvane reinstates Quint", 0)
    add(db, 2, "b", "Quint returns to Orvane", 1)
    add(db, 3, "a", "Storm hits Alder Falls", 2)
    add(db, 4, "c", "Orvane Quint tech take", 3)        # same vector, other folder
    vec = {1: unit(1, 0.05), 2: unit(1, 0.1), 3: unit(0, 1), 4: unit(1, 0.05)}
    p = cluster.Params(sim=0.9)
    with db.tx() as c:
        r = cluster.cluster_new(c, vec, p)
    a = assigned(db)
    assert a[1] == a[2] == "s1" and a[3] == "s3" and a[4] == "s4"
    assert [(x[0], x[1]) for x in r.joined] == [(2, "s1")] and r.created == ["s1", "s3", "s4"]
    # re-running changes nothing; a new article joins without renaming anything
    with db.tx() as c:
        assert cluster.cluster_new(c, vec, p).created == []
    add(db, 5, "b", "Orvane Quint follow-up", 5)
    vec[5] = unit(1, 0.08)
    with db.tx() as c:
        cluster.cluster_new(c, vec, p)
    a2 = assigned(db)
    assert {k: v for k, v in a2.items() if k != 5} == a and a2[5] == "s1"
    # across folders when per-folder is off
    add(db, 6, "c", "Orvane Quint again", 6)
    vec[6] = unit(1, 0.05)
    with db.tx() as c:
        cluster.cluster_new(c, vec, cluster.Params(sim=0.9, per_folder=False))
    assert assigned(db)[6] in ("s1", "s4")


def test_sanity_check_refuses_and_logs(db):
    add(db, 1, "a", "Senate passes budget bill", 0)
    add(db, 2, "b", "Wildfire spreads near Denver", 1)      # same vector, no shared entity
    add(db, 3, "b", "Senate budget fight continues", 60)    # shared entity but 60 h later
    vec = {1: unit(1), 2: unit(1), 3: unit(1)}
    with db.tx() as c:
        r = cluster.cluster_new(c, vec, cluster.Params(sim=0.9, window_h=72))
    assert [x["why"] for x in r.refused] == ["no shared named entity", "60 h apart"]
    assert len(set(assigned(db).values())) == 3
    assert db.conn.execute("SELECT COUNT(*) FROM story_events WHERE kind='refused_join'").fetchone()[0] == 2
    # with the check off they would join
    add(db, 4, "a", "Unrelated words entirely", 2)
    vec[4] = unit(1)
    with db.tx() as c:
        r = cluster.cluster_new(c, vec, cluster.Params(sim=0.9, sanity=False))
    assert r.joined and not r.refused


def test_window_and_missing_vector(db):
    add(db, 1, "a", "Orvane Quint", 0)
    add(db, 2, "b", "Orvane Quint", 100)   # outside a 72 h window
    add(db, 3, "b", "Orvane Quint", 1)     # no vector yet
    with db.tx() as c:
        r = cluster.cluster_new(c, {1: unit(1), 2: unit(1)}, cluster.Params(sim=0.5, sanity=False))
    assert r.no_vector == [3] and 3 not in assigned(db)
    assert assigned(db)[2] == "s2"
