"""Dump the demo's own logic output and screenshots as parity targets.

    uv run python scripts/golden_dump.py            # data + screenshots
    uv run python scripts/golden_dump.py --no-shots

Writes tests/golden/:
  demo_1715.json   state as the demo boots (clock 17:15 CST, later items held back)
  demo_all.json    same logic with every article placed (data.js "now" patched to 23:59)
  screens/*.png    every view at 1440x900, dark theme, clock frozen at 17:15 CST

demo/ is never modified: app.js and data.js are patched in flight by a Playwright route so that
`window.__GZ` also exposes `totals` and `articles`.
"""
from __future__ import annotations

import argparse
import functools
import http.server
import json
import sys
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from shots import new_page, shoot_views  # noqa: E402

GOLDEN = ROOT / "tests" / "golden"

PROBE_OLD = "window.__GZ = { stories, SM, sourcesOf, indep };"
PROBE_NEW = "window.__GZ = { stories, SM, sourcesOf, indep, totals, articles };"

DUMP_JS = """() => {
  const G = window.__GZ;
  const stories = G.stories.map(s => ({
    id: s.id, folder: s.folder, topic: s.topic, tier: s.tier,
    arts: s.arts.map(a => a.id).sort((x, y) => x - y),
    title: s.title ?? null, lead: s.lead ? s.lead.id : null,
    indep: s.arts.length ? G.sourcesOf(s).indep : 0,
    copyOf: s.arts.length ? G.sourcesOf(s).copyOf : {},
    facts: s.facts ? JSON.parse(JSON.stringify(s.facts)) : null,
  }));
  return { totals: G.totals(), placed: G.articles.map(a => a.id).sort((x, y) => x - y), stories };
}"""


def serve(directory: Path) -> tuple[http.server.ThreadingHTTPServer, str]:
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass

    handler = functools.partial(Quiet, directory=str(directory))
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}/"


def patch_routes(page, base: str, now: str | None):
    app_js = (ROOT / "demo" / "app.js").read_text()
    assert PROBE_OLD in app_js, "demo probe hook changed; update golden_dump.py"
    page.route(base + "app.js", lambda r: r.fulfill(body=app_js.replace(PROBE_OLD, PROBE_NEW),
                                                       content_type="application/javascript"))
    if now:
        data_js = (ROOT / "demo" / "data.js").read_text().replace('"now": "17:15"', f'"now": "{now}"', 1)
        page.route(base + "data.js", lambda r: r.fulfill(body=data_js, content_type="application/javascript"))


def dump(browser, base: str, now: str | None, shots_dir: Path | None) -> dict:
    ctx, page = new_page(browser, (base,))
    patch_routes(page, base, now)
    page.add_init_script("window.__probe = true; try { localStorage.clear(); } catch {}")
    page.goto(base + "index.html")
    page.wait_for_function("!!window.__GZ")
    data = page.evaluate(DUMP_JS)
    if shots_dir:
        shoot_views(page, shots_dir)
    ctx.close()
    return data


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-shots", action="store_true")
    args = ap.parse_args()
    GOLDEN.mkdir(parents=True, exist_ok=True)
    srv, base = serve(ROOT / "demo")
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            d1 = dump(browser, base, None, None if args.no_shots else GOLDEN / "screens")
            d2 = dump(browser, base, "23:59", None)
            browser.close()
    finally:
        srv.shutdown()
    for name, d in (("demo_1715.json", d1), ("demo_all.json", d2)):
        (GOLDEN / name).write_text(json.dumps(d, indent=1, ensure_ascii=False, sort_keys=True) + "\n")
        print(f"{name}: {len(d['stories'])} stories, {len(d['placed'])} articles placed, totals={d['totals']}")


if __name__ == "__main__":
    main()
