from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("coverage_script", ROOT / "scripts" / "coverage.py")
cov = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cov)


def fact(text, quote="", kind="unique", status="verified", who="", aid=1):
    return {"article_id": aid, "text": text, "quote": quote, "kind": kind, "status": status, "who": who}


def test_covered_needs_every_term_and_accepts_alternatives():
    m = {"needs": ["halt|stop", "detonat"]}
    assert cov.covered(m, [fact("Kwan ordered the Army to halt the detonation.")])
    assert cov.covered(m, [fact("x", quote="He said to stop the detonation")])  # the quote counts too
    assert not cov.covered(m, [fact("Kwan ordered a halt.")])                   # one need missing
    assert not cov.covered(m, [fact("halt", quote="x"), fact("detonation")])     # needs must be in ONE fact


def test_covered_folds_case_and_curly_quotes():
    assert cov.covered({"needs": ["don't"]}, [fact("They DON’T agree")])


def test_dropped_facts_do_not_count():
    gold = {"status": "x", "articles": [{"id": 1, "feed": "f", "title": "t", "type": "t", "must": [
        {"kind": "event", "core": True, "says": "s", "needs": ["halt"]},
        {"kind": "claim", "core": False, "says": "s2", "needs": ["said"]}]}]}
    facts = [fact("Kwan will halt it", status="dropped"), fact("He said so", status="moved")]
    s = cov.score(gold, facts)
    assert s["core"] == [0, 1] and s["all"] == [1, 2] and len(s["misses"]) == 1
    assert cov.score(gold, [fact("halt", aid=99)])["all"][1] == 0  # article not in this run: not scored


@pytest.mark.parametrize("text,want", [
    ("November 12", True), ("2024", True), ("late 2025", True), ("July 2025 to March 2026", True),
    ("19%", False), ("$35", False), ("45", False), ("22 mm", False), ("3.5 million", False),
])
def test_is_date_only(text, want):
    assert cov.is_date_only(text) is want


def test_shape_checks_count_kept_facts_only():
    facts = [fact("He resigned on Monday."), fact("The incident was bad."), fact("Orvane named Quint CEO."),
             fact("The company said no", status="dropped"),
             fact("November 12", kind="figure"), fact("45%", kind="figure"),
             fact("Meta denies it", kind="claim", who=""), fact("Meta denies it", kind="claim", who="A spokesperson"),
             fact("Unknown said", kind="claim", who="Unnamed source")]
    sh = cov.shape(facts)
    assert sh == {"kept": 8, "pronoun_led": 2, "date_as_figure": 1, "claim_no_who": 2}


@pytest.mark.parametrize("text,want", [
    ("He resigned on Monday.", True), ("The group hacked a dozen companies.", True),
    ("The report found Whitfield made unwelcome advances.", True), ("This decision ends the pool.", True),
    ("This year's El Niño has topped previous records.", False), ("This week, Congress voted.", False),
    ("The attack on Iran by the U.S. and Israel halted traffic.", False), ("Orvane named Quint CEO.", False),
])
def test_pronoun_led_counts_only_bare_starts(text, want):
    assert cov.pronoun_led(text) is want


def test_gold_file_is_well_formed():
    g = json.loads(cov.GOLD.read_text())
    ids = [a["id"] for a in g["articles"]]
    assert len(ids) == len(set(ids)) and not {e["id"] for e in g["excluded"]} & set(ids)
    for a in g["articles"]:
        assert sum(m["core"] for m in a["must"]) == 1, a["id"]  # exactly one core item: the event
        assert all(m["needs"] and all(n == n.lower() for n in m["needs"]) for m in a["must"]), a["id"]


def test_regate_reruns_todays_gate_on_saved_facts():
    """A fact recorded as dropped for a reason the gate no longer holds is verified again, and the reverse."""
    facts = [{"article_id": 19, "feed_id": "npr", "kind": "unique", "status": "dropped", "drop_reason": "numbers",
              "text": "x", "quote": "zzz-not-in-the-article-zzz"}]
    if not (ROOT / "data" / "corpus.db").exists():
        pytest.skip("needs data/corpus.db (scripts/build_corpus.py)")
    out = cov.regate(facts)
    assert out[0]["status"] == "dropped" and out[0]["article_id"] == 19
