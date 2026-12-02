"""Profile the page in headless Chromium: first paint, /api/state timing and size, long tasks, and the
JavaScript functions with the most self time at boot and over a round of view switches.

    uv run python scripts/page_profile.py [--url http://127.0.0.1:8000/] [--loads 5]

Read-only: it only loads the page and changes the view. Run it against the live inbox or a test server.
"""
import argparse
import collections
import statistics

from playwright.sync_api import sync_playwright

VIEWS = ("overview", "digest", "blindspots", "coverage", "all")
LONGTASKS = ("window.__lt=[];new PerformanceObserver(l=>{for(const e of l.getEntries())window.__lt.push(Math.round(e.duration))})"
             ".observe({type:'longtask',buffered:true});")
TIMINGS = """() => { const n = performance.getEntriesByType('navigation')[0];
  const fcp = performance.getEntriesByName('first-contentful-paint')[0];
  const st = performance.getEntriesByType('resource').filter(r => r.name.includes('/api/state'));
  return {dcl: Math.round(n.domContentLoadedEventEnd), fcp: fcp ? Math.round(fcp.startTime) : null,
          state: st.map(r => [Math.round(r.startTime), Math.round(r.responseEnd), r.transferSize]), lt: window.__lt}; }"""


def top_self(profile: dict, n: int) -> list[tuple[tuple, float]]:
    nodes = {x["id"]: x for x in profile["nodes"]}
    ms: collections.Counter = collections.Counter()
    for sid, d in zip(profile.get("samples", []), profile.get("timeDeltas", []), strict=False):
        cf = nodes[sid]["callFrame"]
        if cf["functionName"] not in ("(idle)", "(program)"):
            ms[(cf["functionName"] or "(anonymous)", cf["url"].rsplit("/", 1)[-1], cf["lineNumber"] + 1)] += d / 1000
    return ms.most_common(n)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--url", default="http://127.0.0.1:8000/")
    ap.add_argument("--loads", type=int, default=5)
    a = ap.parse_args()
    loads = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for i in range(a.loads):
            ctx = browser.new_context(viewport={"width": 1400, "height": 900})
            page = ctx.new_page()
            page.add_init_script(LONGTASKS)
            cdp = ctx.new_cdp_session(page)
            if i == 0:
                cdp.send("Profiler.enable")
                cdp.send("Profiler.setSamplingInterval", {"interval": 200})
                cdp.send("Profiler.start")
            page.goto(a.url)
            page.wait_for_load_state("networkidle")
            page.wait_for_timeout(500)
            loads.append(page.evaluate(TIMINGS))
            if i == 0:
                print("boot, most self time (ms):")
                for k, v in top_self(cdp.send("Profiler.stop")["profile"], 12):
                    print(f"  {v:7.1f}  {k}")
                cdp.send("Profiler.start")
                for v in VIEWS:
                    page.evaluate(f"location.hash = '#{v}'")
                    page.wait_for_timeout(400)
                print("view switches, most self time (ms):")
                for k, v in top_self(cdp.send("Profiler.stop")["profile"], 8):
                    print(f"  {v:7.1f}  {k}")
            ctx.close()
        browser.close()
    for m in loads:
        print(f"first paint {m['fcp']} ms · /api/state {m['state']} · long tasks {m['lt']}")
    print(f"median first paint {statistics.median(m['fcp'] for m in loads)} ms; the first load is cold")


if __name__ == "__main__":
    main()
