"""Load demo/data.js (the test fixture) into domain models.

The demo stores times as bare "HH:MM" on Monday 23 November 2026 in CST; they are converted to UTC.
Articles with no story (`s: null`) become single-article stories "x<id>", as the demo does.
"""
from __future__ import annotations

import copy
import json
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from .models import Article, Edit, Feed, FeedCfg, Folder, Story
from .time import local_hhmm_to_utc

ROOT = Path(__file__).resolve().parent.parent
DEMO_DATA = ROOT / "demo" / "data.js"
FIXTURE_DAY = date(2026, 11, 23)
FIXTURE_TZ = "America/Chicago"
# demo FEED_DEFAULTS
FEED_DEFAULTS = {"guardianworld": {"ua": "reader"}, "guardianprivacy": {"ua": "reader"}}
# demo PAYWALL_HINT: outlets the demo shows as paywalled. Only the fixture gets this list; real databases work it out.
PAYWALL_HINT = {"nyt", "wsj", "wapo", "atlantic"}


def read_demo_json(path: Path = DEMO_DATA) -> dict:
    s = path.read_text(encoding="utf-8")
    i = s.index("window.GZ_DATA =") + len("window.GZ_DATA =")
    return json.loads(s[i:].rstrip().rstrip(";"))


@dataclass
class Fixture:
    raw: dict
    folders: list[Folder]
    feeds: list[Feed]
    articles: list[Article]
    stories: list[Story]  # demo order: named stories, then singletons in placement order
    edits: list[Edit]
    now: datetime
    paywall_hint: set[str]

    def at(self, hhmm: str) -> datetime:
        return local_hhmm_to_utc(hhmm, FIXTURE_DAY, FIXTURE_TZ)


def load(path: Path = DEMO_DATA) -> Fixture:
    return parse(read_demo_json(path))


def parse(d: dict) -> Fixture:
    """Demo-shaped data. `paywallHint` is optional; the demo's own list is used without it."""
    to_utc = lambda t: local_hhmm_to_utc(t, FIXTURE_DAY, FIXTURE_TZ)  # noqa: E731
    folders = [Folder(id=f["id"], name=f["name"], tone=f["tone"], sort=i) for i, f in enumerate(d["folders"])]
    feeds = []
    for i, f in enumerate(d["feeds"]):
        cfg = FeedCfg(**FEED_DEFAULTS.get(f["id"], {}))
        feeds.append(Feed(id=f["id"], folder=f["folder"], name=f["name"], domain=f["domain"], url=f["url"],
                          type=f["type"], country=f["country"], video=bool(f.get("video")), health=f["health"],
                          note=f.get("note", ""), cfg=cfg, sort=i))
    folder_of = {f.id: f.folder for f in feeds}
    articles = []
    for a in d["articles"]:
        at = to_utc(a["t"])
        articles.append(Article(id=a["id"], feed=a["f"], title=a["h"], text=a.get("text") or "", url=a["link"],
                                guid=a["link"], img=a.get("img"), quality=a["q"], at=at, first_seen_at=at,
                                story=a.get("s") or f"x{a['id']}"))
    stories = [Story(id=s["id"], folder=s["folder"], topic=s.get("topic"), facts=copy.deepcopy(s.get("facts")))
               for s in d["stories"]]
    for a in sorted(articles, key=lambda a: (a.at, a.id)):
        if a.story.startswith("x"):
            stories.append(Story(id=a.story, folder=folder_of[a.feed]))
    edits = [Edit(article_id=e["id"], field=e["field"], old="", new=e["now"], seen_at=to_utc(e["seen"]))
             for e in d.get("edits", [])]
    by_id = {a.id: a for a in articles}
    for e in edits:
        a = by_id[e.article_id]
        e.old = a.title if e.field == "title" else a.text
    return Fixture(raw=d, folders=folders, feeds=feeds, articles=articles, stories=stories, edits=edits,
                   now=to_utc(d["now"]), paywall_hint=set(d.get("paywallHint", PAYWALL_HINT)))
