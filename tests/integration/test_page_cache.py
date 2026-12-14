"""The cached page must track the uncached digest, even across databases and request threads."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest

from gz import repo
from gz.api import state
from gz.pipeline.cache import BoundedCache


@pytest.fixture(autouse=True)
def small_groups(monkeypatch):
    monkeypatch.setattr(state, "_GROUP_SIZE", 1)
    monkeypatch.setattr(state, "_PAGE_CACHE", BoundedCache(64, 4 * 1024 * 1024))


def test_page_rebuilds_only_changed_groups(pipeline_db, cfg, monkeypatch):
    c = pipeline_db.conn
    built = []
    build = state._build_group

    def track(conn, group, *args):
        built.append([r["id"] for r in group.stories])
        return build(conn, group, *args)

    monkeypatch.setattr(state, "_build_group", track)
    now = repo.clock(c)[0]
    page = state.full_state(c, cfg, now)
    assert len(built) > 1
    built.clear()
    later = now + timedelta(seconds=1)
    assert state.full_state(c, cfg, later)["derived"] == state.derived_payload(state.snapshot(c, later))
    assert not built

    article = next(a for a in page["articles"] if a["s"])
    # Deliberately leave content_hash untouched.
    c.execute("UPDATE articles SET text='new body' WHERE id=?", (article["id"],))
    changed = state.full_state(c, cfg, now)
    assert built == [[article["s"]]]
    assert next(a for a in changed["articles"] if a["id"] == article["id"])["text"] == "new body"
    assert changed["derived"] == state.derived_payload(state.snapshot(c, now))

    built.clear()
    sid = c.execute("SELECT story_id FROM facts LIMIT 1").fetchone()[0]
    c.execute("UPDATE facts SET quote='changed' WHERE story_id=?", (sid,))
    assert state.full_state(c, cfg)["derived"] == state.derived_payload(state.snapshot(c))
    assert built == [[sid]]


def test_page_keys_track_time_settings_feeds_and_results(pipeline_db, cfg):
    c = pipeline_db.conn

    def check(at=None, defer=True):
        page = state.full_state(c, cfg, at, defer_previews=defer)
        snap = state.snapshot(c, at)
        assert page["derived"] == state.derived_payload(snap)
        assert list(page["derived"]["stories"]) == snap.result.order
        assert [s["id"] for s in page["stories"]] == [s.id for s in snap.stories]
        for a, item in zip(sorted(snap.articles, key=lambda a: a.id), page["articles"], strict=True):
            assert (item["id"], item["h"]) == (a.id, a.title)
            assert item["text"] == (None if defer and a.text else a.text[:state.PREVIEW_CHARS])
            assert item["t"] == state.fmt_hhmm(a.at, page["tzName"])

    at = repo.list_articles(c)[1].at
    check(at - timedelta(microseconds=1))
    check(at)
    check()
    check(defer=False)
    repo.settings_put(c, {"displayTz": "Asia/Tokyo", "cutoff": 9, "gate": "strict"})
    check()
    c.execute("UPDATE feeds SET domain='same.example'")
    check()
    sid = c.execute("SELECT id FROM stories ORDER BY seq LIMIT 1").fetchone()[0]
    repo.mark_refreshed(c, sid, repo.clock(c)[0] + timedelta(days=1))
    check()
    facts = {"shared": [], "unique": [], "claims": [], "dropped": [], "checked": True}
    for model in ("first", "replacement"):
        repo.save_story_facts(c, sid, facts, None, model, "test", None)
        check()
    c.execute("UPDATE stories SET extracted=1 WHERE id=?", (sid,))
    check()


def test_callers_own_nested_results_across_threads(pipeline_db, cfg):
    def read():
        return state.full_state(pipeline_db.conn, cfg)

    def mutate(_):
        page = read()
        page["articles"][0].clear()
        page["settings"]["mute"].append("test")
        for d in page["derived"]["stories"].values():
            d["pics"].append(-1)
            d["copyOf"].clear()
            if d["facts"]:
                d["facts"]["shared"].append({})
        return read()

    original = read()
    with ThreadPoolExecutor(max_workers=4) as pool:
        for result in pool.map(mutate, range(8)):
            assert result == original
    assert original["settings"]["mute"] == []


def test_page_eviction_and_oversize_are_transparent(pipeline_db, cfg, monkeypatch):
    expected = state.full_state(pipeline_db.conn, cfg)
    for limit, count in ((1, 0), (4 * 1024 * 1024, 1)):
        cache = BoundedCache(max_entries=1, max_weight=limit)
        monkeypatch.setattr(state, "_PAGE_CACHE", cache)
        for _ in range(2):
            assert state.full_state(pipeline_db.conn, cfg) == expected
            assert len(cache) == count
