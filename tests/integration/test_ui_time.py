"""Times on a story older than today: the "Reported over" span, day labels, the coverage timeline and the 12-hour setting.

One fixture story is moved two days back, which is how any live database looks after midnight."""
from __future__ import annotations

import re
from datetime import timedelta

import pytest

sync_api = pytest.importorskip("playwright.sync_api")
from shots import new_page  # noqa: E402
from ui_nav import open_view, settings_at  # noqa: E402

from gz import settings  # noqa: E402
from gz.api.state import snapshot  # noqa: E402
from gz.export import digest_html  # noqa: E402
from gz.time import fmt_clock, parse_iso, to_iso  # noqa: E402

TZ = "America/Chicago"
NEGATIVE = re.compile(r"-\d{1,2}:|:-\d")


def age_story(db, days=2):
    """Move the top multi-source story back; its last article also goes one more day back, so it spans over 24 h."""
    with db.tx() as c:
        top = snapshot(c).result.ranked()[0]
        arts = sorted(top.arts, key=lambda a: a.at)
        for i, a in enumerate(arts):
            at = a.at - timedelta(days=days) - timedelta(days=1 if i == 0 else 0)
            c.execute("UPDATE articles SET published_at=? WHERE id=?", (to_iso(at), a.id))
        stored = [parse_iso(r[0]) for r in c.execute(
            f"SELECT published_at FROM articles WHERE id IN ({','.join('?' * len(arts))})", [a.id for a in arts])]
    return top.id, min(stored), max(stored)


def pickup(first, last) -> str:
    m = round((last - first).total_seconds() / 60)
    return f"{m // 60}h {m % 60:02d}m"


def test_clock_format():
    at = parse_iso
    now = at("2026-11-23T23:15:00Z")  # Mon 17:15 in Chicago
    assert fmt_clock(now, now, TZ) == "17:15"
    assert fmt_clock(now, now, TZ, True) == "5:15 PM"
    assert fmt_clock(at("2026-11-23T06:00:00Z"), now, TZ, True) == "12:00 AM"
    assert fmt_clock(at("2026-11-23T18:05:00Z"), now, TZ, True) == "12:05 PM"
    assert fmt_clock(at("2026-11-23T05:19:00Z"), now, TZ) == "Sun 23:19"  # yesterday, 41 min before midnight
    assert fmt_clock(at("2026-11-12T20:00:00Z"), now, TZ, True) == "Nov 12 2:00 PM"


@pytest.mark.ui
def test_older_story_times(pipeline_server, pipeline_db, cfg):
    sid, first, last = age_story(pipeline_db)
    with pipeline_db.tx() as c:
        now = snapshot(c).now
    h24 = [fmt_clock(t, now, TZ) for t in (first, last)]
    h12 = [fmt_clock(t, now, TZ, True) for t in (first, last)]
    assert re.fullmatch(r"[A-Z][a-z]{2} \d\d:\d\d", h24[1]), h24  # the last article really is before today
    with sync_api.sync_playwright() as p:
        browser = p.chromium.launch()
        ctx, page = new_page(browser, (pipeline_server,))
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.add_init_script("try { localStorage.clear(); } catch {}")
        page.goto(pipeline_server)
        page.wait_for_selector(".ov-sec")

        def check(expected):
            open_view(page, "digest")
            page.click(f'.s-card[data-sid="{sid}"]')
            kpi = page.locator(".glance > *", has_text="Reported over")
            text = " ".join(kpi.inner_text().split())
            assert pickup(first, last) in text and f"{expected[0]} → {expected[1]}" in text, text
            assert f"First at {expected[0]} by" in " ".join(page.locator(".r-meta").inner_text().split())
            for view in ("overview", "digest", "blind", "coverage", "headlines", "sources", "pipeline"):
                open_view(page, view)
                body = page.locator("body").inner_text()
                assert not NEGATIVE.search(body), (view, NEGATIVE.search(body))
            open_view(page, "digest")
            page.click(f'.s-card[data-sid="{sid}"]')
            page.click('[data-act="covtab"][data-val="timeline"]')
            boxes = sorted((b["x"], b["x"] + b["width"], t) for t, b in
                           ((e.text_content(), e.bounding_box()) for e in page.locator("svg.tl text.xl").all()))
            assert 2 <= len(boxes) <= 12, boxes
            assert all(a[1] <= b[0] for a, b in zip(boxes, boxes[1:], strict=False)), f"axis labels overlap: {boxes}"
            assert {t for *_, t in boxes} & {"Mon", "Sun", "Sat", "Fri"}, boxes  # days are marked
            return [t for *_, t in boxes]

        check(h24)
        open_view(page, "settings")
        settings_at(page, "appearance")
        page.click('[data-act="set"][data-k="clock"][data-val="12h"]')
        ticks = check(h12)
        assert not any(re.fullmatch(r"\d\d:\d\d", t) for t in ticks), ticks
        clock = page.locator("#status .st-row", has_text="Clock").locator("dd").text_content()  # in the status details
        assert clock.startswith(fmt_clock(now, now, TZ, True) + " "), clock
        page.wait_for_timeout(100)
        page.clock.run_for(1000)  # let the delayed settings save fire
        page.wait_for_timeout(300)
        with pipeline_db.tx() as c:
            assert settings.load(c)["clock"] == "12h"
            html = digest_html(c, cfg)
        assert f"as of {fmt_clock(now, now, TZ, True)}." in html and f"first {h12[0]} by" in html
        browser.close()
    assert not errors, errors
