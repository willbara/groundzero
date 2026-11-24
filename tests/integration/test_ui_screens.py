"""UI regression: the served app looks like the demo.

Screenshots of every view are compared with tests/golden/screens. Fonts and remote images are blocked
in both sets, so only real rendering changes show up. Failing shots are written to
tests/golden/screens_current/ for inspection.
"""
from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("playwright")
from playwright.sync_api import sync_playwright  # noqa: E402
from shots import VIEWS, diff_ratio, new_page, shoot_views  # noqa: E402

GOLDEN = Path(__file__).resolve().parents[1] / "golden" / "screens"
CURRENT = Path(__file__).resolve().parents[1] / "golden" / "screens_current"
MAX_DIFF = 0.002  # fraction of pixels allowed to differ


@pytest.mark.ui
def test_screens_match_golden(live_server):
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx, page = new_page(browser, (live_server,))
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.add_init_script("try { localStorage.clear(); } catch {}")
        page.goto(live_server)
        page.wait_for_selector(".s-card, .ov-sec", timeout=10000)
        shoot_views(page, CURRENT)
        ctx.close()
        browser.close()
    bad = {v: round(diff_ratio(GOLDEN / f"{v}.png", CURRENT / f"{v}.png"), 4) for v in VIEWS}
    bad = {v: r for v, r in bad.items() if r > MAX_DIFF}
    assert not errors, errors
    assert not bad, f"views differ from golden (pixel fraction): {bad}"
