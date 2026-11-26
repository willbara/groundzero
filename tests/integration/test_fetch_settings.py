"""Settings → Fetcher: a chosen limit stands in for the config's, "Default" keeps it, and a run obeys both. Settings
→ Data shows what is really stored."""
from __future__ import annotations

import asyncio
from datetime import timedelta

import pytest
from conftest import offline_resolver
from fastapi.testclient import TestClient

from gz import repo, settings
from gz.config import IngestCfg
from gz.ingest import fetch, images
from gz.models import Article, Feed, Folder
from gz.pipeline import runner
from gz.server import create_app
from gz.time import utc_now


@pytest.fixture
def one_feed(empty_db):
    with empty_db.tx() as c:
        repo.upsert_folder(c, Folder(id="news", name="News", tone="sky"))
        repo.upsert_feed(c, Feed(id="a", folder="news", name="A", url="https://x.test/a.xml"))
    return empty_db


def test_a_chosen_limit_replaces_the_configs_and_default_keeps_it():
    base = IngestCfg(timeout_s=25, fulltext_rate_per_host_s=0)  # as an install's own config might
    assert settings.ingest_cfg(base, settings.DEFAULTS) == base
    got = settings.ingest_cfg(base, {**settings.DEFAULTS, "fetchTimeout": 60, "fetchPages": 100, "fetchPerHost": 1})
    assert (got.timeout_s, got.fulltext_max_per_run, got.per_host_concurrency) == (60, 100, 1)
    assert got.total_concurrency == base.total_concurrency and got.fulltext_rate_per_host_s == 0
    assert base.timeout_s == 25  # the config itself is untouched
    assert set(settings.INGEST.values()) <= set(IngestCfg.model_fields)


def test_only_offered_values_are_taken(cfg, one_feed):
    cfg.ingest.timeout_s = 25
    with TestClient(create_app(cfg, one_feed, resolver=offline_resolver)) as client:
        assert client.get("/api/state").json()["fetchDefaults"]["fetchTimeout"] == 25  # what "Default" means here
        for bad in ({"fetchGap": 0.1}, {"fetchTotal": 500}, {"staleAfter": 0}, {"headlineImages": 1}):
            assert client.put("/api/settings", json=bad).status_code == 422, bad
        client.put("/api/settings", json={"fetchGap": 5, "staleAfter": 168}).raise_for_status()


def test_how_long_until_a_source_is_stale(one_feed):
    now = utc_now()
    feed = repo.list_feeds(one_feed.conn)[0]
    entry = fetch.Entry(guid="g", url="https://x.test/1", title="One", summary="s", content="",
                        published=now - timedelta(days=3), img=None)
    res = fetch.FetchResult(feed_id="a", status=200, entries=[entry])
    for hours, health, note in ((48, "warn", "No new items in 48 h"), (168, "ok", ""),
                                (24, "warn", "No new items in 24 h")):
        with one_feed.tx() as c:
            fetch.store_result(c, feed, res, now, hours)
        got = repo.list_feeds(one_feed.conn)[0]
        assert (got.health, got.note) == (health, note), hours
    assert fetch._age(168) == "7 days"


def test_headline_pictures_off_fetches_none(cfg, one_feed, monkeypatch):
    asked: list[int] = []
    real = repo.image_queue
    monkeypatch.setattr(repo, "image_queue", lambda c, since, tries, limit: asked.append(limit) or real(c, since, tries, limit))
    app = create_app(cfg, one_feed, resolver=offline_resolver)
    with TestClient(app):
        pass

    def pictures(**chosen) -> list[int]:
        asked.clear()
        ctx = runner.RunContext(run_id=1, db=one_feed, cfg=cfg, settings={**settings.DEFAULTS, **chosen},
                                guard=app.state.runner.guard(), now=utc_now())
        asyncio.run(runner._headline_images(ctx, None, {}))
        return list(asked)

    assert pictures() == [cfg.ingest.images_max_per_run]
    assert pictures(fetchImages=100) == [100]
    assert pictures(headlineImages=False, fetchImages=100) == []


def test_storage_is_measured(cfg, one_feed):
    now = utc_now()
    with one_feed.tx() as c:
        for n, age in enumerate((1, 10)):
            at = now - timedelta(days=age)
            repo.insert_article(c, Article(id=0, feed="a", title=f"t{n}", text="x", quality="T", guid=str(n),
                                           url=f"https://x.test/{n}", at=at, first_seen_at=at))
    with TestClient(create_app(cfg, one_feed, resolver=offline_resolver)) as client:
        empty = client.get("/api/storage").json()
        assert empty["articles"] == 2 and empty["saved"] == 0 and empty["pictures"] == empty["picture_bytes"] == 0
        assert empty["db_bytes"] > 0 and empty["oldest"].startswith(f"{now - timedelta(days=10):%Y-%m-%d}")
        folder = images.directory(one_feed.path)
        folder.mkdir()
        (folder / "a.jpg").write_bytes(b"x" * 1000)
        got = client.get("/api/storage").json()
        assert got["pictures"] == 1 and got["picture_bytes"] == 1000
