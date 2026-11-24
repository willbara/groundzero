"""Static HTML digest: the ranked multi-source stories with their checked facts, no JavaScript.
Every feed-derived string is escaped; only http(s) links become anchors."""
from __future__ import annotations

import sqlite3

from . import repo
from .config import Config
from .ingest.clean import safe_url
from .pipeline.text import esc
from .time import fmt_hhmm, long_date

CSS = """body{font:16px/1.5 Georgia,serif;max-width:760px;margin:2em auto;padding:0 16px;color:#222;background:#fbfaf7}
h1{font:600 26px system-ui}h2{font-size:20px;margin:1.6em 0 .2em}.m{font:13px system-ui;color:#666}
ul{padding-left:1.2em}li{margin:.25em 0}.q{color:#555;font-style:italic}.k{font:600 12px system-ui;text-transform:uppercase;
letter-spacing:.06em;color:#888;margin-top:.8em}a{color:#14569b}"""


def _a(url: str | None, label: str) -> str:
    u = safe_url(url)
    return f'<a href="{esc(u)}">{label}</a>' if u else label


def digest_html(c: sqlite3.Connection, cfg: Config, limit: int = 30) -> str:
    from .api.state import snapshot  # local import: api depends on this module's siblings
    snap = snapshot(c)
    tz = cfg.time.display_tz
    feeds = {f.id: f for f in repo.list_feeds(c)}
    folders = {f.id: f.name for f in repo.list_folders(c)}
    name = lambda fid: esc(feeds[fid].name if fid in feeds else fid)  # noqa: E731
    parts = [f"<!doctype html><meta charset='utf-8'><meta name='viewport' content='width=device-width'>"
             f"<title>Groundzero digest · {esc(long_date(snap.now, tz))}</title><style>{CSS}</style>"
             f"<h1>Groundzero · {esc(long_date(snap.now, tz))}</h1>"
             f"<p class='m'>Stories reported by two or more independent outlets, as of {esc(fmt_hhmm(snap.now, tz))}. "
             f"Facts passed a rule-based check: the quote is in the article, numbers match, attribution is kept.</p>"]
    for d in snap.result.ranked()[:limit]:
        f = d.facts if d.show_facts else None
        parts.append(f"<h2>{_a(d.lead.url, esc(d.title))}</h2><p class='m'>{esc(folders.get(d.folder, d.folder))} · "
                     f"{d.indep} independent of {len(d.feeds)} sources · first {esc(fmt_hhmm(d.first, tz))} by {name(d.arts[0].feed)}</p>")
        if f:
            for key, title in (("shared", "Reported by several outlets"), ("unique", "Only in one outlet"),
                               ("claims", "Attributed claims")):
                rows = [r for r in f.get(key, []) if r.get("ok", True)]
                if rows:
                    parts.append(f"<div class='k'>{title}</div><ul>")
                    for r in rows:
                        who = f"{esc(r['who'])}: " if r.get("who") else ""
                        parts.append(f"<li>{who}{esc(r['t'])} <span class='m'>({', '.join(name(o) for o in r['o'])})</span>"
                                     f"<br><span class='q'>“{esc(r['q']['t'])}”</span></li>")
                    parts.append("</ul>")
            for g in f.get("numbers", []):
                vals = "; ".join(f"{esc(v['v'])} ({', '.join(name(o) for o in v['o'])})" for v in g["vals"])
                parts.append(f"<div class='k'>Figures differ: {esc(g['label'])}</div><p>{vals}</p>")
        parts.append("<ul>" + "".join(f"<li>{_a(a.url, esc(a.title))} <span class='m'>{name(a.feed)}</span></li>"
                                      for a in d.arts[:8]) + "</ul>")
    return "".join(parts)
