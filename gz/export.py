"""Static HTML digest: the ranked multi-source stories with their checked facts, no JavaScript.
Every feed-derived string is escaped; only http(s) links become anchors."""
from __future__ import annotations

import re
import sqlite3

from . import repo
from .config import Config
from .ingest.clean import safe_url
from .pipeline.text import esc
from .time import fmt_clock, long_date

CSS = """body{font:16px/1.5 Georgia,serif;max-width:760px;margin:2em auto;padding:0 16px;color:#222;background:#fbfaf7}
h1{font:600 26px system-ui}h2{font-size:20px;margin:1.6em 0 .2em}.m{font:13px system-ui;color:#666}
ul{padding-left:1.2em}li{margin:.25em 0}.q{color:#555;font-style:italic}.k{font:600 12px system-ui;text-transform:uppercase;
letter-spacing:.06em;color:#888;margin-top:.8em}a{color:#14569b}
.match{list-style:none;padding:6px 10px;border:1px solid #ccc;border-radius:8px}.match .q{display:block;border-left:2px solid #bbb;padding-left:10px}"""

MATCH_NOTE = "Judged to be about the same fact. The accounts can differ."
VOICE_NOTE = "Each line is from one outlet. Others may report the same thing."


def _mark(text: str, value: str | None) -> str:
    """Escaped source text with a figure's value in bold, only where the text has exactly that value."""
    m = value and re.search(rf"(?<![^\W_])(?<!\d[.,]){re.escape(value)}(?![^\W_])(?![.,]\d)", text)
    return f"{esc(text[:m.start()])}<b>{esc(m[0])}</b>{esc(text[m.end():])}" if m else esc(text)


def _source_lines(lines: list[dict], name, values: bool = False) -> str:
    """One item per outlet, holding only that outlet's own words."""
    return "<ul class='match'>" + "".join(
        f"<li><span class='m'>{name(x['o'])}{' · headline' if x['f'] == 'title' else ''}</span>"
        f"<span class='q'>{_mark(x['t'], x.get('v') if values else None)}</span></li>" for x in lines) + "</ul>"


def _a(url: str | None, label: str) -> str:
    u = safe_url(url)
    return f'<a href="{esc(u)}">{label}</a>' if u else label


def digest_html(c: sqlite3.Connection, cfg: Config, limit: int = 30) -> str:
    from .api.state import snapshot  # local import: api depends on this module's siblings
    snap = snapshot(c)
    tz = cfg.time.display_tz
    clock = lambda t: esc(fmt_clock(t, snap.now, tz, snap.settings.get("clock") == "12h"))  # noqa: E731
    feeds = {f.id: f for f in repo.list_feeds(c)}
    folders = {f.id: f.name for f in repo.list_folders(c)}
    name = lambda fid: esc(feeds[fid].name if fid in feeds else fid)  # noqa: E731
    parts = [f"<!doctype html><meta charset='utf-8'><meta name='viewport' content='width=device-width'>"
             f"<title>Groundzero digest · {esc(long_date(snap.now, tz))}</title><style>{CSS}</style>"
             f"<h1>Groundzero · {esc(long_date(snap.now, tz))}</h1>"
             f"<p class='m'>Stories reported by {snap.result.min_sources} or more independent outlets, as of {clock(snap.now)}. "
             f"Facts passed a rule-based check: the quote is in the article, numbers match, attribution is kept.</p>"]
    for d in snap.result.ranked()[:limit]:
        f = d.facts if d.show_facts else None
        parts.append(f"<h2>{_a(d.lead.url, esc(d.title))}</h2><p class='m'>{esc(folders.get(d.folder, d.folder))} · "
                     f"{d.indep} independent of {len(d.feeds)} sources · first {clock(d.first)} by {name(d.arts[0].feed)}</p>")
        if f:
            sourced = bool(f.get("sourced"))  # a pipeline result; the demo fixture has no per-outlet quotes
            wording = "model's wording" if sourced else "demo data"
            for key, title, tag, note in (("shared", "Matched across outlets", "" if sourced else "demo data", MATCH_NOTE),
                                          ("unique", "Individual voices", wording, VOICE_NOTE),
                                          ("claims", "Attributed claims", wording, "")):
                compared = sourced and key == "shared"  # source words only, never a model sentence
                rows = [r for r in f.get(key, []) if compared or r.get("ok", True)]
                if not rows:
                    continue
                parts.append(f"<div class='k'>{title}{f' · {tag}' if tag else ''}</div>"
                             + (f"<p class='m'>{note}</p>" if note else ""))
                if compared:
                    parts.extend(_source_lines(r["lines"], name) for r in rows)
                    continue
                parts.append("<ul>")
                for r in rows:
                    who = f"{esc(r['who'])}: " if r.get("who") else ""
                    line = r.get("lines") or []
                    source = esc(line[0]["t"]) if line else f"“{esc(r['q']['t'])}”"
                    parts.append(f"<li>{who}{esc(r['t'])} <span class='m'>({', '.join(name(o) for o in r['o'])})</span>"
                                 f"<br><span class='q'>{source}</span></li>")
                parts.append("</ul>")
            for g in f.get("numbers", []):
                if sourced:
                    parts.append("<div class='k'>Figures differ</div>"
                                 + _source_lines([x for v in g["vals"] for x in v["lines"]], name, values=True))
                    continue
                vals = "; ".join(f"{esc(v['v'])} ({', '.join(name(o) for o in v['o'])})" for v in g["vals"])
                parts.append(f"<div class='k'>Figures differ: {esc(g['label'])} · demo data</div><p>{vals}</p>")
        parts.append("<ul>" + "".join(f"<li>{_a(a.url, esc(a.title))} <span class='m'>{name(a.feed)}</span></li>"
                                      for a in d.arts[:8]) + "</ul>")
    return "".join(parts)
