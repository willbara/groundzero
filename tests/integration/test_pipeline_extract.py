"""Phase 6 with recorded model outputs (fake llama-server): extract → verify → diff, deterministic."""
from __future__ import annotations

import json

import pytest
from fakellama import FakeLlama
from fastapi.testclient import TestClient
from llmfix import FX, router

from gz.llm.services import build
from gz.server import create_app

FACT_STAGES = ["tally", "extract", "verify", "diff"]


@pytest.fixture
def ex(cfg, seeded_db):
    # the pipeline must produce the facts itself: drop the fixture's prepared proposals
    with seeded_db.tx() as c:
        c.execute("DELETE FROM facts")
        c.execute("DELETE FROM meta WHERE key LIKE 'facts_flags:%'")
    chat, emb = FakeLlama(model="qwen-test-1.7b.gguf"), FakeLlama(model="e5.gguf")
    chat.chat_router = router()
    app = create_app(cfg, seeded_db, llm=build(cfg, chat_transport=chat.transport(), embed_transport=emb.transport()))
    with TestClient(app) as client:
        yield client, chat, seeded_db


def run(client, stages=FACT_STAGES):
    r = client.post("/api/runs", json={"stages": stages, "force": True, "wait": True})
    assert r.status_code == 200, r.text
    return r.json()


def lines(r):
    return [ln["html"] for ln in r["log"]]


def test_extract_verify_diff(ex):
    client, chat, db = ex
    r = run(client)
    assert r["status"] == "ok", lines(r)
    assert r["prompt_version"] == "v4" and r["model"] == "qwen-test-1.7b"
    assert r["stats"]["tier_b"] == 10 and r["stats"]["extracted"] >= 8
    # every call is recorded with real timings; the prompt carries the system instructions first
    calls = db.conn.execute("SELECT COUNT(*), SUM(ok), SUM(prompt_ms > 0) FROM llm_calls WHERE kind='extract'").fetchone()
    assert calls[0] == chat.count("chat") == calls[1] == calls[2] > 0
    body = next(b for k, b in chat.calls if k == "chat")
    assert body["messages"][0]["role"] == "system" and body["response_format"]["type"] == "json_schema"
    # the gate ran on every row and persisted its verdict
    st = dict(db.conn.execute("SELECT status, COUNT(*) FROM facts GROUP BY status").fetchall())
    assert st.get("verified", 0) > 30 and st.get("dropped", 0) >= 2
    reasons = {r[0] for r in db.conn.execute("SELECT drop_reason FROM facts WHERE status='dropped'")}
    assert "missing" in reasons  # "numbers" comes from The Atlantic, which is paywalled (see below)
    # paywalled and video feeds are coverage-only: never sent to the model
    sent = {r[0] for r in db.conn.execute("SELECT DISTINCT a.feed_id FROM llm_calls l JOIN articles a ON a.id=l.article_id")}
    assert not sent & {"nyt", "wsj", "wapo", "atlantic", "ap", "reuters"}
    iowa = db.conn.execute("SELECT drop_reason FROM facts WHERE story_id='n-iowa' AND text LIKE '%rescheduled%'").fetchone()
    assert iowa and iowa[0] == "missing"
    # the UI gets checked, grouped facts with ok flags; figures that differ survive as a group
    d = client.get("/api/derived").json()["stories"]
    lib = d["n-libya"]["facts"]
    assert lib["checked"] and lib["model"] == "qwen-test-1.7b" and lib["prompt"] == "v4"
    assert lib["numbers"] and len(lib["numbers"][0]["vals"]) >= 2
    rows = [x for k in ("shared", "unique", "claims") for x in lib[k]]
    assert rows and all(x["ok"] for x in rows)
    assert any(line.startswith("support check") and "quotes verified" in line for line in lines(r))


def test_second_run_extracts_nothing_new(ex):
    client, chat, _ = ex
    run(client)
    n = chat.count("chat")
    r = run(client)
    assert chat.count("chat") == n and r["stats"]["extracted"] == 0
    assert any("0 to extract" in line for line in lines(r))


def test_gate_rejects_each_failure_class(cfg, seeded_db):
    """Hand-corrupted model output for one article: missing quote, changed number, lost attribution."""
    art = next(a for a in FX.articles if a.id == 27)  # Guardian, n-libya: "seven domestically made naval drones"
    corrupt = [
        {"kind": "fact", "text": "Ukraine used submarines.", "quote": "Ukraine deployed submarines off Libya",
         "who": "", "label": "", "value": ""},
        {"kind": "fact", "text": "Ukraine launched 9 drones.", "quote": art.text[art.text.index("Ukraine’s security service, the SBU"):][:95],
         "who": "", "label": "", "value": ""},
        {"kind": "fact", "text": "The drones were launched from a mothership.",
         "quote": "the SBU, said seven domestically made naval drones were launched from a mothership",
         "who": "", "label": "", "value": ""},
    ]
    with seeded_db.tx() as c:
        c.execute("DELETE FROM facts")
    chat, emb = FakeLlama(), FakeLlama()
    chat.chat_router = router({art.id: corrupt})
    app = create_app(cfg, seeded_db, llm=build(cfg, chat_transport=chat.transport(), embed_transport=emb.transport()))
    with TestClient(app) as client:
        run(client)
    rows = {r["text"]: (r["status"], r["drop_reason"], json.loads(r["drop_detail"]))
            for r in seeded_db.conn.execute("SELECT * FROM facts WHERE article_id=27")}
    assert rows["Ukraine used submarines."][:2] == ("dropped", "missing")
    st, why, det = rows["Ukraine launched 9 drones."]
    assert (st, why, det["miss"]) == ("dropped", "numbers", ["9"])
    st, _, det = rows["The drones were launched from a mothership."]
    assert st == "moved" and det["who"] and "said" in det["sentence"]


def test_truncation_and_context_warnings(ex):
    client, chat, _ = ex
    client.put("/api/settings", json={"trunc": 100})
    chat.n_ctx = 700
    r = run(client)
    text = " ".join(lines(r))
    assert "truncated" in text and "did not fit" in text and r["status"] == "warn"


def test_chat_server_killed_mid_run_then_recovers(ex):
    client, chat, db = ex
    chat.die_after_chats = 6
    r = run(client)
    assert r["status"] == "warn" and r["stats"]["extract_failed"] >= 1
    assert any("failed" in line for line in lines(r))
    chat.die_after_chats = None
    chat.up = True
    r2 = run(client)
    assert r2["status"] == "ok" and r2["stats"]["extracted"] >= 1, lines(r2)


def test_extract_now_on_demand(ex):
    client, chat, db = ex
    d = client.get("/api/derived").json()["stories"]
    sid = next(k for k, v in d.items() if v["indep"] >= 2 and v["tier"] == "A")
    out = client.post(f"/api/stories/{sid}/extract").json()
    assert out["stories"][sid]["extracted"] is True and out["stories"][sid]["facts"]["checked"]
    assert db.conn.execute("SELECT on_demand FROM story_facts WHERE story_id=?", (sid,)).fetchone()[0] == 1


def test_extract_now_unavailable_and_off(client):
    """With no chat server (the default test app), extract-now answers 503 instead of faking facts."""
    sid = next(k for k, v in client.get("/api/derived").json()["stories"].items() if v["indep"] >= 2)
    assert client.post(f"/api/stories/{sid}/extract").status_code == 503
    client.put("/api/settings", json={"provider": "off"})
    assert client.post(f"/api/stories/{sid}/extract").status_code == 409
