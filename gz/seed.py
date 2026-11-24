"""Seed a database from the demo fixture (demo/data.js): 25 feeds, 2 folders, 174 articles, 20 stories,
their proposed facts and 5 edits. Used by scripts/seed_fixture.py and the tests."""
from __future__ import annotations

from . import fixture, repo
from .db import Database
from .time import to_iso

DEFAULT_SETTINGS = {
    # appearance
    "theme": "dark", "hue": 32, "sat": 92, "grain": 0.08, "glow": 1,
    # model
    "provider": "local", "trunc": 1000,
    "apiProvider": "Anthropic", "apiModel": "claude-haiku-5-5",
    # extraction
    "cutoff": 3, "cap": 10, "v": 2, "gate": "normalized", "showDropped": True,
    # clustering
    "window": 72, "sim": 0.78, "sanity": True, "perFolder": True,
    # ingest & notify
    "reader": "Built-in", "readerUrl": "", "fulltext": "own", "schedule": "Hourly", "ntfy": "gz-digest",
    "folderTones": {}, "folderRules": {}, "mute": [],
    "sideCollapsed": False, "syncRead": True, "syncStars": True, "ntfyChanges": True,
}


def seed_fixture(db: Database, demo_clock: bool = True) -> fixture.Fixture:
    fx = fixture.load()
    with db.tx() as c:
        for f in fx.folders:
            repo.upsert_folder(c, f)
        for f in fx.feeds:
            repo.upsert_feed(c, f)
        # Articles hold their latest values; revisions record what they were before.
        latest = {}
        for e in fx.edits:
            latest.setdefault(e.article_id, {})["title" if e.field == "title" else "text"] = e.new
        for a in fx.articles:
            cur = a.model_copy(update=latest.get(a.id, {}))
            repo.insert_article(c, cur, summary=cur.text, explicit_id=True)
        for e in fx.edits:
            repo.add_revision(c, e)
        for seq, s in enumerate(fx.stories):
            arts = sorted((a for a in fx.articles if a.story == s.id), key=lambda a: (a.at, a.id))
            if not arts:
                continue
            repo.create_story(c, s.id, s.folder, arts[0].at, topic=s.topic, seq=seq)
            for a in arts:
                repo.add_to_story(c, s.id, a.id, a.at)
            if s.facts:
                repo.save_proposals(c, s.id, s.facts)
        repo.settings_put(c, DEFAULT_SETTINGS)
        repo.settings_put(c, {"paywallHint": sorted(fixture.PAYWALL_HINT)})
        if demo_clock:
            repo.meta_set(c, "demo_now", to_iso(fx.now))
        repo.meta_set(c, "source", "fixture")
        repo.upsert_worker(c, "homelab-cpu", "homelab-cpu", "http://127.0.0.1:8081", "cpu",
                           info={"desc": "i5-8500T · 32 GB DDR4 · CPU only"})
    return fx
