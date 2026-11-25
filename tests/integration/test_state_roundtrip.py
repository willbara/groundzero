"""Phase 2 acceptance: GET /state round-trips the fixture (diff against demo/data.js, ignoring ordering)."""
from __future__ import annotations

from gz.fixture import read_demo_json


def _by_id(items):
    return {x["id"]: x for x in items}


def _norm_story(s):
    s = dict(s)
    if s.get("facts") is None:
        s.pop("facts", None)
    return s


def test_state_roundtrips_fixture(client):
    got = client.get("/api/state?shape=demo").json()
    want = read_demo_json()
    for k in ("date", "now", "tz"):
        assert got[k] == want[k], k
    assert got["folders"] == want["folders"]
    assert _by_id(got["feeds"]) == _by_id(want["feeds"])
    assert _by_id(got["articles"]) == _by_id(want["articles"])
    assert {k: _norm_story(v) for k, v in _by_id(got["stories"]).items()} == \
        {k: _norm_story(v) for k, v in _by_id(want["stories"]).items()}
    key = lambda e: (e["id"], e["field"], e["seen"])  # noqa: E731
    assert sorted(got["edits"], key=key) == sorted(want["edits"], key=key)


def test_counts(client):
    got = client.get("/api/state?shape=demo").json()
    assert (len(got["feeds"]), len(got["folders"]), len(got["articles"]), len(got["stories"]), len(got["edits"])) == \
        (25, 2, 174, 20, 5)


def test_healthz_and_static(any_client):
    client = any_client
    assert client.get("/api/healthz").json() == {"ok": True}
    r = client.get("/")
    assert r.status_code == 200 and "Groundzero" in r.text
    assert client.get("/icons/npr.org.png").status_code == 200
