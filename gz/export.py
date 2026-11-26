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
.match{list-style:none;padding:6px 10px;border:1px solid #ccc;border-radius:8px}.own{list-style:none;padding:0}
.match .q,.own .q{display:block;border-left:2px solid #bbb;padding-left:10px}"""

MATCH_NOTE = "Judged to be about the same fact. The accounts can differ."
VOICE_NOTE = "Each line is from one outlet. Others may report the same thing."
SHOWN_IN = {"matched": "same sentence as in Matched, above", "voices": "same sentence as in Individual voices"}


def _mark(text: str, value: str | None) -> str:
    """Escaped source text with a figure's value in bold, only where the text has exactly that value."""
    m = value and re.search(rf"(?<![^\W_])(?<!\d[.,]){re.escape(value)}(?![^\W_])(?![.,]\d)", text)
    return f"{esc(text[:m.start()])}<b>{esc(m[0])}</b>{esc(text[m.end():])}" if m else esc(text)


def _source_line(x: dict, name, values: bool = False, head: str = "", where: str = "same sentence as above") -> str:
    """One outlet's own words. A sentence already shown above is folded away, as on the screen."""
    text = f"<span class='q'>{_mark(x['t'], x.get('v') if values else None)}</span>"
    if x.get("again"):
        text = f"<details><summary class='m'>{where}</summary>{text}</details>"
    return f"<li><span class='m'>{head}{name(x['o'])}{' · headline' if x['f'] == 'title' else ''}</span>{text}</li>"


def _source_lines(lines: list[dict], name, values: bool = False) -> str:
    """The lines of one comparison, boxed together."""
    return "<ul class='match'>" + "".join(_source_line(x, name, values) for x in lines) + "</ul>"


def _claim_head(r: dict) -> str:
    """A speaker is named only when the support check confirmed one."""
    kind = "direct quote" if r.get("kind") == "direct" else "attributed"
    return f"<strong>{esc(r['who'])}</strong> ({kind}) · " if r.get("who") else "<strong>Attributed</strong> · "


def _own_lines(rows: list[dict], name, head=lambda r: "") -> str:
    """One-outlet rows, each in its source's words."""
    return "<ul class='own'>" + "".join(
        _source_line(r["lines"][0], name, head=head(r), where=SHOWN_IN.get(r["lines"][0].get("again"), ""))
        for r in rows) + "</ul>"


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
            tag = "" if sourced else " · demo data"
            for key, title, note in (("shared", "Matched across outlets", MATCH_NOTE),
                                     ("unique", "Individual voices", VOICE_NOTE), ("claims", "Attributed claims", "")):
                rows = [r for r in f.get(key, []) if sourced or r.get("ok", True)]
                if not rows:
                    continue
                parts.append(f"<div class='k'>{title}{tag}</div>" + (f"<p class='m'>{note}</p>" if note else ""))
                if sourced:  # source words only, never a model sentence
                    if key == "shared":
                        parts.extend(_source_lines(r["lines"], name) for r in rows)
                    else:
                        parts.append(_own_lines(rows, name, *([_claim_head] if key == "claims" else [])))
                    continue
                parts.append("<ul>")
                for r in rows:
                    who = f"{esc(r['who'])}: " if r.get("who") else ""
                    parts.append(f"<li>{who}{esc(r['t'])} <span class='m'>({', '.join(name(o) for o in r['o'])})</span>"
                                 f"<br><span class='q'>“{esc(r['q']['t'])}”</span></li>")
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
