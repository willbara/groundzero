"""A group of articles is listed as a story only once enough independent sources report it (a setting; 5 unless
changed). The fixture sets 2, which its stories were built around."""
from __future__ import annotations

from conftest import offline_resolver
from fastapi.testclient import TestClient
from feedfix import FX

from gz import repo, settings
from gz.api.state import snapshot
from gz.db import Database
from gz.export import digest_html
from gz.pipeline.extract import pick_articles
from gz.server import create_app


def listed(db, minimum: int) -> set[str]:
    return {s.id for s in snapshot(db.conn).result.stories.values() if s.indep >= minimum}


def test_five_unless_changed(cfg, empty_db: Database):
    new = settings.load(empty_db.conn)
    assert new["minSources"] == 5 and new["cutoff"] == 5  # facts too are extracted from five sources up
    with TestClient(create_app(cfg, empty_db, resolver=offline_resolver)) as client:
        assert client.get("/api/state").json()["settings"]["minSources"] == 5
        for bad in (1, 11, "5", True):
            assert client.put("/api/settings", json={"minSources": bad}).status_code == 422, bad
        assert client.put("/api/settings", json={"minSources": 3}).json()["minSources"] == 3


def test_ranking_and_export_follow_it(cfg, seeded_db):
    two, five = listed(seeded_db, 2), listed(seeded_db, 5)
    assert len(two) > len(five) > 0
    for minimum, want in ((2, two), (5, five)):
        with seeded_db.tx() as c:
            settings.save(c, {"minSources": minimum})
        result = snapshot(seeded_db.conn).result
        assert {s.id for s in result.ranked()} == want and result.min_sources == minimum
        html = digest_html(seeded_db.conn, cfg)
        assert html.count("<h2>") == len(want) and f"reported by {minimum} or more independent outlets" in html


def test_different_feeds_of_the_same_publisher_count_once(seeded_db):
    sid = FX.case["figures_story"]
    before = snapshot(seeded_db.conn).result.stories[sid]
    assert before.indep > 1
    with seeded_db.tx() as c:
        for fid in before.feeds:
            f = repo.get_feed(c, fid)
            repo.upsert_feed(c, f.model_copy(update={"domain": "www.Publisher.test." if fid == before.feeds[0]
                                                    else "publisher.test"}))
    after = snapshot(seeded_db.conn).result.stories[sid]
    assert after.indep == 1 and after.copy_of == before.copy_of
    assert len(pick_articles(after, {f.id: f for f in repo.list_feeds(seeded_db.conn)}, set())[0]) == 1

