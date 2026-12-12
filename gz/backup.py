"""Taking the app's data out and putting it back: the JSON export and its restore, and a copy of the database.

A restore only adds: folders, sources and saved articles that aren't here. The user's settings change only if asked.
The file may come from anywhere, so every value in it is checked, and what can't be used is counted, not guessed at.
The preview is the restore itself, rolled back, so the two can't disagree.
"""
from __future__ import annotations

import json
import math
import re
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path
from typing import Any

from . import repo, settings
from .db import Database
from .ingest import clean, fulltext, opml
from .ingest.fetch import INTERVALS, content_hash
from .models import Article, Feed, FeedCfg
from .time import parse_iso, to_iso, utc_now

VERSION = 3  # 2 had no source ids, no paused or video mark, and only a saved article's title and address
MAX_BYTES = 32 * 1024 * 1024
LIMITS = {"folders": 500, "feeds": 5000, "bookmarks": 20000}
_ID = re.compile(r"[A-Za-z0-9_-]{1,40}")  # the page puts ids into its markup
_DOMAIN = re.compile(r"[a-z0-9-]+(\.[a-z0-9-]+)*", re.I)  # and the app looks for an icon file named after it
# kept in the settings, but nothing reads them
UNUSED = {"embedder", "reader", "readerUrl", "v", "syncRead", "syncStars"}


class RestoreError(ValueError):
    pass


def export_config(c: sqlite3.Connection) -> dict[str, Any]:
    s = settings.load(c)
    bookmarks = []
    for b in repo.bookmarks(c):
        if a := c.execute("SELECT * FROM articles WHERE id=?", (b["article_id"],)).fetchone():
            bookmarks.append({"link": a["url"], "h": a["title"], "f": a["feed_id"], "at": a["published_at"],
                              "savedAt": b["saved_at"], "guid": a["guid"], "summary": a["summary"], "text": a["text"],
                              "q": a["text_quality"], "img": a["img"]})
    return {
        "app": "groundzero", "version": VERSION, "exported": to_iso(utc_now()), "settings": s,
        "folders": [{"id": f.id, "name": f.name, "tone": s["folderTones"].get(f.id, f.tone)} for f in repo.list_folders(c)],
        "feeds": [{**f.cfg.model_dump(), "id": f.id, "name": f.name, "domain": f.domain, "url": f.url, "folder": f.folder,
                   "type": f.type, "country": f.country, "video": f.video, "paused": f.paused}
                  for f in repo.list_feeds(c)],
        "bookmarks": bookmarks,
    }


# ── reading a file ───────────────────────────────────────────────────────────

def read(raw: bytes) -> dict[str, Any]:
    """The file as an export, or why it isn't one."""
    if len(raw) > MAX_BYTES:
        raise RestoreError("that file is too large")

    def finite(text: str) -> float:  # NaN or 1e999 saved as a setting would break every later page load
        n = float(text)
        if not math.isfinite(n):
            raise ValueError(text)
        return n

    try:
        data = json.loads(raw, parse_float=finite, parse_constant=finite)
        json.dumps(data, ensure_ascii=False).encode()  # half a character pair can't be stored
    except (ValueError, RecursionError) as e:
        raise RestoreError("that isn't a Groundzero export") from e
    if not isinstance(data, dict) or data.get("app") != "groundzero":
        raise RestoreError("that isn't a Groundzero export")
    if data.get("version") not in (2, VERSION):
        raise RestoreError("that export was made by a version this one can't read")
    for key, most in LIMITS.items():
        if not isinstance(data.get(key, []), list) or len(data.get(key, [])) > most:
            raise RestoreError(f"the export's {key} list can't be read")
    if not isinstance(data.get("settings", {}), dict):
        raise RestoreError("the export's settings can't be read")
    return data


def _str(v: Any) -> str:
    return v if isinstance(v, str) else ""


def _text(v: Any, limit: int) -> str:
    return clean.strip_controls(_str(v))[:limit]


def _url(v: Any) -> str | None:
    s = _str(v)
    return clean.safe_url(s) if len(s) <= 2000 and s == clean.strip_controls(s) else None


def _when(v: Any) -> datetime | None:
    try:
        return parse_iso(_str(v))
    except (ValueError, OverflowError):
        return None


def _cfg(item: dict) -> FeedCfg:
    """The source's fetch profile. A value that can't be used keeps its default."""
    kept: dict[str, Any] = {}
    for k in FeedCfg.model_fields:  # only the known fields: the model would keep any other
        if k in item:
            try:
                FeedCfg(**{k: item[k]})
            except ValueError:
                continue
            kept[k] = item[k]
    cfg = FeedCfg(**kept)
    cfg.tags = [t for t in (clean.one_line(x, 60) for x in cfg.tags[:20]) if t]
    cfg.sel = _text(cfg.sel, 300)
    if cfg.interval not in INTERVALS:
        cfg.interval = "inherit"
    if cfg.ft == "selector" and cfg.sel:
        try:
            fulltext.css_to_xpath(cfg.sel)
        except ValueError:
            cfg.ft, cfg.sel = "reader", ""
    return cfg


def _rules(v: Any) -> dict[str, Any]:
    """One folder's own rules."""
    out: dict[str, Any] = {}
    if isinstance(v, dict):
        cutoff = str(v.get("cutoff", ""))
        if re.fullmatch(r"[2-8]", cutoff):
            out["cutoff"] = cutoff
        if _str(v.get("schedule")) in INTERVALS:
            out["schedule"] = v["schedule"]
        if v.get("sort") in ("za", "most", "least"):  # A to Z is the rule left unset
            out["sort"] = v["sort"]
    return out


# ── restoring ────────────────────────────────────────────────────────────────

class _Preview(Exception):
    """Raised to roll a preview back."""


def restore(db: Database, data: dict[str, Any], apply: bool = False, replace_settings: bool = False) -> dict[str, Any]:
    """Add what the export has and this database doesn't. Without `apply` nothing is kept. Returns what happened."""
    try:
        with db.tx() as c:
            report = _merge(c, data, replace_settings and apply)
            if not apply:
                raise _Preview
    except _Preview:
        pass
    return report


def _merge(c: sqlite3.Connection, data: dict[str, Any], replace_settings: bool) -> dict[str, Any]:
    folders, folder_map, new_folders = _folders(c, data.get("folders", []))
    feeds, feed_map, new_feeds = _feeds(c, data.get("feeds", []), folder_map)
    saved = _saved(c, data.get("bookmarks", []), feed_map)
    changes, ignored = _settings(c, data, folder_map, new_folders, feed_map, new_feeds)
    if replace_settings and changes:
        settings.save(c, {x["key"]: x["to"] for x in changes})
    return {"exported": _text(data.get("exported"), 40), "folders": folders, "feeds": feeds, "saved": saved,
            "settings": {"changes": changes, "ignored": ignored, "replaced": bool(replace_settings and changes)}}


def _folders(c: sqlite3.Connection, items: list) -> tuple[dict, dict[str, str], set[str]]:
    """A folder is already here if one has its name, or failing that its id (it was renamed since)."""
    have = repo.list_folders(c)
    by_name, by_id = {f.name.casefold(): f for f in have}, {f.id: f for f in have}
    out: dict[str, Any] = {"add": [], "have": 0, "invalid": 0}
    mapped: dict[str, str] = {}
    new: set[str] = set()
    for item in items:
        name = clean.one_line(_str(item.get("name")), 80) if isinstance(item, dict) else ""
        if not name:
            out["invalid"] += 1
            continue
        theirs = _str(item.get("id"))
        folder = by_name.get(name.casefold()) or by_id.get(theirs)
        if folder is None:
            folder = opml.new_folder(c, name)
            if item.get("tone") in opml.TONES:
                folder = folder.model_copy(update={"tone": item["tone"]})
                repo.upsert_folder(c, folder)
            by_name[folder.name.casefold()] = by_id[folder.id] = folder
            new.add(folder.id)
            out["add"].append(folder.name)
        else:
            out["have"] += 1
        if theirs:
            mapped[theirs] = folder.id
    return out, mapped, new


def _feeds(c: sqlite3.Connection, items: list, folder_map: dict[str, str]) -> tuple[dict, dict[str, str], set[str]]:
    """A source is already here by the same test as an OPML import: its address, or its site and name."""
    have = repo.list_feeds(c)
    by_url = {f.url: f.id for f in have if f.url}
    by_name = {(f.domain, f.name.lower()): f.id for f in have}
    ids = {f.id for f in have}
    folder_names = {f.id: f.name for f in repo.list_folders(c)}
    out: dict[str, Any] = {"add": [], "have": 0, "invalid": 0}
    mapped: dict[str, str] = {}
    new: set[str] = set()
    for item in items:
        url = _url(item.get("url")) if isinstance(item, dict) else None
        name = clean.one_line(_str(item.get("name")), 200) if url else ""
        if not url or not name:
            out["invalid"] += 1
            continue
        domain = _str(item.get("domain"))
        domain = domain if len(domain) <= 200 and _DOMAIN.fullmatch(domain) else opml.domain_of(url)
        theirs = _str(item.get("id"))
        derived = opml.slug("u", url)  # the id a source added here by address gets; all an older export implies
        target = by_url.get(url) or by_name.get((domain, name.lower()))
        if target:
            out["have"] += 1
        else:
            folder = folder_map.get(_str(item.get("folder")))
            if folder is None:
                out["invalid"] += 1
                continue
            target = theirs if _ID.fullmatch(theirs) and theirs not in ids else derived
            n = 1
            while target in ids:
                n += 1
                target = f"{derived}-{n}"
            repo.upsert_feed(c, Feed(
                id=target, folder=folder, name=name, domain=domain, url=url,
                type=clean.one_line(_str(item.get("type")), 40) or "Other",
                country=clean.one_line(_str(item.get("country")), 3).upper() or "—",
                video=item.get("video") is True, paused=item.get("paused") is True, cfg=_cfg(item),
                sort=repo.next_feed_sort(c)))
            by_url[url] = by_name[(domain, name.lower())] = target
            ids.add(target)
            new.add(target)
            out["add"].append({"name": name, "url": url, "folder": folder_names[folder]})
        mapped.setdefault(derived, target)
        if theirs:
            mapped[theirs] = target
    return out, mapped, new


def _saved(c: sqlite3.Connection, items: list, feed_map: dict[str, str]) -> dict[str, int]:
    """Save each article again. One that is gone is rebuilt from the export, if its source is known."""
    ids = {f.id for f in repo.list_feeds(c)}
    marked = {b["article_id"] for b in repo.bookmarks(c)}
    out = {"add": 0, "have": 0, "invalid": 0}
    now = utc_now()
    for item in items:
        link = _url(item.get("link")) if isinstance(item, dict) else None
        if not link:
            out["invalid"] += 1
            continue
        row = repo.article_row_by_url(c, item["link"]) or repo.article_row_by_url(c, link)
        if row:
            article_id = row["id"]
        else:
            theirs = _str(item.get("f"))
            feed = feed_map.get(theirs) or (theirs if theirs in ids else None)
            title = " ".join(_text(item.get("h"), 400).split())
            at = _when(item.get("at"))
            if not feed or not title or not at:
                out["invalid"] += 1
                continue
            summary = _text(item.get("summary"), 4000)
            quality = item["q"] if item.get("q") in ("F", "P", "T") else "T"
            article_id = repo.insert_article(c, Article(
                id=0, feed=feed, title=title, text=_text(item.get("text"), 60000) or summary, url=link,
                guid=_text(item.get("guid"), 1000) or None, img=_url(item.get("img")), quality=quality,
                at=min(at, now), first_seen_at=now), summary=summary, content_hash=content_hash(title, summary))
            if quality == "F":  # its page needn't be fetched again, and mustn't replace the text
                repo.update_article(c, article_id, fulltext_at=to_iso(now), fulltext_note="restored from an export")
        if article_id in marked:
            out["have"] += 1
            continue
        saved_at = min(_when(item.get("savedAt")) or now, now)
        c.execute("INSERT INTO bookmarks(article_id,saved_at) VALUES(?,?)", (article_id, to_iso(saved_at)))
        marked.add(article_id)
        out["add"] += 1
    return out


def _settings(c: sqlite3.Connection, data: dict, folder_map: dict[str, str], new_folders: set[str],
              feed_map: dict[str, str], new_feeds: set[str]) -> tuple[list[dict], list[str]]:
    """First, what belongs to the things just added comes with them: a new folder's rules, and a new source's place
    among those you read. Then the settings that would change if the file's replaced yours: [{key, from, to}]."""
    theirs = data.get("settings", {})
    known = {f.id for f in repo.list_feeds(c)}
    raw_rules = theirs.get("folderRules") if isinstance(theirs.get("folderRules"), dict) else None
    rules = {folder_map[k]: _rules(v) for k, v in (raw_rules or {}).items() if k in folder_map}
    raw_mine = theirs.get("mySources") if isinstance(theirs.get("mySources"), list) else None
    mine = [feed_map.get(i, i) for i in raw_mine or [] if isinstance(i, str)]
    mine = list(dict.fromkeys(i for i in mine if i in known))

    now = settings.load(c)
    added_rules = {k: v for k, v in rules.items() if k in new_folders and v}
    added_mine = [i for i in mine if i in new_feeds]
    if added_rules or added_mine:
        settings.save(c, {"folderRules": {**now["folderRules"], **added_rules},
                          "mySources": (now["mySources"] + added_mine)[:200]})
        now = settings.load(c)

    wanted: dict[str, Any] = {}
    ignored: list[str] = []
    for key, value in theirs.items():
        if key in settings.RETIRED or key in UNUSED or key in ("folderRules", "folderTones", "folderOrder", "mySources"):
            continue
        if key == "mute" and isinstance(value, list):
            value = [w.strip() for w in value if isinstance(w, str) and w.strip()]  # an empty word would hide all
        try:
            wanted.update(settings.validate({key: value}))
        except (settings.SettingsError, TypeError):  # TypeError: a list or object where a choice belongs
            ignored.append(_text(key, 40))

    # What is kept per folder or source changes only for those the file knows; yours keep the rest.
    listed = set(folder_map.values())
    if raw_rules is not None:
        merged = {k: v for k, v in now["folderRules"].items() if k not in listed}
        wanted["folderRules"] = {**merged, **{k: v for k, v in rules.items() if v}}
    tones = {folder_map[f["id"]]: f["tone"] for f in data.get("folders", [])
             if isinstance(f, dict) and _str(f.get("id")) in folder_map and f.get("tone") in opml.TONES}
    own = {f.id: f.tone for f in repo.list_folders(c)}
    changed_tones = {k: t for k, t in tones.items() if now["folderTones"].get(k, own.get(k)) != t}
    if changed_tones:
        wanted["folderTones"] = {**now["folderTones"], **changed_tones}
    raw_order = theirs.get("folderOrder")
    if isinstance(raw_order, list):
        order = [folder_map[i] for i in raw_order if isinstance(i, str) and i in folder_map]
        wanted["folderOrder"] = list(dict.fromkeys(order + [i for i in now["folderOrder"] if i not in listed]))[:200]
    if raw_mine is not None:
        from_file = set(feed_map.values())
        wanted["mySources"] = ([i for i in now["mySources"] if i not in from_file] + mine)[:200]

    def same(key: str, a: Any, b: Any) -> bool:
        if key == "folderRules":
            return {k: v for k, v in a.items() if v} == {k: v for k, v in b.items() if v}
        return set(a) == set(b) if key == "mySources" else a == b

    return [{"key": k, "from": now[k], "to": v} for k, v in wanted.items() if not same(k, now[k], v)], ignored


# ── the database ─────────────────────────────────────────────────────────────

def copy_database(src: Path, out: Path) -> None:
    """A whole, checked copy in one file, safe to take while the app is writing (SQLite's backup API)."""
    with closing(sqlite3.connect(src.resolve().as_uri() + "?mode=ro", uri=True)) as s, closing(sqlite3.connect(out)) as d:
        s.backup(d)
        d.execute("PRAGMA journal_mode = DELETE")  # nothing left in a log beside the file
        ok = d.execute("PRAGMA integrity_check").fetchone()[0]
    if ok != "ok":
        out.unlink(missing_ok=True)
        raise RuntimeError(f"backup failed integrity check: {ok}")
