"""Repository: every SQL statement lives here. Functions take a sqlite3 connection."""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from collections.abc import Collection, Iterable, Sequence
from datetime import datetime
from html import unescape
from typing import Any

from .ingest.quality import WALL_NOTES
from .models import Article, Edit, Feed, FeedCfg, Folder, Story
from .time import parse_iso, to_iso, utc_now

J = json.dumps


_THESE = "(SELECT value FROM json_each(?))"  # `col IN _THESE` with a JSON list: any number of ids, one parameter


def _j(s: str | None, default: Any = None) -> Any:
    if s is None or s == "":
        return default
    return json.loads(s)


# ── meta / settings ──────────────────────────────────────────────────────────

def meta_get(c: sqlite3.Connection, key: str, default: str | None = None) -> str | None:
    r = c.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return r["value"] if r else default


def meta_set(c: sqlite3.Connection, key: str, value: str | None) -> None:
    if value is None:
        c.execute("DELETE FROM meta WHERE key=?", (key,))
    else:
        c.execute("INSERT INTO meta(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                  (key, value))


def clock(c: sqlite3.Connection) -> tuple[datetime, bool]:
    """(now, frozen). A test database can carry a frozen clock (meta "frozen_now"); a live one uses real time."""
    frozen = meta_get(c, "frozen_now")
    return (parse_iso(frozen), True) if frozen else (utc_now(), False)


def settings_get(c: sqlite3.Connection) -> dict[str, Any]:
    return {r["key"]: json.loads(r["value"]) for r in c.execute("SELECT key, value FROM settings")}


def settings_put(c: sqlite3.Connection, values: dict[str, Any]) -> None:
    c.executemany("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                  [(k, J(v)) for k, v in values.items()])


def settings_delete(c: sqlite3.Connection, keys: Iterable[str]) -> None:
    c.executemany("DELETE FROM settings WHERE key=?", [(k,) for k in keys])


# ── folders / feeds ──────────────────────────────────────────────────────────

def upsert_folder(c: sqlite3.Connection, f: Folder) -> None:
    c.execute("INSERT INTO folders(id,name,tone,sort) VALUES(?,?,?,?) "
              "ON CONFLICT(id) DO UPDATE SET name=excluded.name, tone=excluded.tone, sort=excluded.sort",
              (f.id, f.name, f.tone, f.sort))


def list_folders(c: sqlite3.Connection) -> list[Folder]:
    return [Folder(id=r["id"], name=r["name"], tone=r["tone"], sort=r["sort"])
            for r in c.execute("SELECT * FROM folders ORDER BY sort, id")]


def _feed(r: sqlite3.Row) -> Feed:
    return Feed(id=r["id"], folder=r["folder_id"], name=r["name"], domain=r["domain"], url=r["url"], type=r["type"],
                country=r["country"], video=bool(r["video"]), paused=bool(r["paused"]), health=r["health"],
                note=r["health_note"], cfg=FeedCfg(**_j(r["cfg"], {})), sort=r["sort"])


def upsert_feed(c: sqlite3.Connection, f: Feed) -> None:
    c.execute(
        "INSERT INTO feeds(id,folder_id,name,domain,url,type,country,video,paused,cfg,health,health_note,sort) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET folder_id=excluded.folder_id, "
        "name=excluded.name, domain=excluded.domain, url=excluded.url, type=excluded.type, country=excluded.country, "
        "video=excluded.video, paused=excluded.paused, cfg=excluded.cfg, health=excluded.health, "
        "health_note=excluded.health_note, sort=excluded.sort",
        (f.id, f.folder, f.name, f.domain, f.url, f.type, f.country, int(f.video), int(f.paused),
         f.cfg.model_dump_json(), f.health, f.note, f.sort))


def feeds_with_fetch_state(c: sqlite3.Connection) -> Iterable[tuple[Feed, sqlite3.Row]]:
    for row in c.execute("SELECT * FROM feeds ORDER BY sort, id"):
        yield _feed(row), row


def list_feeds(c: sqlite3.Connection) -> list[Feed]:
    return [feed for feed, _ in feeds_with_fetch_state(c)]


def get_feed(c: sqlite3.Connection, feed_id: str) -> Feed | None:
    r = c.execute("SELECT * FROM feeds WHERE id=?", (feed_id,)).fetchone()
    return _feed(r) if r else None


def feed_row(c: sqlite3.Connection, feed_id: str) -> sqlite3.Row | None:
    return c.execute("SELECT * FROM feeds WHERE id=?", (feed_id,)).fetchone()


def update_feed_fetch_state(c: sqlite3.Connection, feed_id: str, **cols: Any) -> None:
    allowed = {"etag", "last_modified", "last_ok_at", "last_fetch_at", "fail_count", "next_try_at", "health",
               "health_note"}
    bad = set(cols) - allowed
    if bad:
        raise ValueError(f"not fetch-state columns: {bad}")
    if cols:
        sets = ", ".join(f"{k}=?" for k in cols)
        c.execute(f"UPDATE feeds SET {sets} WHERE id=?", (*cols.values(), feed_id))


def forget_feed_address(c: sqlite3.Connection, feed_id: str, new_site: bool) -> None:
    """After its address changes: drop what was learned from fetching the old one, so the next run fetches the
    new one in full. Its articles stay. On a new site its icon is looked up again."""
    update_feed_fetch_state(c, feed_id, etag=None, last_modified=None, last_ok_at=None, last_fetch_at=None,
                            fail_count=0, next_try_at=None)
    c.execute("DELETE FROM feed_fetch_log WHERE feed_id=?", (feed_id,))
    if new_site:
        c.execute("UPDATE feeds SET icon=NULL, icon_note='', icon_checked=NULL WHERE id=?", (feed_id,))


def delete_feed(c: sqlite3.Connection, feed_id: str) -> int:
    """Remove a feed and what came from it; returns how many articles went. The database cascades to the
    articles and what hangs off them (vectors, edits, bookmarks, story membership). Here: stories left empty go,
    stories that go on take their time and folder from what is left, and a story whose saved facts quote or
    credit this outlet loses all of them (a later run extracts them again; none is rewritten)."""
    arts = c.execute("SELECT COUNT(*) FROM articles WHERE feed_id=?", (feed_id,)).fetchone()[0]
    ids = lambda sql, *a: {r[0] for r in c.execute(sql, a)}  # noqa: E731
    hit = ids("SELECT sa.story_id FROM story_articles sa JOIN articles a ON a.id=sa.article_id WHERE a.feed_id=?",
              feed_id)
    named = json.dumps(feed_id)  # how an outlet appears inside the saved JSON
    quoted = ids("SELECT story_id FROM facts WHERE feed_id=? OR instr(outlets, ?)", feed_id, named)
    quoted |= ids("SELECT story_id FROM story_facts WHERE instr(facts, ?)", named)
    c.execute("DELETE FROM feeds WHERE id=?", (feed_id,))
    for sid in quoted:
        drop_story_facts(c, sid)
    for sid in hit:
        left = c.execute("SELECT a.published_at, f.folder_id FROM story_articles sa JOIN articles a ON a.id=sa.article_id "
                         "JOIN feeds f ON f.id=a.feed_id WHERE sa.story_id=? ORDER BY a.published_at, a.id",
                         (sid,)).fetchall()
        if not left:
            c.execute("DELETE FROM stories WHERE id=?", (sid,))
            c.execute("DELETE FROM read_state WHERE story_id=?", (sid,))
            continue
        c.execute("UPDATE stories SET last_at=? WHERE id=?", (left[-1]["published_at"], sid))
        refile_story(c, sid)
    for key in ("paywall_hint", "furniture"):  # per-feed notes
        if raw := meta_get(c, key):
            v = json.loads(raw)
            if isinstance(v, list):
                meta_set(c, key, J([x for x in v if x != feed_id]))
            else:
                v.pop(feed_id, None)
                meta_set(c, key, J(v))
    return arts


def drop_story_facts(c: sqlite3.Connection, story_id: str) -> None:
    """Forget what was extracted for a story whose articles changed; a later run extracts it again."""
    c.execute("DELETE FROM facts WHERE story_id=?", (story_id,))
    c.execute("DELETE FROM story_facts WHERE story_id=?", (story_id,))
    c.execute("DELETE FROM fact_groups WHERE story_id=?", (story_id,))
    c.execute("UPDATE stories SET extracted=0, extract_sig=NULL WHERE id=?", (story_id,))


def refile_story(c: sqlite3.Connection, story_id: str) -> list[str]:
    """A story holds one folder's articles. It keeps its folder if any of its sources is still in it, else it takes its
    earliest article's (a source moved or was removed). Each other folder's articles leave for a new story of their
    own, and the old story loses its facts. Returns the new stories' ids."""
    rows = c.execute("SELECT a.id, a.published_at, f.folder_id FROM story_articles sa JOIN articles a ON "
                     "a.id=sa.article_id JOIN feeds f ON f.id=a.feed_id WHERE sa.story_id=? "
                     "ORDER BY a.published_at, a.id", (story_id,)).fetchall()
    have = c.execute("SELECT folder_id, lead_article_id FROM stories WHERE id=?", (story_id,)).fetchone()
    if not rows or not have:
        return []
    by_folder: dict[str, list[sqlite3.Row]] = {}
    for r in rows:
        by_folder.setdefault(r["folder_id"], []).append(r)
    home = have["folder_id"] if have["folder_id"] in by_folder else rows[0]["folder_id"]
    if home != have["folder_id"]:
        c.execute("UPDATE stories SET folder_id=? WHERE id=?", (home, story_id))
    stay = by_folder.pop(home)
    if not by_folder:
        return []
    drop_story_facts(c, story_id)
    c.execute("UPDATE stories SET last_at=? WHERE id=?", (stay[-1]["published_at"], story_id))
    if have["lead_article_id"] not in {None, *(r["id"] for r in stay)}:
        c.execute("UPDATE stories SET lead_article_id=NULL WHERE id=?", (story_id,))
    made = []
    for folder, moved in by_folder.items():
        new = f"s{moved[0]['id']}"
        while c.execute("SELECT 1 FROM stories WHERE id=?", (new,)).fetchone():
            new += "-split"
        c.execute("INSERT INTO stories(id,folder_id,created_at,last_at,seq) VALUES(?,?,?,?,?)",
                  (new, folder, moved[0]["published_at"], moved[-1]["published_at"], next_story_seq(c)))
        for r in moved:
            c.execute("UPDATE story_articles SET story_id=?, sim=NULL, join_rule=? WHERE article_id=?",
                      (new, J({"method": "split"}), r["id"]))
        c.execute("INSERT INTO read_state(story_id,read_at) SELECT ?, read_at FROM read_state WHERE story_id=?",
                  (new, story_id))
        log_story_event(c, story_id, "split", {"into": new, "folder": folder, "articles": len(moved)})
        made.append(new)
    return made


def refile_feed_stories(c: sqlite3.Connection, feed_id: str) -> None:
    """After a source moves to another folder."""
    for r in c.execute("SELECT DISTINCT sa.story_id FROM articles a JOIN story_articles sa ON sa.article_id=a.id "
                       "WHERE a.feed_id=?", (feed_id,)).fetchall():
        refile_story(c, r[0])


def delete_folder(c: sqlite3.Connection, folder_id: str) -> None:
    """Remove a folder that has no sources (the database refuses otherwise)."""
    under = [r[0] for r in c.execute("SELECT id FROM stories WHERE folder_id=?", (folder_id,))]
    for sid in under:
        refile_story(c, sid)
    for r in c.execute("SELECT id FROM stories WHERE folder_id=?", (folder_id,)).fetchall():  # no articles: nothing to keep
        c.execute("DELETE FROM stories WHERE id=?", (r[0],))
        c.execute("DELETE FROM read_state WHERE story_id=?", (r[0],))
    c.execute("DELETE FROM folders WHERE id=?", (folder_id,))


def forget_missing_icons(c: sqlite3.Connection, stored: Collection[str]) -> None:
    """Icons the database names but that aren't on disk: look for them again."""
    for r in c.execute("SELECT id, icon FROM feeds WHERE icon IS NOT NULL").fetchall():
        if r["icon"] not in stored:
            c.execute("UPDATE feeds SET icon=NULL, icon_checked=NULL WHERE id=?", (r["id"],))


def feeds_due_for_icon(c: sqlite3.Connection, missed_before: datetime, found_before: datetime) -> list[str]:
    """Sources never looked up, those where nothing was found before `missed_before`, and those whose icon was
    last checked before `found_before`."""
    return [r[0] for r in c.execute(
        "SELECT id FROM feeds WHERE icon_checked IS NULL OR icon_checked < CASE WHEN icon IS NULL THEN ? ELSE ? END "
        "ORDER BY sort, id", (to_iso(missed_before), to_iso(found_before)))]


def recent_article_urls(c: sqlite3.Connection, feed_id: str, limit: int = 30) -> list[str]:
    return [r[0] for r in c.execute("SELECT url FROM articles WHERE feed_id=? ORDER BY published_at DESC LIMIT ?",
                                    (feed_id, limit))]


def set_icon(c: sqlite3.Connection, feed_id: str, name: str | None, note: str, at: datetime) -> None:
    """Record a lookup. One that found nothing leaves an icon found earlier as it was."""
    c.execute("UPDATE feeds SET icon_note=CASE WHEN ?1 IS NULL AND icon IS NOT NULL THEN icon_note ELSE ?2 END, "
              "icon=COALESCE(?1, icon), icon_checked=?3 WHERE id=?4", (name, note, to_iso(at), feed_id))


def icons_in_use(c: sqlite3.Connection) -> set[str]:
    return {r[0] for r in c.execute("SELECT icon FROM feeds WHERE icon IS NOT NULL")}


def walled_feeds(c: sqlite3.Connection, feed_ids: Iterable[str], recent: int = 50) -> list[str]:
    """Those whose pages mostly stop at a subscribe wall: among the latest `recent` articles, more pages hit a wall
    than gave the article. Nothing else (a timeout, a block, a short page) says which, so it counts for neither."""
    walls = ",".join("?" * len(WALL_NOTES))
    return sorted(f for f in feed_ids if c.execute(
        f"SELECT TOTAL(fulltext_note IN ({walls})) > TOTAL(fulltext_at IS NOT NULL AND text_quality='F') FROM "
        "(SELECT fulltext_at, fulltext_note, text_quality FROM articles WHERE feed_id=? "
        "ORDER BY published_at DESC LIMIT ?)", (*WALL_NOTES, f, recent)).fetchone()[0])


def _item_keys(feed_id: str, url: str, guid: str | None) -> list[str]:
    """How an article is recognised after it is deleted: by its address, and by its ID within its feed."""
    names = [url] + ([f"{feed_id}\n{guid}"] if guid else [])
    return [hashlib.sha1(n.encode()).hexdigest()[:24] for n in names]


def was_deleted(c: sqlite3.Connection, feed_id: str, url: str, guid: str | None) -> bool:
    keys = _item_keys(feed_id, url, guid)
    return c.execute(f"SELECT 1 FROM deleted_items WHERE key IN ({','.join('?' * len(keys))})", keys).fetchone() is not None


def old_articles(c: sqlite3.Connection, cutoff: datetime) -> list[sqlite3.Row]:
    """The articles `delete_old` would delete at `cutoff`. Settings counts them before the choice is made."""
    return c.execute(
        "WITH latest AS (SELECT id FROM (SELECT id, ROW_NUMBER() OVER (PARTITION BY feed_id ORDER BY published_at DESC, "
        "id DESC) AS n FROM articles) WHERE n=1), "
        "a AS (SELECT x.id, x.feed_id, x.url, x.guid, sa.story_id, COALESCE(sa.story_id, '#' || x.id) AS grp, "
        "x.published_at >= ? OR x.id IN (SELECT article_id FROM bookmarks) OR x.id IN (SELECT id FROM latest) AS stays "
        "FROM articles x LEFT JOIN story_articles sa ON sa.article_id=x.id) "
        "SELECT id, feed_id, url, guid, story_id FROM a WHERE grp NOT IN (SELECT grp FROM a WHERE stays)",
        (to_iso(cutoff),)).fetchall()


def delete_old(c: sqlite3.Connection, cutoff: datetime) -> list[int]:
    """Delete articles published before `cutoff`, a whole story at a time, so no story is left in part and no saved
    fact loses its source. A story stays while any of its articles is newer, is saved, or is the latest its source
    has (so a quiet source still shows when it last published). Returns the ids deleted."""
    rows = old_articles(c, cutoff)
    if not rows:
        return []
    c.executemany("INSERT OR IGNORE INTO deleted_items(key) VALUES(?)",
                  [(k,) for r in rows for k in _item_keys(r["feed_id"], r["url"], r["guid"])])
    stories = J(sorted({r["story_id"] for r in rows if r["story_id"]}))
    # stories first: the database drops their links and facts with them
    c.execute(f"DELETE FROM stories WHERE id IN {_THESE}", (stories,))
    c.execute(f"DELETE FROM read_state WHERE story_id IN {_THESE}", (stories,))
    c.execute(f"DELETE FROM story_events WHERE story_id IN {_THESE}", (stories,))
    ids = [r["id"] for r in rows]
    c.execute(f"DELETE FROM articles WHERE id IN {_THESE}", (J(ids),))
    return ids


def next_feed_sort(c: sqlite3.Connection) -> int:
    return c.execute("SELECT COALESCE(MAX(sort),-1)+1 FROM feeds").fetchone()[0]


def next_folder_sort(c: sqlite3.Connection) -> int:
    return c.execute("SELECT COALESCE(MAX(sort),-1)+1 FROM folders").fetchone()[0]


# ── articles ─────────────────────────────────────────────────────────────────

_ART_SQL = ("SELECT a.*, sa.story_id, sa.sim FROM articles a LEFT JOIN story_articles sa ON sa.article_id = a.id")


def article_from_row(r: sqlite3.Row) -> Article:
    return Article(id=r["id"], feed=r["feed_id"], title=r["title"], text=r["text"], url=r["url"], guid=r["guid"],
                   img=r["img"], quality=r["text_quality"],
                   # frozen test databases are read as they are, without the later columns
                   image=r["image"] if "image" in r.keys() else None, at=parse_iso(r["published_at"]),
                   first_seen_at=parse_iso(r["first_seen_at"]), story=r["story_id"], sim=r["sim"])


def insert_article(c: sqlite3.Connection, a: Article, summary: str | None = None, content_hash: str = "",
                   explicit_id: bool = False) -> int:
    cols = ("feed_id", "guid", "url", "title", "summary", "text", "text_quality", "img", "published_at",
            "first_seen_at", "content_hash")
    vals = (a.feed, a.guid, a.url, a.title, a.text if summary is None else summary, a.text, a.quality, a.img,
            to_iso(a.at), to_iso(a.first_seen_at or utc_now()), content_hash)
    if explicit_id:
        cols, vals = ("id", *cols), (a.id, *vals)
    cur = c.execute(f"INSERT INTO articles({','.join(cols)}) VALUES({','.join('?' * len(cols))})", vals)
    return cur.lastrowid if not explicit_id else a.id


def page_articles(c: sqlite3.Connection, since: datetime | None) -> list[sqlite3.Row]:
    """Project the Article inputs. Leave UTF-8 bodies as bytes for hashing. Article validates and
    decodes them only on a miss. Keep the older schema and non-UTF-8 database fallbacks."""
    body = "CAST(a.text AS BLOB)" if c.execute("PRAGMA encoding").fetchone()[0] == "UTF-8" else "a.text"
    image = "a.image" if any(r["name"] == "image" for r in c.execute("PRAGMA table_info(articles)")) else "NULL"
    where = " WHERE a.published_at >= ?" if since else ""
    return c.execute(
        f"SELECT a.id, a.feed_id, a.title, {body} AS text, a.url, a.guid, a.img, a.text_quality, {image} AS image, "
        "a.published_at, a.first_seen_at, sa.story_id, sa.sim FROM articles a "
        "LEFT JOIN story_articles sa ON sa.article_id=a.id" + where + " ORDER BY a.published_at, a.id",
        (to_iso(since),) if since else ()).fetchall()


def page_stories(c: sqlite3.Connection, ids: Collection[str]) -> list[sqlite3.Row]:
    return c.execute(f"SELECT id, folder_id, topic, extracted, seq FROM stories WHERE id IN {_THESE} "
                     "ORDER BY +seq, rowid", (J(list(ids)),)).fetchall()


def page_evidence(c: sqlite3.Connection, ids: Collection[str]) -> Iterable[sqlite3.Row]:
    """The saved results AND proposals (including evidence used to bind legacy quotes)."""
    args = (J(list(ids)),)
    yield from c.execute(f"SELECT * FROM story_facts WHERE story_id IN {_THESE} ORDER BY story_id", args)
    yield from c.execute(f"SELECT * FROM facts WHERE story_id IN {_THESE} ORDER BY story_id, ord, id", args)


def list_articles(c: sqlite3.Connection, since: datetime | None = None, until: datetime | None = None) -> list[Article]:
    q, args = _ART_SQL + " WHERE 1=1", []
    if since:
        q += " AND a.published_at >= ?"
        args.append(to_iso(since))
    if until:
        q += " AND a.published_at <= ?"
        args.append(to_iso(until))
    return [article_from_row(r) for r in c.execute(q + " ORDER BY a.published_at, a.id", args)]


def get_article(c: sqlite3.Connection, article_id: int) -> Article | None:
    r = c.execute(_ART_SQL + " WHERE a.id=?", (article_id,)).fetchone()
    return article_from_row(r) if r else None


def article_row_by_url(c: sqlite3.Connection, url: str) -> sqlite3.Row | None:
    return c.execute("SELECT * FROM articles WHERE url=?", (url,)).fetchone()


def article_row_by_guid(c: sqlite3.Connection, feed_id: str, guid: str) -> sqlite3.Row | None:
    return c.execute("SELECT * FROM articles WHERE feed_id=? AND guid=?", (feed_id, guid)).fetchone()


def update_article(c: sqlite3.Connection, article_id: int, **cols: Any) -> None:
    allowed = {"title", "summary", "text", "text_quality", "img", "content_hash", "fulltext_at", "fulltext_note"}
    if set(cols) - allowed:
        raise ValueError(f"bad article columns: {set(cols) - allowed}")
    if cols:
        c.execute(f"UPDATE articles SET {', '.join(f'{k}=?' for k in cols)} WHERE id=?", (*cols.values(), article_id))


FURNITURE_HEAD = 300  # characters of an opening that two real articles never share word for word


def drop_page_furniture(c: sqlite3.Connection, since: datetime | None = None, also: Collection[int] = ()) -> list[int]:
    """Extraction can return a page's furniture (a list of other headlines) instead of the article. It shows
    as full text that opens exactly like another article's from the same feed: put those back on the feed's own
    summary and forget their vectors. The openings are remembered, so one more copy arriving alone is caught.
    With `since`, only articles published from then on, plus `also` (just fetched), are looked at: the whole
    archive otherwise. Returns the ids reset."""
    known: dict[str, list[str]] = json.loads(meta_get(c, "furniture") or "{}")
    openings: dict[tuple[str, str], list[int]] = {}
    # +text_quality: not something to search by, or SQLite may read every article to test it
    q = "SELECT id, feed_id, substr(text, 1, ?) AS head FROM articles WHERE +text_quality='F' AND length(text) >= ?"
    args = [FURNITURE_HEAD, FURNITURE_HEAD]
    if since:  # ids from the date index. UNION ALL: a plain UNION sorts both lists, walking every article (IN
        q += " AND id IN (SELECT id FROM articles WHERE published_at >= ? UNION ALL SELECT value FROM json_each(?))"
        args += [to_iso(since), J(sorted(also))]  # ignores repeats anyway)
    for r in c.execute(q + " ORDER BY +id", args):
        openings.setdefault((r["feed_id"], hashlib.sha1(r["head"].encode()).hexdigest()), []).append(r["id"])
    reset: list[int] = []
    for (feed, digest), ids in openings.items():
        if len(ids) < 2 and digest not in known.get(feed, []):
            continue
        if digest not in known.setdefault(feed, []):
            known[feed].append(digest)
        reset += ids
    for i in reset:
        c.execute("UPDATE articles SET text=summary, text_quality='T', "
                  "fulltext_note='page furniture, not the article: kept the feed summary' WHERE id=?", (i,))
        c.execute("DELETE FROM embeddings WHERE article_id=?", (i,))
    if reset:
        meta_set(c, "furniture", J(known))
    return sorted(reset)


def image_queue(c: sqlite3.Connection, since: datetime, tries: int, limit: int) -> list[sqlite3.Row]:
    """Headline images still to fetch, newest first: for articles published since `since`, and saved ones."""
    want = "a.image IS NULL AND a.image_tries < ? AND a.img <> ''"
    return c.execute(
        f"SELECT a.id, a.feed_id, a.img, a.image_tries, a.published_at FROM articles a "
        f"WHERE a.published_at >= ? AND {want} UNION "
        f"SELECT a.id, a.feed_id, a.img, a.image_tries, a.published_at FROM bookmarks b CROSS JOIN articles a "
        f"ON a.id=b.article_id WHERE {want} ORDER BY published_at DESC LIMIT ?",  # CROSS: from the saved ones
        (to_iso(since), tries, tries, limit)).fetchall()


def set_image(c: sqlite3.Connection, article_id: int, name: str | None, note: str, tries: int) -> None:
    c.execute("UPDATE articles SET image=?, image_note=?, image_tries=? WHERE id=?", (name, note, tries, article_id))


def drop_old_images(c: sqlite3.Connection, since: datetime) -> int:
    """Let go of pictures the page no longer shows (older than the window and not saved). The address stays, so a
    wider window fetches them again. The files go when `images.sweep` finds nothing using them."""
    return c.execute("UPDATE articles SET image=NULL, image_tries=0 WHERE image IS NOT NULL AND published_at < ? "
                     "AND id NOT IN (SELECT article_id FROM bookmarks)", (to_iso(since),)).rowcount


def forget_missing_images(c: sqlite3.Connection, stored: Collection[str]) -> int:
    """Pictures the database names but that aren't on disk (a restored backup, a cleared folder): fetch them again."""
    gone = sorted(images_in_use(c) - set(stored))
    return sum(c.execute("UPDATE articles SET image=NULL, image_tries=0 WHERE image IS NOT NULL AND published_at >= '' "
                         f"AND image IN ({','.join('?' * len(part))})", part).rowcount
               for part in (gone[i:i + 500] for i in range(0, len(gone), 500)))


def images_in_use(c: sqlite3.Connection) -> set[str]:
    return {r[0] for r in c.execute("SELECT image FROM articles WHERE image IS NOT NULL")}


def forget_vectors(c: sqlite3.Connection, article_id: int) -> None:
    c.execute("DELETE FROM embeddings WHERE article_id=?", (article_id,))


def article_text_counts(c: sqlite3.Connection, since: datetime) -> dict[str, int]:
    return {r[0]: r[1] for r in c.execute("SELECT text_quality, COUNT(*) FROM articles WHERE published_at >= ? "
                                          "GROUP BY +text_quality", (to_iso(since),))}


# ── revisions (edits) ────────────────────────────────────────────────────────

def add_revision(c: sqlite3.Connection, e: Edit) -> None:
    c.execute("INSERT INTO article_revisions(article_id,field,old,new,seen_at) VALUES(?,?,?,?,?)",
              (e.article_id, e.field, e.old, e.new, to_iso(e.seen_at)))


def list_revisions(c: sqlite3.Connection, article_ids: Collection[int] | None = None) -> list[Edit]:
    return [Edit(article_id=r["article_id"], field=r["field"], old=r["old"], new=r["new"],
                 seen_at=parse_iso(r["seen_at"]))
            for r in (c.execute("SELECT * FROM article_revisions ORDER BY seen_at, id") if article_ids is None else
                      c.execute(f"SELECT * FROM article_revisions WHERE article_id IN {_THESE} ORDER BY +seen_at, id",
                                (J(list(article_ids)),)))]


# ── stories ──────────────────────────────────────────────────────────────────

def article_ids_in_play(c: sqlite3.Connection, since: datetime) -> list[int]:
    """Articles published since `since`, and any older one still in no story, oldest first. Reads only those."""
    return [r[0] for r in c.execute(
        "SELECT id, published_at FROM articles WHERE published_at >= ?1 UNION ALL "
        "SELECT id, published_at FROM articles WHERE waiting=1 AND published_at < ?1 ORDER BY published_at, id",
        (to_iso(since),))]


def next_story_seq(c: sqlite3.Connection) -> int:
    return c.execute("SELECT COALESCE(MAX(seq),-1)+1 FROM stories").fetchone()[0]


def create_story(c: sqlite3.Connection, story_id: str, folder: str, at: datetime, topic: str | None = None,
                 seq: int | None = None) -> None:
    c.execute("INSERT INTO stories(id,folder_id,topic,created_at,last_at,seq) VALUES(?,?,?,?,?,?)",
              (story_id, folder, topic, to_iso(at), to_iso(at), next_story_seq(c) if seq is None else seq))


def add_to_story(c: sqlite3.Connection, story_id: str, article_id: int, at: datetime, sim: float | None = None,
                 *, rule: dict | None = None) -> None:
    c.execute("INSERT INTO story_articles(story_id,article_id,sim,joined_at,join_rule) VALUES(?,?,?,?,?)",
              (story_id, article_id, sim, to_iso(at), J(rule) if rule else None))
    c.execute("UPDATE stories SET last_at=MAX(last_at, ?) WHERE id=?", (to_iso(at), story_id))


def list_stories(c: sqlite3.Connection, with_facts: bool = True, ids: Collection[str] | None = None) -> list[Story]:
    """Stories in creation order: all of them, or those in `ids`."""
    if ids is None:
        rows = c.execute("SELECT * FROM stories ORDER BY seq, rowid").fetchall()
    else:  # +seq: find them by id, then sort, rather than walking every story in order
        rows = c.execute(f"SELECT * FROM stories WHERE id IN {_THESE} ORDER BY +seq, rowid", (J(list(ids)),)).fetchall()
    facts = load_proposals_all(c, ids) if with_facts else {}
    checked = load_story_facts_all(c, ids) if with_facts else {}
    return [Story(id=r["id"], folder=r["folder_id"], topic=r["topic"], created_at=parse_iso(r["created_at"]),
                  last_at=parse_iso(r["last_at"]), tier=r["tier"], lead_article_id=r["lead_article_id"],
                  facts=facts.get(r["id"]) if r["id"] not in checked else None,
                  checked=checked.get(r["id"])) for r in rows]


def story_flags(c: sqlite3.Connection, ids: Collection[str]) -> dict[str, sqlite3.Row]:
    return {r["id"]: r for r in c.execute(f"SELECT id, extracted, extract_sig, tier FROM stories WHERE id IN {_THESE}",
                                          (J(list(ids)),))}


def set_story_derived(c: sqlite3.Connection, rows: Sequence[tuple[str, str, int | None]]) -> None:
    """(story_id, tier, lead_article_id). A lead whose source was removed since it was chosen is left empty."""
    c.executemany("UPDATE stories SET tier=?, lead_article_id=(SELECT id FROM articles WHERE id=?) WHERE id=?",
                  [(t, lead, sid) for sid, t, lead in rows])


def set_story_extracted(c: sqlite3.Connection, story_id: str, sig: str | None, on_demand: bool = False) -> None:
    c.execute("UPDATE stories SET extract_sig=?, extracted=MAX(extracted, ?) WHERE id=?",
              (sig, int(on_demand), story_id))


def log_story_event(c: sqlite3.Connection, story_id: str, kind: str, detail: dict) -> None:
    c.execute("INSERT INTO story_events(story_id,kind,detail,at) VALUES(?,?,?,?)",
              (story_id, kind, J(detail), to_iso(utc_now())))


# ── facts ────────────────────────────────────────────────────────────────────

def _article_for(c: sqlite3.Connection, story_id: str, feed_id: str) -> int | None:
    r = c.execute("SELECT a.id FROM articles a JOIN story_articles sa ON sa.article_id=a.id "
                  "WHERE sa.story_id=? AND a.feed_id=? ORDER BY a.published_at, a.id LIMIT 1",
                  (story_id, feed_id)).fetchone()
    return r[0] if r else None


def save_proposals(c: sqlite3.Connection, story_id: str, facts: dict, run_id: int | None = None) -> None:
    """Replace a story's proposed facts, a dict of lines (pre-gate)."""
    c.execute("DELETE FROM facts WHERE story_id=?", (story_id,))
    ord_ = 0
    rows = []

    def add(kind, text, q, outlets, who=None, claim_kind=None, label=None, pre=0, detail=None):
        nonlocal ord_
        rows.append((story_id, _article_for(c, story_id, q["o"]), q["o"], kind, text, q["t"], who, claim_kind, label,
                     J(outlets), ord_, pre, J(detail or {}), run_id))
        ord_ += 1

    for r in facts.get("shared", []):
        add("shared", r["t"], r["q"], r["o"])
    for r in facts.get("unique", []):
        add("unique", r["t"], r["q"], r["o"])
    for r in facts.get("claims", []):
        add("claim", r["t"], r["q"], r["o"], who=r.get("who"), claim_kind=r.get("kind"))
    for g in facts.get("numbers", []):
        for v in g["vals"]:
            add("figure", v["v"], v["q"], v["o"], label=g["label"])
    for d in facts.get("dropped", []):
        detail = {k: d[k] for k in ("closest", "sim") if k in d}
        add("shared", d["t"], d["q"], d["o"], pre=1, detail=detail)
    c.executemany("INSERT INTO facts(story_id,article_id,feed_id,kind,text,quote,who,claim_kind,label,outlets,ord,"
                  "pre_dropped,drop_detail,run_id) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)


def _rows_to_facts(rows: Sequence[sqlite3.Row]) -> dict:
    f: dict[str, Any] = {"shared": [], "numbers": [], "unique": [], "claims": [], "dropped": []}
    groups: dict[str, dict] = {}
    for r in rows:
        q = {"o": r["feed_id"], "t": r["quote"]}
        outlets = _j(r["outlets"], [])
        if r["pre_dropped"]:
            f["dropped"].append({"t": r["text"], "o": r["feed_id"], "q": q, **_j(r["drop_detail"], {})})
        elif r["kind"] in ("shared", "unique"):
            f[r["kind"]].append({"t": r["text"], "o": outlets, "q": q})
        elif r["kind"] == "claim":
            f["claims"].append({"who": r["who"], "t": r["text"], "kind": r["claim_kind"], "o": outlets, "q": q})
        else:
            g = groups.get(r["label"])
            if g is None:
                g = groups[r["label"]] = {"label": r["label"], "vals": []}
                f["numbers"].append(g)
            g["vals"].append({"v": r["text"], "o": outlets, "q": q})
    return f


def load_proposals_all(c: sqlite3.Connection, ids: Collection[str] | None = None) -> dict[str, dict]:
    """The saved model rows by story: every story, or those in `ids`."""
    where, args = "", ()
    if ids is not None:
        args = (J(list(ids)),)
        where = f" WHERE story_id IN {_THESE}"
    by: dict[str, list] = {}
    for r in c.execute(f"SELECT * FROM facts{where} ORDER BY story_id, ord, id", args):
        by.setdefault(r["story_id"], []).append(r)
    return {sid: _rows_to_facts(rows) for sid, rows in by.items()}


def save_gate_status(c: sqlite3.Connection, story_id: str, checked: dict, run_id: int | None = None) -> dict[str, int]:
    """Persist the gate's decision for each proposed row. Returns counts by status."""
    rows = c.execute("SELECT id, feed_id, text, quote, kind, pre_dropped FROM facts WHERE story_id=? ORDER BY ord, id",
                     (story_id,)).fetchall()
    key = lambda o, t, q: (o, t, q)  # noqa: E731
    status: dict[tuple, tuple[str, str | None, dict]] = {}
    for r in [*checked.get("shared", []), *checked.get("unique", []), *checked.get("claims", [])]:
        st = "moved" if r.get("moved") else "verified"
        status[key(r["q"]["o"], r["t"], r["q"]["t"])] = (st, None, {"sentence": r["sentence"]} if r.get("moved") else {})
    for g in checked.get("numbers", []):
        for v in g["vals"]:
            status[key(v["q"]["o"], v["v"], v["q"]["t"])] = ("verified", None, {})
    for d in checked.get("dropped", []):
        detail = {k: d[k] for k in ("miss", "have", "closest", "sim") if k in d}
        status[key(d["q"]["o"], d["t"], d["q"]["t"])] = ("dropped", d.get("why", "missing"), detail)
    counts = {"verified": 0, "moved": 0, "dropped": 0}
    for r in rows:
        st, why, detail = status.get(key(r["feed_id"], r["text"], r["quote"]), ("dropped", "figure_unpaired", {}))
        counts[st] += 1
        c.execute("UPDATE facts SET status=?, drop_reason=?, drop_detail=?, run_id=COALESCE(?, run_id) WHERE id=?",
                  (st, why, J(detail), run_id, r["id"]))
    return counts


def save_pipeline_rows(c: sqlite3.Connection, story_id: str, rows: list[dict], run_id: int | None) -> None:
    """Per-article model output with the gate's verdict, one row per fact (for drop-rate stats)."""
    c.execute("DELETE FROM facts WHERE story_id=?", (story_id,))
    c.executemany(
        "INSERT INTO facts(story_id,article_id,feed_id,kind,text,quote,who,claim_kind,label,outlets,ord,status,"
        "drop_reason,drop_detail,run_id) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        [(story_id, r.get("article"), r["q"]["o"], r["kind"], r["t"], r["q"]["t"], r.get("who"), r.get("claim_kind"),
          r.get("label"), J(r["o"]), i, r.get("status"), (r.get("info") or {}).get("why"), J(r.get("info") or {}), run_id)
         for i, r in enumerate(rows)])


def save_story_facts(c: sqlite3.Connection, story_id: str, facts: dict, run_id: int | None, model: str | None,
                     prompt_version: str | None, sig: str | None, on_demand: bool = False) -> None:
    c.execute("INSERT INTO story_facts(story_id,run_id,model,prompt_version,facts,sig,on_demand,created_at) "
              "VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(story_id) DO UPDATE SET run_id=excluded.run_id, model=excluded.model, "
              "prompt_version=excluded.prompt_version, facts=excluded.facts, sig=excluded.sig, "
              "on_demand=excluded.on_demand, created_at=excluded.created_at",
              (story_id, run_id, model, prompt_version, J(facts), sig, int(on_demand), to_iso(utc_now())))
    c.execute("UPDATE stories SET extract_sig=? WHERE id=?", (sig, story_id))


def load_story_facts_all(c: sqlite3.Connection, ids: Collection[str] | None = None) -> dict[str, dict]:
    rows = c.execute("SELECT * FROM story_facts") if ids is None else c.execute(
        f"SELECT * FROM story_facts WHERE story_id IN {_THESE}", (J(list(ids)),))
    return bind_saved_quotes(c, {r["story_id"]: {**json.loads(r["facts"]), "model": r["model"],
                                                 "prompt": r["prompt_version"]} for r in rows})


def bind_saved_quotes(c: sqlite3.Connection, saved: dict[str, dict]) -> dict[str, dict]:
    """Give each quote saved without an article id the article its extraction read, from that extraction's proposals.
    A line that points elsewhere is marked for `verify.check_lines` to repair. Ambiguous evidence stays unbound.
    Mutates and returns `saved` ({story: result}): pass copies of results that will be written back."""
    legacy = {sid: rows for sid, facts in saved.items() if (rows := [
        row for key in ("shared", "unique", "claims", "dropped") for row in facts.get(key, [])
        if row.get("q") and row["q"].get("a") is None
    ])}
    if not legacy:
        return saved
    proposals: dict[str, dict[tuple[str, str], dict[str, set[int]]]] = {}
    for r in c.execute(
        "SELECT p.story_id, p.feed_id, p.article_id, p.text, p.label, p.quote, p.kind, p.status FROM facts p "
        "JOIN story_facts s ON s.story_id=p.story_id AND s.run_id IS p.run_id "
        f"WHERE p.story_id IN {_THESE} AND p.article_id IS NOT NULL", (J(list(legacy)),)
    ):
        words = r["text"]
        if r["kind"] == "figure" and r["label"] and r["status"] != "dropped":
            words = f"{r['label']}: {words}"
        by_words = proposals.setdefault(r["story_id"], {}).setdefault((r["feed_id"], words), {})
        by_words.setdefault(r["quote"], set()).add(r["article_id"])
        if r["kind"] == "figure" and r["label"] and r["status"] == "dropped":
            by_words = proposals[r["story_id"]].setdefault((r["feed_id"], f"{r['label']}: {words}"), {})
            by_words.setdefault(r["quote"], set()).add(r["article_id"])

    for sid, rows in legacy.items():
        index = proposals.get(sid, {})
        for row in rows:
            q = row["q"]
            evidence: set[int] = set()
            for line in row.get("lines", []):
                article = _proposal_article(index.get((line["o"], line["said"]), {}), line["q"])
                if article is None:
                    continue
                if line["a"] != article:
                    line["_read_article"] = article
                if line["o"] == q["o"] and line["q"] == q["t"]:
                    evidence.add(article)
            article = next(iter(evidence)) if len(evidence) == 1 else _proposal_article(
                index.get((q["o"], row["t"]), {}), q["t"])
            if article is not None:
                q["a"] = article
    return saved


def _proposal_article(quotes: dict[str, set[int]], quote: str) -> int | None:
    # A figure's displayed quote can be wider than the proposal's quote. In that case the wording must be unique.
    articles = quotes[quote] if quote in quotes else set().union(*quotes.values())
    return next(iter(articles)) if len(articles) == 1 else None


def story_facts_raw(c: sqlite3.Connection, ids: Collection[str]) -> dict[str, tuple[dict, str]]:
    """{story: (saved result as stored, when it was saved)} for those of `ids` that have one."""
    return {r["story_id"]: (json.loads(r["facts"]), r["created_at"])
            for r in c.execute(f"SELECT story_id, facts, created_at FROM story_facts WHERE story_id IN {_THESE}",
                               (J(list(ids)),))}


def update_story_facts(c: sqlite3.Connection, story_id: str, facts: dict, created_at: str) -> int:
    """Rewrite a saved result in place, unless the story was extracted again since it was read. Returns 1 if it was."""
    return c.execute("UPDATE story_facts SET facts=? WHERE story_id=? AND created_at=?",
                     (J(facts), story_id, created_at)).rowcount


def followed(c: sqlite3.Connection) -> set[str]:
    """Stories read from their newest development: the user asked whether they had moved (pipeline/refresh.py)."""
    return set(json.loads(meta_get(c, "follow_latest") or "[]"))


def follow(c: sqlite3.Connection, story_id: str) -> None:
    keep = {r[0] for r in c.execute("SELECT id FROM stories")}  # stories that are gone drop off the list
    meta_set(c, "follow_latest", json.dumps(sorted((followed(c) | {story_id}) & keep)))


def mark_refreshed(c: sqlite3.Connection, story_id: str, at: datetime) -> None:
    """Remember when Refresh last checked a story (the reader's "Updated"), whether or not anything changed."""
    keep = {r[0] for r in c.execute("SELECT id FROM stories")}
    done = {k: v for k, v in json.loads(meta_get(c, "refreshed_at") or "{}").items() if k in keep}
    done[story_id] = to_iso(at)
    meta_set(c, "refreshed_at", json.dumps(done, sort_keys=True))


def story_checked(c: sqlite3.Connection, ids: Collection[str]) -> dict[str, datetime]:
    """Per story: the later of when its facts were last read and when Refresh last checked it."""
    out: dict[str, datetime] = {}
    ids = set(ids)
    for r in c.execute("SELECT story_id, created_at FROM story_facts"):
        if r["story_id"] in ids and (t := parse_iso(r["created_at"])):
            out[r["story_id"]] = t
    for sid, at in json.loads(meta_get(c, "refreshed_at") or "{}").items():
        if sid in ids and (t := parse_iso(at)) and (sid not in out or t > out[sid]):
            out[sid] = t
    return out


def story_fact_meta(c: sqlite3.Connection) -> dict[str, sqlite3.Row]:
    return {r["story_id"]: r for r in c.execute("SELECT story_id, sig, on_demand, created_at, model FROM story_facts")}


# ── bookmarks / read state ──────────────────────────────────────────────────

def bookmarks(c: sqlite3.Connection) -> list[sqlite3.Row]:
    return c.execute("SELECT article_id, saved_at FROM bookmarks ORDER BY saved_at DESC, article_id DESC").fetchall()


def bookmark_set(c: sqlite3.Connection, article_id: int, on: bool) -> None:
    if on:
        c.execute("INSERT OR IGNORE INTO bookmarks(article_id,saved_at) VALUES(?,?)", (article_id, to_iso(utc_now())))
    else:
        c.execute("DELETE FROM bookmarks WHERE article_id=?", (article_id,))


def read_ids(c: sqlite3.Connection, story_ids: Collection[str]) -> list[str]:
    """Which of these stories have been read, oldest read first."""
    return [r[0] for r in c.execute(f"SELECT story_id FROM read_state WHERE story_id IN {_THESE} ORDER BY +read_at",
                                    (J(list(story_ids)),))]


def read_set(c: sqlite3.Connection, story_id: str, on: bool) -> None:
    if on:
        c.execute("INSERT INTO read_state(story_id,read_at) VALUES(?,?) ON CONFLICT(story_id) DO NOTHING",
                  (story_id, to_iso(utc_now())))
    else:
        c.execute("DELETE FROM read_state WHERE story_id=?", (story_id,))


# ── runs / logs / llm calls ─────────────────────────────────────────────────

def run_create(c: sqlite3.Connection, trigger: str, model: str | None, prompt_version: str | None,
               stages: list[str] | None = None, resume_id: int | None = None) -> int:
    stats = {} if stages is None else {"_pending": stages, "_extract": "extract" in stages and "diff" in stages}
    if resume_id is not None:
        c.execute("UPDATE runs SET stats=json_remove(stats, '$._pending') WHERE id=?", (resume_id,))
    return c.execute("INSERT INTO runs(started_at,trigger,model,prompt_version,stats) VALUES(?,?,?,?,?)",
                     (to_iso(utc_now()), trigger, model, prompt_version, J(stats))).lastrowid


def run_checkpoint(c: sqlite3.Connection, run_id: int, stats: dict) -> None:
    c.execute("UPDATE runs SET stats=? WHERE id=? AND status='running'", (J(stats), run_id))


def run_progress(c: sqlite3.Connection, run_id: int) -> dict:
    return _j(c.execute("SELECT stats FROM runs WHERE id=?", (run_id,)).fetchone()["stats"], {})


def public_run_stats(stats: dict) -> dict:
    return {k: v for k, v in stats.items() if not k.startswith("_")}


def run_set_model(c: sqlite3.Connection, run_id: int, model: str | None, prompt_version: str | None) -> None:
    c.execute("UPDATE runs SET model=COALESCE(?, model), prompt_version=COALESCE(?, prompt_version) WHERE id=?",
              (model, prompt_version, run_id))


def run_finish(c: sqlite3.Connection, run_id: int, status: str, stats: dict) -> None:
    c.execute("UPDATE runs SET finished_at=?, status=?, stats=? WHERE id=?", (to_iso(utc_now()), status, J(stats), run_id))


def model_output(c: sqlite3.Connection, key: str) -> dict | None:
    r = c.execute("SELECT data, cut_off FROM model_outputs WHERE key=?", (key,)).fetchone()
    return {"data": json.loads(r["data"]), "cut_off": bool(r["cut_off"])} if r else None


def save_model_output(c: sqlite3.Connection, key: str, article_id: int, data: dict, cut_off: bool) -> None:
    """Nothing is saved for an article deleted while the model was reading it."""
    c.execute("INSERT OR REPLACE INTO model_outputs(key, article_id, data, cut_off, at) "
              "SELECT ?, id, ?, ?, ? FROM articles WHERE id=?",
              (key, J(data), int(cut_off), to_iso(utc_now()), article_id))


def last_fetch_started(c: sqlite3.Connection) -> datetime | None:
    """When at least half of the feeds that aren't paused were last fetched: the later of the latest finished run
    that fetched that many and the feeds' own times. One that fetched only a few (a new feed, a faster folder's)
    leaves the rest due. The feeds' times count a run stopped before it could record what it did (a restart), which
    otherwise left the scheduler fetching at once, finding nothing due, and waiting a whole interval."""
    r = c.execute("SELECT started_at FROM runs WHERE json_extract(stats, '$.fetched') > 0 AND "
                  "json_extract(stats, '$.fetched') * 2 >= (SELECT COUNT(*) FROM feeds WHERE paused = 0) "
                  "ORDER BY id DESC LIMIT 1").fetchone()
    by_run = parse_iso(r["started_at"]) if r else None
    n = c.execute("SELECT COUNT(*) FROM feeds WHERE paused = 0").fetchone()[0]
    f = c.execute("SELECT last_fetch_at FROM feeds WHERE paused = 0 AND last_fetch_at IS NOT NULL "
                  "ORDER BY last_fetch_at DESC LIMIT 1 OFFSET ?", (max(0, (n + 1) // 2 - 1),)).fetchone() if n else None
    by_feeds = parse_iso(f[0]) if f else None
    return max((t for t in (by_run, by_feeds) if t), default=None)


def last_run_started(c: sqlite3.Connection) -> datetime | None:
    """When the latest completed extraction run began. Older rows have only the trigger to go by."""
    r = c.execute(
        "SELECT started_at FROM runs WHERE status IN ('ok','warn') "
        "AND COALESCE(json_extract(stats, '$._extract'), trigger != 'fetch') ORDER BY id DESC LIMIT 1"
    ).fetchone()
    return parse_iso(r["started_at"]) if r else None


def rank_run_times(c: sqlite3.Connection) -> list[str]:
    """When the last two runs that fetched feeds finished, newest first. Overview ranks as of the first and shows
    each story's movement since the second. An interrupted run ends for ranking at its last durable checkpoint."""
    return [r["at"] for r in c.execute(
        "SELECT CASE WHEN json_extract(stats, '$._interrupted') "
        "THEN COALESCE(json_extract(stats, '$._checkpoint_at'), finished_at) ELSE finished_at END AS at "
        "FROM runs WHERE finished_at IS NOT NULL AND json_extract(stats, '$.fetched') > 0 "
        "ORDER BY id DESC LIMIT 2")]


def run_log(c: sqlite3.Connection, run_id: int, stage: str, html: str, level: str = "info") -> dict:
    ts = to_iso(utc_now())
    c.execute("INSERT INTO run_log(run_id,ts,level,stage,html_safe_text) VALUES(?,?,?,?,?)",
              (run_id, ts, level, stage, html))
    return {"run_id": run_id, "ts": ts, "level": level, "stage": stage, "html": html}


def runs_list(c: sqlite3.Connection, limit: int = 20) -> list[dict]:
    return [_run(r) for r in c.execute("SELECT * FROM runs ORDER BY id DESC LIMIT ?", (limit,))]


def _run(r: sqlite3.Row) -> dict:
    return {"id": r["id"], "started_at": r["started_at"], "finished_at": r["finished_at"], "status": r["status"],
            "trigger": r["trigger"], "model": r["model"], "prompt_version": r["prompt_version"],
            "stats": public_run_stats(_j(r["stats"], {}))}


def run_get(c: sqlite3.Connection, run_id: int) -> dict | None:
    r = c.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
    if not r:
        return None
    out = _run(r)
    out["log"] = [{"ts": x["ts"], "level": x["level"], "stage": x["stage"], "html": x["html_safe_text"]}
                  for x in c.execute("SELECT * FROM run_log WHERE run_id=? ORDER BY id", (run_id,))]
    out["warnings"] = run_warnings(x["html"] for x in out["log"] if x["level"] == "warn")
    return out


def run_warnings(lines, limit: int = 20) -> list[str]:
    """What a run warned about, as plain text: the log lines' markup removed, repeats dropped."""
    seen: dict[str, None] = {}
    for html in lines:
        html = html.replace('<span class="e">error</span> ', "", 1)   # the label before a feed's name
        text = " ".join(unescape(re.sub(r"<[^>]+>", " ", html)).split())
        if text:
            seen.setdefault(text)
    return list(seen)[:limit]


# What stays however old it is: the app shows the last 10 runs and each source's last 8 fetches, and estimates
# extraction time from the last 200 calls.
KEEP_RUNS, KEEP_FETCHES, KEEP_TIMINGS = 50, 8, 200


def trim_history(c: sqlite3.Connection, cutoff: datetime) -> dict[str, int]:
    """Remove run and fetch history from before `cutoff`, apart from the above. A run's log lines go with it; facts
    stay and only forget which run made them. Grouping records (story_events) are not touched. Returns rows removed."""
    at = to_iso(cutoff)
    sql = {
        # the newest KEEP_TIMINGS good calls of each model file stay, however old: they are what Settings → Model measures
        "llm_calls": ("DELETE FROM llm_calls WHERE at < ? AND id NOT IN (SELECT id FROM (SELECT id, ROW_NUMBER() OVER "
                      "(PARTITION BY kind, COALESCE(file, model, '') ORDER BY id DESC) AS n FROM llm_calls WHERE ok=1 AND "
                      "(kind='extract' OR (kind='embed' AND file IS NOT NULL))) WHERE n <= ?)", (at, KEEP_TIMINGS)),
        # old, and its source has at least KEEP_FETCHES newer records (counted through the index, no further)
        "feed_fetch_log": ("DELETE FROM feed_fetch_log AS o WHERE o.at < ? AND (SELECT COUNT(*) FROM (SELECT 1 FROM "
                           "feed_fetch_log n WHERE n.feed_id=o.feed_id AND n.id > o.id LIMIT ?)) = ?",
                           (at, KEEP_FETCHES, KEEP_FETCHES)),
        "runs": ("DELETE FROM runs WHERE started_at < ? AND id NOT IN (SELECT id FROM runs ORDER BY id DESC LIMIT ?)",
                 (at, KEEP_RUNS)),
    }
    return {table: c.execute(q, args).rowcount for table, (q, args) in sql.items()}


def mark_stale_runs(c: sqlite3.Connection, run_id: int | None = None) -> None:
    """A run left 'running' by a crash is closed as an error on startup."""
    c.execute(
        "UPDATE runs SET status='err', finished_at=?, "
        "stats=json_set(stats, '$._interrupted', 1, '$.error', 'Run was interrupted') "
        "WHERE status='running' AND (? IS NULL OR id=?)",
        (to_iso(utc_now()), run_id, run_id),
    )


def run_to_resume(c: sqlite3.Connection) -> tuple[int, str, list[str]] | None:
    row = c.execute(
        "SELECT id, trigger, json_extract(stats, '$._pending') AS stages FROM runs "
        "WHERE status='err' AND trigger IN ('fetch','schedule','manual') AND json_extract(stats, '$._interrupted') "
        "AND json_array_length(stats, '$._pending') > 0 ORDER BY id DESC LIMIT 1"
    ).fetchone()
    return (row["id"], row["trigger"], _j(row["stages"])) if row else None


def record_verdicts(c: sqlite3.Connection, run_id: int | None, rows: list[dict]) -> None:
    """Add to each article's extract call how many facts the model gave and how many had their quote found."""
    per: dict[int, list[int]] = {}
    for r in rows:
        if r.get("article") is not None:
            n = per.setdefault(r["article"], [0, 0])
            n[0] += 1
            n[1] += r.get("status") == "verified"
    c.executemany("UPDATE llm_calls SET proposed=?, verified=? WHERE kind='extract' AND article_id=? AND run_id IS ?",
                  [(n[0], n[1], a, run_id) for a, n in per.items()])


def record_memory(c: sqlite3.Connection, run_id: int | None, kind: str, file: str | None, mem: dict | None) -> None:
    """Keep the higher chat peak across readings and the latest anonymous memory."""
    if run_id is not None and mem:
        c.execute("UPDATE llm_calls SET peak_mb=CASE WHEN kind='extract' AND peak_mb > :peak_mb THEN peak_mb "
                  "ELSE :peak_mb END, anon_mb=:anon_mb WHERE run_id=:run_id AND kind=:kind AND file IS :file",
                  {**mem, "run_id": run_id, "kind": kind, "file": file})


def llm_call(c: sqlite3.Connection, **cols: Any) -> None:
    cols.setdefault("at", to_iso(utc_now()))
    c.execute(f"INSERT INTO llm_calls({','.join(cols)}) VALUES({','.join('?' * len(cols))})", tuple(cols.values()))


# ── workers ──────────────────────────────────────────────────────────────────

def workers(c: sqlite3.Connection) -> list[dict]:
    return [{**dict(r), "info": _j(r["info"], {})} for r in c.execute("SELECT * FROM workers ORDER BY id")]


def upsert_worker(c: sqlite3.Connection, wid: str, name: str, url: str, kind: str, enabled: bool = True,
                  info: dict | None = None) -> None:
    c.execute("INSERT INTO workers(id,name,url,kind,enabled,info) VALUES(?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET "
              "name=excluded.name, url=excluded.url, kind=excluded.kind, info=excluded.info",
              (wid, name, url, kind, int(enabled), J(info or {})))


def worker_seen(c: sqlite3.Connection, wid: str, info: dict | None = None) -> None:
    c.execute("UPDATE workers SET last_seen_at=?, info=COALESCE(?, info) WHERE id=?",
              (to_iso(utc_now()), J(info) if info is not None else None, wid))
