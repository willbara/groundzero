from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime

import pytest

from gz import time as gzt
from gz.pipeline import tally, text, verify


@dataclass
class A:
    id: int
    feed: str
    title: str
    text: str
    at: int = 0
    img: str | None = None


@pytest.mark.parametrize("s,a_is_one,want", [
    ("Killed 1,200 people", False, ["1200"]),
    ("1,000,000 and 3.5%", False, ["1000000", "3.5"]),
    ("two of the twelve", False, ["2", "12"]),
    ("a new record", True, ["1"]),
    ("a new record", False, []),
    ("someone else", False, []),  # \bone\b must not match inside "someone"
])
def test_nums_in(s, a_is_one, want):
    assert verify.nums_in(s, a_is_one) == want


@pytest.mark.parametrize("sent,who", [
    ("The ceasefire holds, according to Defense Minister Dara Voss.", "Defense Minister Dara Voss"),
    ("President Kwan said the deal was done.", "President Kwan"),
    ("the deal was done, officials said.", "Unnamed source"),
])
def test_speaker(sent, who):
    assert verify.speaker(sent) == who


def test_norm_modes():
    assert verify.norm("It’s  “Fine”\nNow") == 'it\'s "fine" now'
    assert verify.norm("It’s", "strict") == "It’s"


def _story(text_body: str):
    return [A(1, "x", "Headline here", text_body)]


def _facts(row, kind="shared"):
    return {"shared": [row] if kind == "shared" else [], "unique": [], "claims": [], "numbers": [], "dropped": []}


def test_gate_missing_quote():
    arts = _story("The council approved the budget on Tuesday.")
    f = verify.support_check(_facts({"t": "Budget approved.", "o": ["x"], "q": {"o": "x", "t": "approved the plan"}}), arts)
    assert f["shared"] == [] and f["dropped"][0]["why"] == "missing"


def test_gate_changed_number():
    arts = _story("The storm killed 12 people across the region.")
    f = verify.support_check(_facts({"t": "The storm killed 21 people.", "o": ["x"],
                                     "q": {"o": "x", "t": "The storm killed 12 people"}}), arts)
    d = f["dropped"][0]
    assert (d["why"], d["miss"], d["have"]) == ("numbers", ["21"], ["12"])


def test_gate_lost_attribution_moves_to_claims():
    arts = _story("The plant is safe, the mayor said on Monday.")
    f = verify.support_check(_facts({"t": "The plant is safe.", "o": ["x"],
                                     "q": {"o": "x", "t": "The plant is safe"}}), arts)
    assert f["shared"] == [] and f["moved"] == 1
    assert f["claims"][0]["moved"] == "shared" and f["claims"][0]["kind"] == "attributed"


def test_gate_keeps_good_fact_and_is_idempotent():
    arts = _story("The council approved the budget on Tuesday.")
    f = verify.support_check(_facts({"t": "The council approved the budget.", "o": ["x"],
                                     "q": {"o": "x", "t": "The council approved the budget"}}), arts)
    assert len(f["shared"]) == 1 and f["dropped"] == []
    assert verify.support_check(f, arts) is f and len(f["shared"]) == 1


def test_is_copy_and_wire_origin():
    body = "The quick brown fox jumped over the lazy dog near the river bank on a cold morning in November."
    arts = [A(1, "paper", "Fox jumps dog", body, at=10), A(2, "wire", "Fox jumps dog", body, at=20),
            A(3, "other", "Different take entirely", "Nothing in common with the rest of the text here at all.", at=5)]
    src = tally.sources_of(arts, {"wire": "Wire", "paper": "Newspaper", "other": "Newspaper"})
    # the paper ran first, but the wire is the origin of syndicated copy
    assert src.copy_of == {"paper": "wire"} and src.indep == 2


def test_assign_tiers_cap_and_cutoff():
    rs = [tally.Ranked(id=f"s{i}", folder="f", indep=i, n_feeds=i, first=i, has_facts=True) for i in range(1, 7)]
    tally.assign_tiers(rs, lambda f: 3, cap=2)
    assert {r.id: r.tier for r in rs} == {"s1": "C", "s2": "A", "s3": "A", "s4": "A", "s5": "B", "s6": "B"}
    tally.assign_tiers(rs, lambda f: 3, cap=2, llm_on=False)
    assert all(r.tier != "B" for r in rs)


def test_lead_index_picks_centroid_headline():
    heads = ["Orvane reinstates Quint as CEO", "Quint returns as Orvane CEO after probe", "Markets rally"]
    assert text.lead_index(heads) in (0, 1)
    assert text.lead_index(["only one"]) == 0


def test_word_diff():
    ops = text.word_diff_ops("the cat sat", "the dog sat")
    assert ops == [("=", ["the"]), ("-", ["cat"]), ("+", ["dog"]), ("=", ["sat"])]
    assert text.word_diff_html("a <b>", "a c") == "a <del>&lt;b&gt;</del> <ins>c</ins>"


def test_muted_by():
    assert text.muted_by(["GTA", "crypto"], ["GTA 6 delayed again"]) == "GTA"
    assert text.muted_by(["GTA"], ["Vegtables"]) is None
    # Escaped, so it must not raise. Like the demo's \b...\b, a word ending in a symbol never matches.
    assert text.muted_by(["c++"], ["Why C++ matters"]) is None


def test_time_helpers():
    t = gzt.local_hhmm_to_utc("17:15", date(2026, 11, 23))
    assert t == datetime(2026, 11, 23, 23, 15, tzinfo=UTC)
    assert gzt.to_iso(t) == "2026-11-23T23:15:00Z" and gzt.parse_iso("2026-11-23T23:15:00Z") == t
    assert gzt.fmt_hhmm(t) == "17:15" and gzt.long_date(t) == "Monday 23 November 2026"
    assert gzt.local_day_start(t) == datetime(2026, 11, 23, 6, 0, tzinfo=UTC)
    with pytest.raises(ValueError):
        gzt.to_iso(datetime(2026, 1, 1))
