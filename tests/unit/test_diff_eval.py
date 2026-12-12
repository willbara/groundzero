"""The diff scorer counts what it says it counts, and the labels are well formed."""
from __future__ import annotations

import importlib.util
import json
import re
import sqlite3
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))  # diff_eval imports its sibling scripts
_spec = importlib.util.spec_from_file_location("diff_eval", ROOT / "scripts" / "diff_eval.py")
ev = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ev)

from golden_text import span_holds  # noqa: E402

STORY = {"id": "s", "differences": [{"says": "toll", "values": {"a": 12, "b": 15}}], "facts": [
    {"key": "resign", "core": True, "says": "", "in": ["a", "b", "c"], "needs": ["resign"]},
    {"key": "term", "says": "", "in": ["a", "b"], "needs": ["fifth term"]},
]}


def shared(shown, *members):
    """A merged row showing `shown`; members are (outlet, sentence)."""
    outlets = sorted({o for o, _ in members})
    first = next(o for o, t in members if t == shown)
    return {"t": shown, "o": outlets, "q": {"o": first, "t": shown}, "members": [{"o": o, "t": t} for o, t in members]}


def score(*rows, cards=()):
    return ev.score_story(STORY, {"shared": list(rows), "numbers": list(cards)}, [])


def test_a_row_every_outlet_earned_is_true_and_found():
    r = score(shared("He will resign.", ("a", "He will resign."), ("b", "He is resigning, he said: resign."),
                     ("c", "He plans to resign.")))
    assert (r["rows_true"], r["false_credits"], r["unearned"], r["hidden"]) == (1, 0, 0, 0)
    assert r["found"] == {"resign"} and r["core_all"] == {"resign"}


def test_merging_different_facts_hides_them_and_can_earn_no_credit():
    r = score(shared("He will resign.", ("a", "He will resign."), ("b", "He is in his fifth term.")))
    assert (r["rows_true"], r["false_credits"], r["unearned"], r["hidden"]) == (1, 0, 1, 1)  # true of b, by luck
    assert r["found"] == set() and r["core_all"] == set()


def test_credit_for_what_the_article_does_not_say_is_false():
    r = score(shared("He is in his fifth term.", ("a", "He is in his fifth term."), ("c", "He will resign.")))
    assert (r["rows_true"], r["false_credits"], r["hidden"]) == (0, 1, 1)
    r = score(shared("An unlabelled detail.", ("a", "An unlabelled detail."), ("b", "He will resign.")))
    assert (r["rows_true"], r["false_credits"]) == (0, 1)


def test_cards_are_true_only_if_they_match_a_labelled_difference():
    def card(*vals):
        return {"label": "death toll", "vals": [{"v": v, "o": [o], "q": {"o": o, "t": v}} for o, v in vals]}
    r = score(cards=[card(("a", "12"), ("b", "15")), card(("a", "12"), ("b", "99")), card(("a", "12"), ("c", "15"))])
    assert (r["cards_true"], r["cards_false"], r["diffs_found"]) == (1, 2, {0})


def test_labels_are_well_formed():
    gold = json.loads((ROOT / "tests" / "golden" / "diff" / "gold.json").read_text())
    stories = {s["id"]: {a["feed"] for a in s["articles"]}
               for s in json.loads((ROOT / "tests" / "golden" / "diff" / "stories.json").read_text())["stories"]}
    assert [s["id"] for s in gold["stories"]] == list(stories)
    for s in gold["stories"]:
        keys = [f["key"] for f in s["facts"]]
        assert len(keys) == len(set(keys)), s["id"]
        assert any(f.get("core") for f in s["facts"]), s["id"]
        for f in s["facts"]:
            assert len(f["in"]) >= 2 and set(f["in"]) | set(f.get("also", [])) <= stories[s["id"]], (s["id"], f["key"])
            assert list(f["evidence"]) == f["in"], (s["id"], f["key"], "one article quote per listed outlet")
            assert all(set(r) == {"at", "len", "sha"} for r in f["evidence"].values()), (s["id"], f["key"], "refs, not words")
            for rx in [*f["needs"], *f.get("not", [])]:
                re.compile(rx)
        for d in s["differences"]:
            assert set(d["values"]) <= stories[s["id"]] and len(set(d["values"].values())) >= 2


def test_every_label_quote_is_where_the_label_says_in_that_outlets_article():
    """Needs the local-only frozen corpus. Each label keeps the offset, length and fingerprint of its quote in the
    folded headline and text, never the words. (That each quote is within the 1000 tokens the model sees was
    checked when labelling; that needs the chat server's tokenizer.)"""
    corpus = ROOT / "data" / "corpus.db"
    if not corpus.exists():
        pytest.skip("data/corpus.db is local-only and not present")
    db = sqlite3.connect(f"file:{corpus}?mode=ro", uri=True)
    diff = ROOT / "tests" / "golden" / "diff"
    ids = {(s["id"], a["feed"]): a["id"] for s in json.loads((diff / "stories.json").read_text())["stories"]
           for a in s["articles"]}
    for s in json.loads((diff / "gold.json").read_text())["stories"]:
        for f in s["facts"]:
            for outlet, ref in f["evidence"].items():
                title, text = db.execute("select title, text from articles where id=?", (ids[s["id"], outlet],)).fetchone()
                assert span_holds(ev.fold(f"{title}\n{text}"), ref), (s["id"], f["key"], outlet)
