"""Domain models: the contract between storage, pipeline, API and the UI.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

Quality = Literal["F", "P", "T"]  # full text · partial (summary paragraph) · teaser
Health = Literal["ok", "warn", "err"]
Tier = Literal["A", "B", "C"]
FactKind = Literal["shared", "unique", "claim", "figure"]
FactStatus = Literal["verified", "moved", "dropped"]


class Folder(BaseModel):
    id: str
    name: str
    tone: str = "sky"
    sort: int = 0


class FeedCfg(BaseModel):
    """Per-feed fetch profile."""
    model_config = ConfigDict(extra="allow")
    ua: Literal["default", "reader", "browser"] = "default"
    cond: bool = True
    interval: str = "inherit"
    ft: Literal["feed", "reader", "selector"] = "reader"
    sel: str = ""
    paywall: Literal["auto", "yes", "no"] = "auto"
    tags: list[str] = Field(default_factory=list)


# Hosts where one domain carries many unrelated publishers.
SHARED_HOSTS = ("feedburner.com", "feedproxy.google.com", "news.google.com", "youtube.com", "youtu.be", "reddit.com")


def shared_host(host: str) -> bool:
    return any(host == s or host.endswith("." + s) for s in SHARED_HOSTS)


class Feed(BaseModel):
    id: str
    folder: str
    name: str
    domain: str = ""
    url: str = ""
    type: str = "Other"
    country: str = "—"
    video: bool = False
    paused: bool = False
    health: Health = "ok"
    note: str = ""
    cfg: FeedCfg = Field(default_factory=FeedCfg)
    sort: int = 0

    @property
    def publisher(self) -> str:
        """Who this feed counts as: its site, or itself on a host that carries many publishers (YouTube, Reddit)."""
        domain = self.domain.strip().lower().rstrip(".").removeprefix("www.")
        return f"domain:{domain}" if domain and not shared_host(domain) else f"feed:{self.id}"


class Article(BaseModel):
    id: int
    feed: str
    title: str
    text: str = ""
    url: str = ""
    guid: str | None = None
    img: str | None = None  # the headline image's address, as the feed gave it
    image: str | None = None  # the app's stored copy of it (a file name), if fetched
    quality: Quality = "T"
    at: datetime  # published_at, aware UTC
    first_seen_at: datetime | None = None
    story: str | None = None
    sim: float | None = None  # cosine to the story when it joined (None: started the story)


class Quote(BaseModel):
    o: str  # feed id the quote comes from
    t: str  # verbatim span of that feed's stored text


class FactRow(BaseModel):
    """One fact as the UI shows it. `o` lists every outlet reporting it, `q` the evidence."""
    model_config = ConfigDict(extra="allow")
    t: str
    o: list[str]
    q: Quote
    who: str | None = None
    kind: Literal["direct", "attributed"] | None = None
    moved: Literal["shared", "unique"] | None = None
    sentence: str | None = None
    ok: bool | None = None


class FigureVal(BaseModel):
    model_config = ConfigDict(extra="allow")
    v: str
    o: list[str]
    q: Quote


class FigureGroup(BaseModel):
    label: str
    vals: list[FigureVal]


class Dropped(BaseModel):
    model_config = ConfigDict(extra="allow")
    t: str
    o: str
    q: Quote
    why: Literal["missing", "numbers"] = "missing"
    closest: str | None = None
    sim: float | None = None
    miss: list[str] | None = None
    have: list[str] | None = None


class StoryFacts(BaseModel):
    model_config = ConfigDict(extra="allow")
    shared: list[FactRow] = Field(default_factory=list)
    numbers: list[FigureGroup] = Field(default_factory=list)
    unique: list[FactRow] = Field(default_factory=list)
    claims: list[FactRow] = Field(default_factory=list)
    dropped: list[Dropped] = Field(default_factory=list)
    checked: bool = False
    moved: int = 0


class Story(BaseModel):
    id: str
    folder: str
    topic: str | None = None
    created_at: datetime | None = None
    last_at: datetime | None = None
    tier: Tier = "C"
    lead_article_id: int | None = None
    facts: dict[str, Any] | None = None    # proposals (StoryFacts-shaped), checked at read time
    checked: dict[str, Any] | None = None  # pipeline result: already checked and grouped


class Edit(BaseModel):
    article_id: int
    field: Literal["title", "text"]
    old: str
    new: str
    seen_at: datetime


class SourceInfo(BaseModel):
    indep: int
    copy_of: dict[str, str]
