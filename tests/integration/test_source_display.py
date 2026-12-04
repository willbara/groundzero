"""The screens and the export, on a pipeline result with real source lines: comparisons show no model text."""
from __future__ import annotations

import numpy as np
import pytest

from gz import repo
from gz.pipeline import diff, groupcheck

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
            row("unique", "ZZDROP absent.", pbs, "The paper blamed the weather"),
            row("claim", "ZZCLAIM count.", pbs, "The paper counted the dead", who="ZZNOBODY"),
            row("claim", "ZZCLAIM toll.", pbs, "At least 12 people died in the town", who="ZZNOBODY"),
            row("claim", "ZZCLAIM roads.", npr, "Roads stayed shut", who="ZZNOBODY"),
            row("claim", "ZZCLAIM list.", npr, "The agency listed what happened", who="The agency")]
    rows, claims = rows[:-4], rows[-4:]
    rows[-3]["t"] = "ZZDROP crews saw 31 boats."
    diff.verify_rows(rows, arts)
    diff.verify_rows(claims, arts)
    assert [r["status"] for r in claims] == ["verified"] * 4, claims
    assert [r["status"] for r in rows] == ["verified"] * 5 + ["dropped"] * 3, rows
    assert [(r["info"]["why"], bool(r["info"].get("joined"))) for r in rows[5:]] == \
        [("numbers", False), ("missing", True), ("missing", False)]
    shaped = diff.build([*rows, *claims], np.stack([vec(0), vec(0), vec(1)]), np.stack([vec(2), vec(2)]), arts,
                        [npr.feed, pbs.feed])
    assert len(shaped["shared"]) == 1 and "numbers" not in shaped  # $3 million and $5 million stay apart
    # the group check approved the match (its own tests are in tests/unit/test_groupcheck.py)
    shaped["group_check"] = {"v": groupcheck.VERSION, "groups": {
        groupcheck.key(g): groupcheck.record(g, g) for g in groupcheck.asked_about(shaped, arts)}}
    with seeded_db.tx() as c:
        repo.save_story_facts(c, STORY, shaped, None, "test-model", "v4", None)
    return shaped


def lines_of(shaped):
    return [x for r in shaped["shared"] for x in r["lines"]]


def test_export_compares_in_source_words_only(sourced, client):
    html = client.get("/api/digest.html").text
    (story,) = [part for part in html.split("<h2>") if "Roads stayed shut." in part]
    compared = story[story.index("Matched across outlets"):story.index("Individual voices")]
    assert "demo data" not in story and "model's wording" not in story
    assert "ZZ" not in story  # nothing the model wrote is exported
    assert "Figures differ" not in html and "ZZ" not in compared
    assert "The storm killed 12 people in the town." in compared and "At least 12 people died in the town." in compared
    voices = story[story.index("Individual voices"):story.index("Attributed claims")]
    assert NOTE in voices and "- Roads stayed shut." in voices
    claimed = story[story.index("Attributed claims"):story.index("<ul><li><a")]
    # claims are the source's own sentences, name no unconfirmed speaker, and leave out the list's lead-in
    assert "listed what happened" not in claimed
    assert claimed.count("same sentence as in Individual voices") == 1  # the roads sentence is a voice too
    assert "The paper counted the dead." in claimed and "<strong>Attributed</strong>" in claimed
    assert claimed.count("same sentence as in Matched, above") == 1  # the toll sentence is already there
    assert not [p for p in BANNED if p in html.lower()]


def test_a_match_the_group_check_has_not_approved_is_not_shown(sourced, seeded_db, client):
    unchecked = {k: v for k, v in sourced.items() if k != "group_check"}
    with seeded_db.tx() as c:
        repo.save_story_facts(c, STORY, unchecked, None, "test-model", "v4", None)
    (story,) = [part for part in client.get("/api/digest.html").text.split("<h2>") if "Roads stayed shut." in part]
    assert "Matched across outlets" not in story
    voices = story[story.index("Individual voices"):story.index("Attributed claims")]
    assert "The storm killed 12 people in the town." in voices and "At least 12 people died in the town." in voices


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

        def tab(k):  # one group is on screen at a time
            page.click(f'.fact-tabs [data-val="{k}"]')

        matched = page.locator('.fact-list[data-group="shared"]')
        # every quoted line is a stored source line, and nothing the model wrote is shown
        texts = matched.locator(".f-src").all_text_contents()
        assert sorted(texts) == sorted(x["t"] for x in lines_of(sourced)) and len(texts) == 2
        assert "ZZ" not in matched.inner_html()
        # different figures are each outlet's own line: no "differ" card or count anywhere on the page
        assert page.locator(".fact-list.t-amber").count() == 0 and "Figures differ" not in page.locator("body").inner_text()
        assert matched.locator(".count").count() == 0  # no shared outlet pill; the tab carries the group's count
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
        # each stored line is its own paragraph; a long one breaks after four sentences, at a full stop only
        assert page.locator("#modal .article p").count() >= 4

        def shown(text):
            return page.evaluate("""async text => {
                const { articleText } = await import('/js/render/common.js');
                const box = document.createElement('div');
                box.innerHTML = articleText(text);
                return [...box.querySelectorAll('p')].map(p => p.textContent);
            }""", text)

        assert shown("One. Two. Three. Mr. Four left on Nov. 30. Five.\nSix.") == \
            ["One. Two. Three. Mr. Four left on Nov. 30.", "Five.", "Six."]
        assert shown("One. Two. Three. “Why?” Four asked! Still four... Done. Next.") == \
            ["One. Two. Three. “Why?” Four asked! Still four... Done.", "Next."]
        assert shown("One. Two. Three. “Four. Five.” Six.") == ["One. Two. Three. “Four. Five.”", "Six."]
        # a line broken mid-sentence runs on; a subheading and a list keep their own lines
        assert shown("It streams on\nNetflix\n, they say, and you\ncan watch.\nNew Attacks\nThey grew:\n- one") == \
            ["It streams on Netflix, they say, and you can watch.", "New Attacks", "They grew:", "- one"]
        assert page.locator("#modal .warnbox").count() == 0
        page.click('#modal [data-act="close"]')
        assert page.locator('[data-act="gate"]').count() == 0
        assert "Source lines checked" in page.locator("#dRead").text_content()
        page.evaluate("""async () => {
            const { S } = await import('/js/state.js');
            const { rerenderReader } = await import('/js/actions.js');
            S.developerTools = true;
            rerenderReader();
        }""")
        page.click('[data-act="gate"]')
        assert page.locator(".checks .fact-tabs button").all_text_contents() == ["Dropped3"]  # no empty tab
        reasons = {e.locator(".sc-wrote").text_content(): e.locator(".sc-why").text_content()
                   for e in page.locator('.checks [data-group="dropped"] .sc-item').all()}
        assert "not in the quote: 31" in reasons["ZZDROP crews saw 31 boats."]
        assert "joins separate passages" in reasons["ZZDROP joined."]
        assert "not found in the article" in reasons["ZZDROP absent."]
        says = {"ZZDROP crews saw 31 boats.": "lacks a number", "ZZDROP joined.": "in separate parts",
                "ZZDROP absent.": "no exact copy"}
        for text, expected in says.items():  # the article window opens, and explains each drop truthfully
            entry = page.locator('.checks [data-group="dropped"] .sc-item').filter(has_text=text)
            entry.locator('[data-act="article"]').click()
            page.wait_for_selector("#modal[open]", timeout=3000)
            assert page.locator("#modal .warnbox").filter(has_text=text).inner_text().count(expected) == 1, text
            page.click('#modal [data-act="close"]')
        page.click('[data-act="gate"]')
        tab("unique")
        voices = page.locator('.fact-list[data-group="unique"]')
        assert "ZZ" not in voices.inner_html() and NOTE in voices.text_content()
        assert "model's wording" not in voices.text_content().lower()
        names = voices.locator(".f-by b").all_text_contents()
        assert names == sorted(names, key=str.lower)  # by outlet, A to Z; then each outlet's lines in article order
        assert voices.locator(".f-src").all_text_contents() == [
            "- Roads stayed shut.", "Damage at the port reached $3 million.", "Damage at the port reached $5 million."]
        voices.locator('[data-act="fact"]').filter(has_text="Roads stayed shut").click()  # a voice opens its paragraph too
        assert voices.locator(".para mark").text_content() == "- Roads stayed shut."
        tab("claims")
        said = page.locator('.fact-list[data-group="claims"]')
        assert "ZZ" not in said.inner_html() and "model's wording" not in said.text_content().lower()
        assert [t.strip() for t in said.locator(".f-who").all_text_contents()] == ["Attributed"] * 3
        assert said.locator(".f-src").all_text_contents() == ["The paper counted the dead."]
        folded = said.locator('[data-act="fact"]').filter(has_text="same sentence as in Matched")
        assert folded.count() == 1
        assert said.locator(".f-again").filter(has_text="same sentence as in Individual voices").count() == 1
        folded.click()  # opening it shows the sentence, in its paragraph
        opened = said.locator(".fact.open")
        assert opened.locator(".f-src").text_content() == "At least 12 people died in the town."
        assert opened.locator(".para mark").text_content() == "At least 12 people died in the town."
        assert said.locator(".f-again").count() == 1  # the other folded row stays folded
        seen = page.locator("body").text_content().lower()
        assert not [w for w in BANNED if w in seen]
        ctx.close()
        browser.close()
    assert not errors, errors


@pytest.mark.ui
def test_matched_tab_stays_when_empty(sourced, seeded_db, live_server):
    with seeded_db.tx() as c:
        repo.save_story_facts(c, STORY, {**sourced, "shared": []}, None, "test-model", "v4", None)
    sync_api = pytest.importorskip("playwright.sync_api")
    from shots import new_page
    with sync_api.sync_playwright() as p:
        browser = p.chromium.launch()
        ctx, page = new_page(browser, (live_server,))
        page.goto(live_server)
        page.wait_for_selector(".ov-sec")
        page.click('[data-act="view"][data-v="digest"]')
        page.click(f'.s-card[data-id="{STORY}"]')
        page.wait_for_selector(".fact-tabs")
        tabs = page.locator(".fact-tabs button")
        assert tabs.first.get_attribute("data-val") == "shared" and tabs.first.text_content().endswith("0")
        assert page.locator('.fact-list[data-group="unique"]').count() == 1  # opens on the first group with lines
        tabs.first.click()
        shown = page.locator('.fact-list[data-group="shared"]')
        assert shown.text_content().strip() == "No matching lines found in this story."
        ctx.close()
        browser.close()
