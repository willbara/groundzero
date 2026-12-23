from __future__ import annotations

from datetime import UTC, datetime, timedelta

import numpy as np
import pytest

from gz import groups, repo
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


def test_join_new_within_a_folder_and_stable_ids(db):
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
    # a later run keeps folders apart too: the Tech article joins Tech's story, not the larger News one
    add(db, 6, "c", "Orvane Quint again", 6)
    vec[6] = unit(1, 0.05)
    with db.tx() as c:
        cluster.cluster_new(c, vec, p)
    assert assigned(db)[6] == "s4"


def test_a_name_only_in_the_text_joins_only_with_a_score_near_the_story(db):
    # a Senate story; the joiner's headline names nothing in it, only its opening text does
    add(db, 1, "a", "Senate passes budget bill", 0)
    add(db, 2, "b", "Health care compromise needed", 1, text="The Senate majority leader wants a deal.")
    add(db, 3, "b", "Health care talks resume", 2, text="The Senate majority leader wants a deal.")
    vec = {1: unit(1), 2: unit(1, 0.4), 3: unit(1, 0.02)}
    with db.tx() as c:
        r = cluster.cluster_new(c, vec, cluster.Params(sim=0.9))
    assert [x["why"] for x in r.refused] == ["no shared name in the headlines"]
    a = assigned(db)
    assert a[2] == "s2" and a[3] == "s1"  # the close match joins on score alone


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
    # the join record on the page lists what the pipeline logged
    shown = [x["detail"] for sid in set(assigned(db).values()) for x in groups.grouping(db.conn, sid)["refused"]]
    assert sorted(x["article"] for x in shown) == [2, 3] and {x["why"] for x in shown} == {"no shared named entity", "60 h apart"}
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


# ── real-feed grouping: words as well as embeddings, pages that stand alone, page furniture ──

@pytest.mark.parametrize("title", [
    "A week in review (March 9 - March 15)", "News Wrap: Floods threaten bus routes", "The Morning Risk Report: Harbor audits",
    "ThreatsDay: Router Flaws, Image Malware + 17 More Stories", "Vantor Promo Codes: $20 Off March 2026",
    "30% Kestrel Coupon & Promo Codes | March 2026", "Northfield Evening News Full Broadcast (Mar. 9)",
    "Mayor Welcomes Orvane CEO's Return; Officials Warn Residents in Northern Alder County",
])
def test_roundups_coupons_and_digests_stand_alone(title):
    assert cluster.stands_alone(title)


@pytest.mark.parametrize("title", [
    "Orvane board reinstates Mara Quint as CEO", "Judge blocks rule; appeal expected", "Lumen blocks AI agents",
])
def test_ordinary_headlines_do_not_stand_alone(title):
    assert not cluster.stands_alone(title)


@pytest.mark.parametrize("title", [
    "Hollow Tide walkthrough: every mission in Sable Creek", "How to watch Hawks vs Ravens tonight",
    "Today in Norland history: a 1990 uprising", "3/12: Who is on the ballot this week",
])
def test_guides_and_listings_are_caught_by_the_guide_pattern(title):
    assert cluster.stands_alone(title)


@pytest.mark.parametrize("later_run", [False, True])
def test_guide_stays_separate_even_on_reload_and_in_merge_candidates(db, later_run):
    add(db, 1, "a", "How to watch the Orvane harbor race", 0)
    vectors = {1: unit(1), 2: unit(1)}
    if later_run:
        with db.tx() as c:
            cluster.cluster_new(c, vectors, cluster.Params())
    add(db, 2, "b", "Orvane harbor race ends in a tie", 1)
    with db.tx() as c:
        cluster.cluster_new(c, vectors, cluster.Params())
        assert assigned(db) == {1: "s1", 2: "s2"}
        assert cluster.merge_candidates(c, vectors) == []


def test_merge_skips_a_newer_guide_as_well_as_an_older_one(db):
    add(db, 1, "a", "Kestrel Cup race moved to Sunday", 0)
    add(db, 2, "b", "How to watch the Kestrel Cup race", 1)
    vectors = {1: unit(1), 2: unit(1)}
    with db.tx() as c:
        cluster.cluster_new(c, vectors, cluster.Params())
        assert assigned(db) == {1: "s1", 2: "s2"}
        assert cluster.merge_candidates(c, vectors) == []


def test_news_about_cheat_codes_is_not_a_guide():
    assert not cluster.stands_alone("Scam Mossgate cheat codes are injecting malware into computers")


def test_headline_names_compare_without_accents_or_a_trailing_n_or_s():
    assert cluster._keys({"moldovan", "moldova"}) == {"moldova"}
    assert cluster._keys({"élysée", "jaén"}) == {"elysee", "jaen"}


def test_a_page_that_stands_alone_joins_nothing_and_nothing_joins_it(db):
    add(db, 1, "a", "Pura Promo Codes: $20 Off", 0)
    add(db, 2, "b", "ABT Promo Codes: Save Now", 1)
    add(db, 3, "a", "Orvane reinstates Quint", 2)
    same = {i: unit(1) for i in (1, 2, 3, 4)}
    with db.tx() as c:
        cluster.cluster_new(c, same, cluster.Params(sim=0.5, sanity=False))
    add(db, 4, "b", "Quint returns to Orvane", 3)      # a later run: the coupon stories stay closed
    with db.tx() as c:
        cluster.cluster_new(c, same, cluster.Params(sim=0.5, sanity=False))
    assert assigned(db) == {1: "s1", 2: "s2", 3: "s3", 4: "s3"}


def test_rare_shared_words_decide_between_stories_the_embedding_cannot_separate(db):
    titles = ["Java4Shell flaw under attack", "Drupal installer flaw patched", "Patch Java4Shell flaw now", "Storm floods town",
              "Court rules on tariffs", "Rates held by central bank"]
    for n, t in enumerate(titles, 1):
        add(db, n, "a" if n % 2 else "b", t, n)
    flaw = unit(1)
    vec = {1: flaw, 2: flaw, 3: flaw, 4: unit(0, 1), 5: unit(0, 0, 1), 6: unit(0, 0, 0, 1)}  # one topic, one vector
    with db.tx() as c:
        cluster.cluster_new(c, vec, cluster.Params(sim=1.01, sanity=False))  # cosine alone can never reach this
    a = assigned(db)
    assert a[3] == a[1] != a[2]


def test_page_furniture_goes_back_to_the_feed_summary_and_is_remembered(db):
    junk = "- Another headline entirely " * 20
    def full(aid, feed, text):
        add(db, aid, feed, f"t{aid}", aid)
        with db.tx() as c:
            repo.update_article(c, aid, text=text, summary=f"summary {aid}", text_quality="F")
            c.execute("INSERT INTO embeddings(article_id, model, dim, vec) VALUES(?, 'm', 1, x'00000000')", (aid,))
    full(1, "a", junk + "one")
    full(2, "a", junk + "two")
    full(3, "b", junk + "other feed, only copy")
    full(4, "a", "A real article of its own. " * 20)
    with db.tx() as c:
        assert repo.drop_page_furniture(c) == [1, 2]
    get = lambda i: tuple(db.conn.execute("SELECT text, text_quality FROM articles WHERE id=?", (i,)).fetchone())  # noqa: E731
    assert get(1) == ("summary 1", "T") and get(3)[1] == get(4)[1] == "F"
    assert [r[0] for r in db.conn.execute("SELECT article_id FROM embeddings ORDER BY 1")] == [3, 4]
    full(5, "a", junk + "three")                        # one more copy, alone in a later run
    with db.tx() as c:
        assert repo.drop_page_furniture(c) == [5]


@pytest.mark.parametrize("title", [
    "Black Friday kettle deals are actually good this year", "The best Black Friday puzzle deals: jigsaws and more",
    "Quill Studio Buds are 47% off, matching their lowest price", "Orvane Lark 4 laptop is $350 off",
    "Score $1,100 off the 65-inch TV in Marlow Mart's Black Friday sale", "Save up to 58% on garden furniture",
    "Vantor Wireless Controller plus $50 gift card now $78 at Newegg", "2026 tech gift guide for phone users",
    "Friday's Android app deals and freebies: Lantern, Tides, more", "Pico X laptop falls to all-time low $599",
    "Daily Connections hints today: Meanings for each word for Mar. 9, 2026", "Mapdash answer today – here's the answer and hints",
    "Wordstack hints and answers for Wednesday, March 11", "Harbor Heights Reveals Who Is Leaving or Joining This Week",
    "Beach Smash codes (March 2026)", "Tidal Titans’ Ragdoll codes (March 2026)",
])
def test_shopping_posts_and_recurring_columns_stand_alone(title):
    assert cluster.stands_alone(title)


@pytest.mark.parametrize("title", [
    "Marrow Pharma agrees to buy drugmaker in pharma's biggest deal in three years", "Norland and Estmark reach trade deal after talks",
    "Mossgate signs marketing deal with Vantor", "Chip sell-off wipes $600 billion off tech stocks",
    "Plan would save $2 billion a year, officials say", "Oil falls to $60 a barrel", "Birth rate drops to a record low",
    "Black Friday sales hit a record $11 billion online", "Shares trade 30% off their record high",
    "Norland says answers to nuclear questions are coming", "Kestrel raises $277M to build inference clusters",
    "Vantor Roadster orders open at $29,990", "Senator seeks answers on China connections",
    "Scam Mossgate cheat codes are injecting malware into computers, reports reveal",
    "Leaked source codes (2024) resurface on hacking forum",
])
def test_news_about_money_and_deals_does_not_stand_alone(title):
    assert not cluster.stands_alone(title)
