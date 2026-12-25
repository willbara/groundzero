"""Shared Playwright helpers: deterministic screenshots of every view.

Determinism: external requests (thumbnails) and the app's web fonts are blocked (the golden screens
were made with system fonts), the film-grain canvas is hidden, animations are disabled and the page
clock is frozen at load. The same
settings are used for the golden set and for later comparisons, so diffs mean behaviour changed.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

from PIL import Image, ImageChops

VIEWS = ["overview", "digest", "blind", "coverage", "headlines", "saved", "sources", "pipeline", "settings"]
VIEWPORT = {"width": 1440, "height": 900}
FREEZE_CSS = """
.grain{display:none!important}
*,*::before,*::after{animation:none!important;transition:none!important;caret-color:transparent!important}
"""


def route_local_only(page, allowed_prefixes: tuple[str, ...]):
    def handler(route):
        url = route.request.url
        if url.startswith(allowed_prefixes) and "/fonts/" not in url:
            return route.continue_()
        return route.abort()

    page.route("**/*", handler)


def new_page(browser, allowed_prefixes: tuple[str, ...], clock_iso: str = "2026-11-23T23:15:00Z"):
    ctx = browser.new_context(viewport=VIEWPORT, device_scale_factor=1, color_scheme="dark",
                              timezone_id="America/Chicago")
    page = ctx.new_page()
    page.clock.install(time=datetime.fromisoformat(clock_iso) - timedelta(seconds=1))  # it runs until paused, so start earlier
    page.clock.pause_at(clock_iso)
    route_local_only(page, allowed_prefixes)
    return ctx, page


def shoot_views(page, out_dir: Path) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    page.add_style_tag(content=FREEZE_CSS)
    paths = []
    for v in VIEWS:
        if v == "settings":
            # Pin the first random story without freezing the RNG (film grain needs changing values).
            page.evaluate("""() => {
                const random = Math.random;
                Math.random = () => { Math.random = random; return 0.5; };
            }""")
        page.click(f'[data-act="view"][data-v="{v}"]')
        if v == "settings":
            page.locator('#ap-body [role="status"]').wait_for(state="hidden")  # article text is loaded on demand
        page.mouse.move(0, 0)
        page.evaluate("document.getElementById('tip').hidden = true; document.getElementById('toast').hidden = true")
        p = out_dir / f"{v}.png"
        page.screenshot(path=str(p))
        paths.append(p)
    return paths


def diff_ratio(a: Path, b: Path, tol: int = 24) -> float:
    """Fraction of pixels whose max channel difference exceeds `tol`."""
    ia, ib = Image.open(a).convert("RGB"), Image.open(b).convert("RGB")
    if ia.size != ib.size:
        return 1.0
    d = ImageChops.difference(ia, ib).convert("L").point(lambda x: 255 if x > tol else 0)
    hist = d.histogram()
    return hist[255] / (ia.size[0] * ia.size[1])
