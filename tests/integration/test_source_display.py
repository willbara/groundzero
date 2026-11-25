"""The screens and the export, on a pipeline result with real source lines: comparisons show no model text."""
from __future__ import annotations

import numpy as np
import pytest

from gz import repo
from gz.pipeline import diff

STORY = "n-libya"
NPR = ("The agency listed what happened:\n- The storm killed 12 people in the town.\n- Roads stayed shut.\n"
       "Damage at the port reached $3 million. Crews saw 29 boats and 290 cars.")
PBS = "The paper counted the dead. At least 12 people died in the town. Damage at the port reached $5 million."
BANNED = ("only in one outlet", "only one outlet", "exclusive", "only covered by", "reported by several",
          "reported by two or more outlets")
NOTE = "Each line is from one outlet. Others may report the same thing."


def vec(i):
    v = np.zeros(4, dtype=np.float32)
    v[i] = 1
    return v


@pytest.fixture
def sourced(seeded_db):
    """Two articles of a fixture story get known text, then go through the real check and diff."""
    with seeded_db.tx() as c:
        for article, text in ((28, NPR), (30, PBS)):
            c.execute("UPDATE articles SET text=? WHERE id=?", (text, article))
    arts = [repo.get_article(seeded_db.conn, i) for i in (28, 30)]

    def row(kind, said, art, quote, **kw):
        return {"kind": kind, "t": said, "o": [art.feed], "q": {"o": art.feed, "t": quote}, "article": art.id, **kw}

    npr, pbs = arts
    rows = [row("unique", "ZZMODEL alpha.", npr, "The storm killed 12 people in the town"),
            row("unique", "ZZMODEL beta.", pbs, "At least 12 people died in the town"),
            row("unique", "ZZVOICE roads.", npr, "Roads stayed shut"),
            row("figure", "$3 million", npr, "Damage at the port reached $3 million", label="ZZLABEL port damage"),
            row("figure", "$5 million", pbs, "Damage at the port reached $5 million", label="ZZLABEL port damage"),
            row("unique", "ZZDROP count.", npr, "Crews saw 29 boats"),
            row("unique", "ZZDROP joined.", npr, "The agency listed what happened: Damage at the port reached $3 million"),
            row("unique", "ZZDROP absent.", pbs, "The paper blamed the weather")]
    rows[-3]["t"] = "ZZDROP crews saw 31 boats."
    diff.verify_rows(rows, arts)
    assert [r["status"] for r in rows] == ["verified"] * 5 + ["dropped"] * 3, rows
    assert [(r["info"]["why"], bool(r["info"].get("joined"))) for r in rows[5:]] == \
        [("numbers", False), ("missing", True), ("missing", False)]
    shaped = diff.build(rows, np.stack([vec(0), vec(0), vec(1)]), np.stack([vec(2), vec(2)]), arts, [npr.feed, pbs.feed])
    assert len(shaped["shared"]) == 1 and len(shaped["numbers"]) == 1
    with seeded_db.tx() as c:
        repo.save_story_facts(c, STORY, shaped, None, "test-model", "v4", None)
    return shaped


def lines_of(shaped):
    return [x for r in shaped["shared"] for x in r["lines"]] + \
           [x for g in shaped["numbers"] for v in g["vals"] for x in v["lines"]]


def test_export_compares_in_source_words_only(sourced, client):
    html = client.get("/api/digest.html").text
    (story,) = [part for part in html.split("<h2>") if "ZZVOICE" in part]
    compared = story[story.index("Matched across outlets"):story.index("Individual voices")]
    assert "demo data" not in story
    figures = story[story.index("Figures differ"):story.index("<ul><li><a")]
    assert "ZZ" not in compared and "ZZ" not in figures
    assert "The storm killed 12 people in the town." in compared and "At least 12 people died in the town." in compared
    assert "<b>$3 million</b>" in figures and "<b>$5 million</b>" in figures
    assert "ZZVOICE roads." in html and NOTE in html and "model's wording" in html
    assert not [p for p in BANNED if p in html.lower()]


@pytest.mark.ui
def test_screens_compare_in_source_words_only(sourced, live_server):
    sync_api = pytest.importorskip("playwright.sync_api")
    from shots import new_page
    with sync_api.sync_playwright() as p:
        browser = p.chromium.launch()
        ctx, page = new_page(browser, (live_server,))
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(live_server)
        page.wait_for_selector(".ov-sec")
        page.click('[data-act="view"][data-v="digest"]')
        page.click(f'.s-card[data-id="{STORY}"]')
        page.wait_for_selector(".match")
        matched, figures = page.locator(".fgroup.t-green"), page.locator(".fgroup.t-amber")
        # every quoted line is a stored source line, and nothing the model wrote is in either group
        texts = page.locator(".fgroup.t-green .f-src, .fgroup.t-amber .f-src").all_text_contents()
        assert sorted(texts) == sorted(x["t"] for x in lines_of(sourced)) and len(texts) == 4
        for group in (matched, figures):
            assert "ZZ" not in group.inner_html()
        assert figures.locator("mark.val").all_text_contents() == ["$3 million", "$5 million"]
        assert page.locator(".fgroup.t-green .count").count() == 1  # the group's count: no shared outlet pill
        # a line opens its paragraph, with the list and the lead-in it belongs to
        first = page.locator('.match [data-act="fact"]').filter(has_text="The storm killed 12 people")
        first.click()
        para = page.locator(".match .para")
        assert para.locator("mark").text_content() == "- The storm killed 12 people in the town."
        assert "The agency listed what happened:" in para.text_content() and "Roads stayed shut." in para.text_content()
        assert "Damage at the port" not in para.text_content()
        page.click('.match [data-act="article"]')
        marked = page.locator("#modal .article mark.ok").all_text_contents()
        assert any("The storm killed 12 people" in m for m in marked), marked
        page.click('#modal [data-act="close"]')
        page.click('[data-act="gate"]')
        reasons = {e.locator(".f-text").text_content(): e.locator(".bad").first.text_content()
                   for e in page.locator(".checks .dropped.t-rose").all()}
        assert "numbers don't match" in reasons["ZZDROP crews saw 31 boats."]
        assert "joins separate parts" in reasons["ZZDROP joined."]
        assert "no exact copy of this quote" in reasons["ZZDROP absent."]
        says = {"ZZDROP crews saw 31 boats.": "lacks a number", "ZZDROP joined.": "in separate parts",
                "ZZDROP absent.": "no exact copy"}
        for text, expected in says.items():  # the article window opens, and explains each drop truthfully
            entry = page.locator(".checks .dropped.t-rose").filter(has_text=text)
            entry.locator('[data-act="article"]').click()
            page.wait_for_selector("#modal[open]", timeout=3000)
            assert page.locator("#modal .warnbox").filter(has_text=text).inner_text().count(expected) == 1, text
            page.click('#modal [data-act="close"]')
        page.click('[data-act="gate"]')
        voices = page.locator(".fgroup.t-violet")
        assert "ZZVOICE roads." in voices.text_content() and NOTE in voices.text_content()
        assert "model's wording" in voices.text_content().lower()
        seen = page.locator("body").text_content().lower()
        page.click('[data-act="view"][data-v="blind"]')
        page.click('.bl-tabs [data-val="voices"]')
        page.wait_for_selector(".bv-head")
        blind = page.locator("body").text_content()
        assert "Individual voices" in blind and NOTE in blind
        assert not [w for w in BANNED if w in seen or w in blind.lower()]
        ctx.close()
        browser.close()
    assert not errors, errors
