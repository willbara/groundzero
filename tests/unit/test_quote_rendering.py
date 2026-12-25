"""Render verified source lines with Playwright's bundled Node, without a browser or server."""
import json
import subprocess
from html import escape
from pathlib import Path

import pytest
from playwright._impl._driver import compute_driver_executable
from test_diff import A

from gz.pipeline.verify import source_line

RENDER = """
globalThis.window = {};
globalThis.document = { querySelector: () => ({ getContext() {} }) };
globalThis.matchMedia = () => ({ addEventListener() {} });
globalThis.addEventListener = () => {};
globalThis.IntersectionObserver = class {};
const { factsPanel, summaryPanel, lineDetail } = await import("./web/js/render/digest.js");
const { FD, st } = await import("./web/js/state.js");
FD.a = { name: "Lantern" };
Object.assign(st, { open: new Set(), factTab: {}, checkTab: {} });
const { text, lines } = JSON.parse(process.argv[1]);
const claims = lines.map(l => ({ o: [l.o], lines: [l], kind: "direct" }));
const facts = { sourced: true, claims, shared: [], unique: [], dropped: [], summary: { lines } };
const story = { id: "s", arts: [{ id: 1, text }], facts };
console.log(JSON.stringify([factsPanel(story), summaryPanel(story), lines.map(l => lineDetail(story, l)), lines]));
"""


def render(text, *quotes):
    art = A(1, "a", "Lantern walk", text)
    lines = [dict(source_line([art], {"o": "a", "t": q}), o="a") for q in quotes]
    for line in lines:
        assert text[line["s"]:line["e"]] == line["t"]
    node, _ = compute_driver_executable()
    data = json.dumps({"text": text, "lines": lines})
    result = subprocess.check_output([node, "--input-type=module", "-e", RENDER, data],
                                     cwd=Path(__file__).resolve().parents[2], text=True)
    facts, summary, details, after = json.loads(result)
    assert after == lines
    return facts, summary, details


@pytest.mark.parametrize(("opening", "closing"), [("“", "”"), ('"', '"')])
def test_source_excerpts_hide_only_unpaired_marks_across_paragraphs(opening, closing):
    first = "The lanterns glow blue & green."
    last = "We light them at dusk, said the keeper."
    whole = f"{opening}Meet at the gate,{closing} the keeper added."
    text = f"{opening}{first}\n\nWe light them at dusk,{closing} said the keeper.\n{whole}"
    facts, summary, details = render(text, "lanterns glow", "light them", "Meet at the gate")
    for expected, detail in zip((first, last, whole), details, strict=True):
        row = f'<span class="quote f-src">{escape(expected)}</span>'
        assert row in facts
        assert row in summary
        assert f"<mark>{escape(expected)}</mark>" in detail


@pytest.mark.parametrize(("api", "header"), [(False, "Written by the local model"), (True, "Written by API model")])
def test_a_summary_says_which_kind_of_model_wrote_it(api, header):
    text = "The lanterns glow blue."
    lines = [{"o": "a", "a": 1, "f": "text", "s": 0, "e": len(text), "t": text}]
    card = {"form": "written", "sentences": [{"text": text, "from": 0}], "lines": lines, **({"api": True} if api else {})}
    node, _ = compute_driver_executable()
    script = RENDER.replace("summary: { lines }", f"summary: {json.dumps(card)}")
    result = subprocess.check_output([node, "--input-type=module", "-e", script, json.dumps({"text": text, "lines": lines})],
                                     cwd=Path(__file__).resolve().parents[2], text=True)
    assert f'<span class="pmeta">{header}</span>' in json.loads(result)[1]


def test_highlight_keeps_a_pair_split_across_its_boundary_and_an_inch_mark():
    # A long paragraph exceeds the verifier's quotation window, but fits in the expanded detail.
    first = 'We cut a 6" ribbon.'
    rest = "The ribbon fluttered. " * 30 + "Then we tied it.”"
    facts, _, details = render(f"“{first} {rest}", "We cut")
    assert f'<span class="quote f-src">{escape(first)}</span>' in facts
    assert f"<mark>“{escape(first)}</mark> {rest}" in details[0]


@pytest.mark.parametrize("sentence", [
    "„Die Laternen leuchten blau“, sagte der Wärter.",
    "„Latarnie świecą na niebiesko”, powiedział strażnik.",
    "”Lyktorna lyser blått”, sa vakten.",
    "“The lanterns glow blue,\" the keeper said.",
    "\"The lanterns glow blue,” the keeper said.",
    "“We cut a 6\" ribbon,” the keeper said.",
    "\"The sign says “open” tonight,\" the keeper said.",
    "The sign reads blue/\"open\" tonight.",
])
def test_complete_quotations_keep_their_marks(sentence):
    facts, _, _ = render(sentence, sentence)
    assert f'<span class="quote f-src">{escape(sentence)}</span>' in facts
