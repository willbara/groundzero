"""Grouping with the optional grouping model (gz/pipeline/pairs.py), on a made-up pair score: closeness of vectors only."""
from __future__ import annotations

import asyncio

import numpy as np
import pytest
from test_cluster import T0, add, assigned, db, unit  # noqa: F401 - db is a fixture

from gz import groups, repo
from gz.config import GroupingCfg
from gz.llm import grouping
from gz.llm.client import LLMError
from gz.pipeline import cluster, pairs

P = cluster.Params()


@pytest.fixture
def score(tmp_path):
    """Above the bar when the cosine is over 0.8."""
    w1 = np.zeros((1, 2, 13), np.float32)
    w1[0, 0, 0], w1[0, 1, 0] = 10, -10
    f = tmp_path / "pairs.npz"
    np.savez(f, mean=np.zeros((1, 13), np.float32), scale=np.ones((1, 13), np.float32), w1=w1,
             b1=np.zeros((1, 2), np.float32), w2=np.array([[1, -1]], np.float32), b2=np.array([-8], np.float32),
             bar=np.float32(0), name="g", prefix="passage: ")
    return pairs.Score(f)


def group(db, vecs, score, **kw):  # noqa: F811
    with db.tx() as c:
        return pairs.cluster_new(c, vecs, P, score, **kw)


def test_joins_within_a_folder_and_window_and_never_moves_an_article(db, score):  # noqa: F811
    add(db, 1, "a", "Orvane reinstates Quint", 0)
    add(db, 2, "b", "Quint returns to Orvane", 1)
    add(db, 3, "a", "Storm hits Alder Falls", 2)
    add(db, 4, "c", "Orvane Quint tech take", 3)     # the same vector in another folder
    add(db, 5, "a", "Orvane reinstates Quint", 200)  # the same vector, days later
    vecs = {1: unit(1, .05), 2: unit(1, .1), 3: unit(0, 1), 4: unit(1, .05), 5: unit(1, .05)}
    r = group(db, vecs, score)
    assert assigned(db) == {1: "s1", 2: "s1", 3: "s3", 4: "s4", 5: "s5"}
    assert [(a, s) for a, s, _ in r.joined] == [(2, "s1")] and .5 <= r.joined[0][2] <= 1
    assert group(db, vecs, score).created == []
    add(db, 6, "b", "Orvane follow-up", 4)
    group(db, {**vecs, 6: unit(1, .07)}, score)
    assert assigned(db) == {1: "s1", 2: "s1", 3: "s3", 4: "s4", 5: "s5", 6: "s1"}


def test_articles_outside_the_window_do_not_crowd_out_a_recent_match(db, score):  # noqa: F811
    for i in range(1, pairs.NEAR + 1):
        add(db, i, "a", "Orvane city transit update", 0)
    first, second = pairs.NEAR + 1, pairs.NEAR + 2
    add(db, first, "a", "Orvane city transit announcement", 82)
    add(db, second, "b", "Orvane city transit vote", 83)
    vecs = {i: unit(1, 0) for i in range(1, second + 1)}
    vecs[first] = unit(1, .2)  # a good match, but every old article is closer
    group(db, vecs, score)
    stories = assigned(db)
    assert stories[1] != stories[first] == stories[second]


def test_inspector_keeps_the_original_rule_across_fallback_and_settings_changes(db, score):  # noqa: F811
    vecs = {i: unit(1) for i in range(1, 5)}
    for i in (1, 2):
        add(db, i, "a", "Orvane opens new station", i)
    group(db, vecs, score)
    assert groups.grouping(db.conn, "s1")["rule"] == {"method": "pairs", "join_score": .5, "window_h": 72}
    add(db, 3, "b", "Orvane opens new station", 3)
    with db.tx() as c:
        cluster.cluster_new(c, vecs, cluster.Params(sim=.9, sanity=False))
        repo.settings_put(c, {"sim": .99, "sanity": True})
    record = groups.grouping(db.conn, "s1")
    assert record["rule"] is None
    first, pair, fallback = record["articles"]
    assert first["first"] and pair["rule"]["method"] == "pairs"
    assert fallback["rule"]["join_score"] == .9 and not fallback["rule"]["sanity"]
    db.conn.execute("UPDATE story_articles SET join_rule=NULL WHERE article_id=2")
    assert groups.grouping(db.conn, "s1")["articles"][1]["rule"] is None


def test_an_article_without_a_vector_waits(db, score):  # noqa: F811
    add(db, 1, "a", "Orvane reinstates Quint", 0)
    add(db, 2, "b", "Quint returns to Orvane", 1)
    assert group(db, {}, score).no_vector == [1, 2] and assigned(db) == {}
    r = group(db, {1: unit(1)}, score)
    assert r.no_vector == [2] and assigned(db) == {1: "s1"}
    group(db, {2: unit(1)}, score)   # its story's article has no vector of this model: nothing to compare with
    assert assigned(db) == {1: "s1", 2: "s2"}


def test_the_candidate_limit_still_allows_more_members_of_the_same_story(db, score, monkeypatch):  # noqa: F811
    monkeypatch.setattr(pairs, "NEAR", 1)
    for i in range(1, 10):
        add(db, i, "a", f"Orvane board item {i}", i)
    vecs = {i: unit(1, 0) for i in range(1, 10)}
    vecs[8] = unit(0, 1)
    group(db, vecs, score, article_ids=range(1, 9))
    assert assigned(db)[8] == "s8"
    original = pairs.Score.__call__
    sizes = []

    def counted(self, x):
        sizes.append(len(x))
        return original(self, x)

    monkeypatch.setattr(pairs.Score, "__call__", counted)
    group(db, vecs, score)
    assert sizes == [pairs.PER_STORY]
    assert assigned(db)[9] == "s1"


def test_a_story_is_scored_by_its_three_closest_articles(db, score):  # noqa: F811
    for i in range(4):
        add(db, i + 1, "a", f"Orvane board item {i}", i)
    add(db, 9, "b", "Orvane board item nine", 5)
    vecs = {1: unit(1, .7), 2: unit(1, .72), 3: unit(1, .74), 4: unit(1, .76), 9: unit(1, 0)}
    group(db, vecs, score, article_ids=[1, 2, 3, 4])
    assert set(assigned(db).values()) == {"s1"}
    group(db, vecs, score)
    assert assigned(db)[9] == "s1"   # 0.82, 0.81 and 0.80; the fourth, 0.796, does not count


@pytest.mark.parametrize("title", [
    "Open Thread", "Latest news bulletin | April 18th, 2031 – Evening", "Orvane earnings, bike sales and freight | Morning Bid",
    "Mara Quint returns, Alder closes old bridge, Orvane launches new ferry"])
def test_digests_and_repeated_posts_join_nothing(db, score, title):  # noqa: F811
    assert pairs.stands_alone(title)
    for i in (1, 2, 3):
        add(db, i, "a", title, i)
    group(db, {i: unit(1) for i in (1, 2)}, score)
    group(db, {i: unit(1) for i in (1, 2, 3)}, score)
    assert assigned(db) == {1: "s1", 2: "s2", 3: "s3"}


@pytest.mark.parametrize("title", [
    "No evidence Quint, Orvane committed a crime but investigation continues, Attorney General says",
    "Outages affect Westbay trains, Larch County ticket offices, ferries and taxis as repairs continue",
    "Orvane shares recover half their losses in two weeks | Morning Bid"])
def test_one_story_with_commas_is_not_a_digest(title):
    assert not pairs.stands_alone(title)


def test_a_missing_model_file_is_an_error_the_run_can_report(cfg, score, tmp_path):
    cfg.grouping = GroupingCfg(dir=str(tmp_path / "none"))

    async def go():
        async with grouping.embedder(cfg, score):
            pass
    with pytest.raises(LLMError, match="missing"):
        asyncio.run(go())
