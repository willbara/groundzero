"""Look for words the full-text reader loses or changes inside a paragraph, outlet by outlet.

    uv run python scripts/text_audit.py --db COPY.db --per-feed 3 --pages DIR [--out report.json]

For a few recent articles of each feed whose text comes from the article page, the page is fetched again (the app's
user agent, one request per host at a time) and read with the app's own code. Every paragraph of the page (`<p>`,
15+ words) is then compared with the extracted text. A paragraph counts as **altered** when the text holds a close
but not equal version of it (some words missing or changed: what CBS's in-text links did), and **missing** when
nothing close is there (often page furniture, so it is only reported). Opens the database read-only; never writes
it. Pages are saved in DIR, which should be a new, empty folder: they are untrusted.
"""
from __future__ import annotations

import argparse
import asyncio
import difflib
import json
import re
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path

import httpx
import lxml.html as lhtml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from gz.ingest import fulltext  # noqa: E402

CUTOFF = "2026-12-02T06:00:00Z"  # 
UA = "Groundzero/0.1 (+personal news digest)"
_WS = re.compile(r"\s+")


# invisible marks some wire copy carries inside words; the reader drops them, which loses no word
_INVISIBLE = dict.fromkeys(map(ord, "​‌‍⁠﻿"))


def norm(s: str) -> str:
    return _WS.sub(" ", s.replace(" ", " ").translate(_INVISIBLE)).strip()


def paragraphs(page: str) -> list[str]:
    doc = lhtml.fromstring(page)
    for bad in doc.xpath("//script|//style|//noscript"):
        bad.drop_tree()
    out = []
    for p in doc.xpath("//p"):
        t = norm(p.text_content())
        if len(t.split()) >= 15:
            out.append(t)
    return list(dict.fromkeys(out))


def compare(paras: list[str], text: str) -> list[dict]:
    lines = [norm(x) for x in text.splitlines() if x.strip()]
    flat = norm(text)
    found = []
    for p in paras:
        if p in flat:
            continue
        best, ratio = "", 0.0
        for ln in lines:
            sm = difflib.SequenceMatcher(None, p, ln, autojunk=False)
            if sm.real_quick_ratio() < ratio or sm.quick_ratio() < ratio:
                continue
            r = sm.ratio()
            if r > ratio:
                best, ratio = ln, r
        if ratio >= 0.85:
            pw, lw = p.split(), best.split()
            gone = [w for op, a1, a2, _, _ in difflib.SequenceMatcher(None, pw, lw, autojunk=False).get_opcodes()
                    if op in ("delete", "replace") for w in pw[a1:a2]]
            found.append({"kind": "altered", "ratio": round(ratio, 3), "page": p, "text": best, "lost": " ".join(gone)})
        else:
            found.append({"kind": "missing", "ratio": round(ratio, 3), "page": p})
    return found


async def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", required=True)
    ap.add_argument("--per-feed", type=int, default=3)
    ap.add_argument("--pages", required=True)
    ap.add_argument("--out")
    ap.add_argument("--offline", action="store_true", help="read the pages already saved in --pages; fetch nothing")
    a = ap.parse_args()
    pages = Path(a.pages)
    pages.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(f"file:{a.db}?mode=ro", uri=True)
    c.row_factory = sqlite3.Row
    feeds = {r["id"]: r for r in c.execute("SELECT id, name, cfg FROM feeds")}
    todo = []
    for fid, f in feeds.items():
        cfg = json.loads(f["cfg"] or "{}")
        if cfg.get("ft") == "feed":
            continue
        rows = c.execute("SELECT id, url, text FROM articles WHERE feed_id=? AND text_quality='F' AND first_seen_at < ? "
                         "ORDER BY first_seen_at DESC LIMIT ?", (fid, CUTOFF, a.per_feed)).fetchall()
        method = "selector" if cfg.get("ft") == "selector" else "reader"
        todo += [(fid, method, cfg.get("sel", ""), r) for r in rows]
    by_host: dict[str, list] = defaultdict(list)
    for t in todo:
        by_host[httpx.URL(t[3]["url"]).host].append(t)
    report: dict[str, list] = defaultdict(list)

    async def host(items: list, client: httpx.AsyncClient) -> None:
        for fid, method, sel, r in items:
            saved = pages / f"{r['id']}.html"
            if a.offline:
                if saved.exists():
                    check(fid, method, sel, r, saved.read_text(encoding="utf-8"), r["url"])
                continue
            try:
                resp = await client.get(r["url"], headers={"User-Agent": UA}, timeout=20, follow_redirects=True)
            except httpx.HTTPError as e:
                report[fid].append({"article": r["id"], "error": type(e).__name__})
                continue
            if resp.status_code >= 400:
                report[fid].append({"article": r["id"], "error": f"HTTP {resp.status_code}"})
                continue
            page = resp.text[:fulltext.MAX_PAGE]
            saved.write_text(page, encoding="utf-8")
            check(fid, method, sel, r, page, str(resp.url))
            await asyncio.sleep(1.0)

    def check(fid: str, method: str, sel: str, r: sqlite3.Row, page: str, url: str) -> None:
        try:
            text = fulltext.extract_text(page, url, method, sel)
            paras = paragraphs(page)
        except (ValueError, lhtml.etree.ParserError) as e:
            report[fid].append({"article": r["id"], "error": str(e)[:80]})
            return
        report[fid].append({"article": r["id"], "paras": len(paras),
                            "stored_equal": norm(text) == norm(r["text"] or ""), "found": compare(paras, text)})

    async with httpx.AsyncClient() as client:
        await asyncio.gather(*(host(v, client) for v in by_host.values()))
    rows = []
    for fid, items in report.items():
        ok = [i for i in items if "found" in i]
        alt = sum(sum(x["kind"] == "altered" for x in i["found"]) for i in ok)
        paras = sum(i["paras"] for i in ok)
        rows.append((alt, feeds[fid]["name"], len(ok), paras, sum("error" in i for i in items)))
    print("altered paragraphs · outlet · pages read · page paragraphs · fetch errors")
    for alt, name, n, paras, err in sorted(rows, reverse=True):
        print(f"{alt:4d}  {name[:40]:40s} {n:2d} {paras:4d} {err:2d}")
    if a.out:
        Path(a.out).write_text(json.dumps({feeds[k]["name"]: v for k, v in report.items()}, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
