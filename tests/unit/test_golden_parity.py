"""Phase 1 acceptance: the Python port reproduces the demo's own output for every story.

Golden files come from scripts/golden_dump.py, which runs demo/app.js in a browser:
  demo_1715.json  the demo at boot (clock 17:15, 154 articles placed)
  demo_all.json   every article placed (174)
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from gz import fixture
from gz.pipeline.digest import Settings, derive

GOLDEN = Path(__file__).resolve().parents[1] / "golden"
FX = fixture.load()


def _strip_ok(x):
    if isinstance(x, dict):
        return {k: _strip_ok(v) for k, v in x.items() if k != "ok"}
    if isinstance(x, list):
        return [_strip_ok(v) for v in x]
    return x


def _run(golden: dict):
    placed = set(golden["placed"])
    arts = [a for a in FX.articles if a.id in placed]
    return derive(FX.stories, arts, FX.feeds, Settings())


@pytest.fixture(scope="module", params=["demo_1715.json", "demo_all.json"])
def case(request):
    g = json.loads((GOLDEN / request.param).read_text())
    return g, _run(g)


def test_twenty_named_stories_present(case):
    g, _ = case
    named = [s for s in g["stories"] if not s["id"].startswith("x")]
    assert len(named) == 20


def test_story_set_and_members(case):
    g, r = case
    assert [s["id"] for s in g["stories"]] == r.order
    for s in g["stories"]:
        assert sorted(a.id for a in r.stories[s["id"]].arts) == s["arts"], s["id"]


def test_indep_copyof_tier(case):
    g, r = case
    for s in g["stories"]:
        d = r.stories[s["id"]]
        assert (d.indep, d.copy_of, d.tier) == (s["indep"], s["copyOf"], s["tier"]), s["id"]


def test_lead_headline(case):
    g, r = case
    for s in g["stories"]:
        d = r.stories[s["id"]]
        assert (d.lead.id, d.title) == (s["lead"], s["title"]), s["id"]


def test_support_check_kept_moved_dropped(case):
    g, r = case
    for s in g["stories"]:
        assert _strip_ok(r.stories[s["id"]].facts) == s["facts"], s["id"]


def test_totals(case):
    g, r = case
    # the demo counted "figures differ" cards (since removed); the app counts matched rows, which the demo didn't
    assert {k: v for k, v in r.totals.items() if k != "matched"} == {k: v for k, v in g["totals"].items() if k != "differ"}


def test_fixture_has_each_gate_case():
    """The deliberate cases named in  are really exercised."""
    g = json.loads((GOLDEN / "demo_1715.json").read_text())
    facts = {s["id"]: s["facts"] for s in g["stories"] if s["facts"]}
    iowa = [d for d in facts["n-iowa"]["dropped"] if "Friday" in d["t"]]
    assert iowa and iowa[0]["why"] == "missing"
    whys = {d["why"] for f in facts.values() for d in f["dropped"]}
    assert {"missing", "numbers"} <= whys
    assert sum(f.get("moved", 0) for f in facts.values()) >= 1
    copies = {s["id"]: s["copyOf"] for s in g["stories"] if s["copyOf"]}
    assert copies, "fixture should contain syndicated copies"
