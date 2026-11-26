"""OPML import and export, server-side. Folders come from outline nesting; feeds dedupe by URL (and by domain+name,
as the demo did). Python's expat refuses external entities and caps entity expansion."""
from __future__ import annotations

import hashlib
import re
import sqlite3
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from .. import repo
from ..models import Feed, FeedCfg, Folder
from . import clean

TONES = ["sky", "pink", "green", "amber", "violet", "teal", "indigo", "orange", "rose", "slate"]


class OPMLError(ValueError):
    pass


@dataclass
class Outline:
    folder: str
    title: str
    xml_url: str
    html_url: str


def parse(text: str | bytes) -> list[Outline]:
    if isinstance(text, bytes) and len(text) > 5_000_000 or isinstance(text, str) and len(text) > 5_000_000:
        raise OPMLError("OPML file too large")
    try:
        root = ET.fromstring(text)
    except ET.ParseError as e:
        raise OPMLError(f"not valid OPML: {e}") from e
    body = root.find("body")
    if root.tag != "opml" or body is None:
        raise OPMLError("not an OPML document")
    out: list[Outline] = []

    def walk(node: ET.Element, folder: str):
        for o in node.findall("outline"):
            url = o.get("xmlUrl")
            name = (o.get("title") or o.get("text") or "").strip()
            if url:
                out.append(Outline(folder=folder, title=name or url, xml_url=url.strip(),
                                   html_url=(o.get("htmlUrl") or "").strip()))
            else:
                walk(o, name or folder)

    walk(body, "Imported")
    return out


def export(folders: list[Folder], feeds: list[Feed]) -> str:
    """The sources as OPML 2.0, one outline per folder, for another reader (or this one) to import."""
    root = ET.Element("opml", version="2.0")
    ET.SubElement(ET.SubElement(root, "head"), "title").text = "Groundzero sources"
    body = ET.SubElement(root, "body")
    for fo in folders:
        group = ET.SubElement(body, "outline", text=fo.name, title=fo.name)
        for f in feeds:
            if f.folder == fo.id and f.url:
                o = ET.SubElement(group, "outline", type="rss", text=f.name, title=f.name, xmlUrl=f.url)
                if f.domain:
                    o.set("htmlUrl", f"https://{f.domain}")  # how an import learns the source's site
    ET.indent(root)
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n"


def slug(prefix: str, s: str, n: int = 6) -> str:
    return prefix + hashlib.sha1(s.encode()).hexdigest()[:n]


def new_feed_id(c: sqlite3.Connection, url: str) -> str:
    """The id for a source added at this address. A source keeps its id when its address is edited, so the one
    the address gives may be taken, and saving over it would replace that source."""
    have = {f.id for f in repo.list_feeds(c)}
    base = fid = slug("u", url)
    n = 1
    while fid in have:
        n += 1
        fid = f"{base}-{n}"
    return fid


def domain_of(url: str) -> str:
    return re.sub(r"^www\.", "", urlsplit(url).hostname or "")


@dataclass
class ImportStats:
    added: list[str] = field(default_factory=list)
    skipped: int = 0
    invalid: int = 0
    new_folders: list[str] = field(default_factory=list)


def new_folder(c: sqlite3.Connection, name: str) -> Folder:
    """Make a folder by name, in a colour no other folder was made with."""
    have = repo.list_folders(c)
    ids, tones = {f.id for f in have}, {f.tone for f in have}
    key, n = name.lower(), 1
    # the id comes from the first name and stays: a renamed folder still holds it, and saving over it would lose it
    while (fid := slug("f", key, 5)) in ids:
        n += 1
        key = f"{name.lower()}\n{n}"
    fo = Folder(id=fid, name=clean.one_line(name, 80) or "Imported",
                tone=next((t for t in TONES if t not in tones), TONES[len(have) % len(TONES)]),
                sort=repo.next_folder_sort(c))
    repo.upsert_folder(c, fo)
    return fo


def import_outlines(c: sqlite3.Connection, outlines: list[Outline]) -> ImportStats:
    st = ImportStats()
    folders = {f.name.lower(): f for f in repo.list_folders(c)}
    feeds = repo.list_feeds(c)
    urls = {f.url for f in feeds}
    names = {(f.domain, f.name.lower()) for f in feeds}
    for o in outlines:
        url = clean.safe_url(o.xml_url)
        if not url:
            st.invalid += 1
            continue
        name = clean.one_line(o.title, 200) or url
        domain = domain_of(o.html_url or url)
        if url in urls or (domain, name.lower()) in names:
            st.skipped += 1
            continue
        fo = folders.get(o.folder.lower())
        if fo is None:
            fo = new_folder(c, o.folder)
            folders[fo.name.lower()] = fo
            st.new_folders.append(fo.name)
        fid = new_feed_id(c, url)
        repo.upsert_feed(c, Feed(id=fid, folder=fo.id, name=name, domain=domain, url=url, cfg=FeedCfg(),
                                 sort=repo.next_feed_sort(c)))
        urls.add(url)
        names.add((domain, name.lower()))
        st.added.append(fid)
    return st
