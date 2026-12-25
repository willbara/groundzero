"""Phase 6 with recorded model outputs (fake llama-server): extract → verify → diff, deterministic."""
from __future__ import annotations

import asyncio
import json
from unittest.mock import AsyncMock, Mock

import pytest
from conftest import offline_resolver
from fakellama import FakeLlama
from fastapi.testclient import TestClient
from llmfix import FX, router

from gz import perf, repo
from gz.llm.services import build
from gz.pipeline import facts_job, groupcheck, summary
from gz.server import create_app

FACT_STAGES = ["tally", "extract", "verify", "diff"]


@pytest.fixture
def ex(cfg, pipeline_db):
    # the pipeline must produce the facts itself: drop the fixture's prepared proposals
    with pipeline_db.tx() as c:
        c.execute("DELETE FROM facts")
    chat, emb = FakeLlama(model="qwen-test-1.7b.gguf"), FakeLlama(model="e5.gguf")
    chat.chat_router = router()
    app = create_app(cfg, pipeline_db, llm=build(cfg, chat_transport=chat.transport(), embed_transport=emb.transport()))
    with TestClient(app) as client:
        yield client, chat, pipeline_db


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
    assert r["prompt_version"] == "v14" and r["model"] == "qwen-test-1.7b"
    case = FX.case
    assert r["stats"]["tier_b"] == case["tier_b"] and r["stats"]["extracted"] >= case["extracted_min"]
    # every call is recorded with real timings; the prompt carries the system instructions first
    calls = db.conn.execute("SELECT COUNT(*), SUM(ok), SUM(prompt_ms > 0) FROM llm_calls WHERE kind='extract'").fetchone()
    asked = sum(1 for k, b in chat.calls if k == "chat"
                and b["messages"][0]["content"] not in (groupcheck.PROMPT, summary.PROMPT, summary.NEWS_PROMPT))
    assert calls[0] == asked == calls[1] == calls[2] > 0
    body = next(b for k, b in chat.calls if k == "chat")
    assert body["messages"][0]["role"] == "system" and body["response_format"]["type"] == "json_schema"
    # the gate ran on every row and persisted its verdict
    st = dict(db.conn.execute("SELECT status, COUNT(*) FROM facts GROUP BY status").fetchall())
    assert st.get("verified", 0) > case["verified_over"] and st.get("dropped", 0) >= 2
    reasons = {r[0] for r in db.conn.execute("SELECT drop_reason FROM facts WHERE status='dropped'")}
    assert "missing" in reasons
    # paywalled and video feeds are coverage-only: never sent to the model
    sent = {r[0] for r in db.conn.execute("SELECT DISTINCT a.feed_id FROM llm_calls l JOIN articles a ON a.id=l.article_id")}
    assert not sent & case["never_sent"]
    made_up = db.conn.execute("SELECT drop_reason FROM facts WHERE story_id=? AND text LIKE '%' || ? || '%'",
                              case["dropped"]).fetchone()
    assert made_up and made_up[0] == "missing"
    # the UI gets checked, grouped facts with ok flags
    d = client.get("/api/derived").json()["stories"]
    lib = d[case["figures_story"]]["facts"]
    assert lib["checked"] and lib["model"] == "qwen-test-1.7b" and lib["prompt"] == "v14"
    assert "numbers" not in lib  # outlets are never compared on their figures
    rows = [x for k in ("shared", "unique", "claims") for x in lib[k]]
    assert rows and all(x["ok"] for x in rows)
    assert any(line.startswith("support check") and "quotes verified" in line for line in lines(r))


def test_second_run_extracts_nothing_new(ex):
    client, chat, _ = ex
    run(client)
    n = chat.count("chat")
    r = run(client)
    assert chat.count("chat") == n and r["stats"]["extracted"] == 0
    assert any("Extraction this run: 0 of up to" in line for line in lines(r))


def test_partial_story_retries_only_the_failed_article(ex):
    client, chat, db = ex
    chat.chat_replies = [{"status": 422, "message": "temporary failure"}]
    assert run(client)["status"] == "warn"
    failed = db.conn.execute("SELECT story_id, article_id FROM llm_calls WHERE kind='extract' AND ok=0").fetchone()
    assert db.conn.execute("SELECT sig FROM story_facts WHERE story_id=?", (failed["story_id"],)).fetchone()[0] is None
    before = db.conn.execute("SELECT COUNT(*) FROM llm_calls WHERE kind='extract'").fetchone()[0]
    assert run(client)["stats"]["extracted"] == 1
    assert db.conn.execute("SELECT COUNT(*) FROM llm_calls WHERE kind='extract'").fetchone()[0] == before + 1
    assert db.conn.execute("SELECT sig FROM story_facts WHERE story_id=?", (failed["story_id"],)).fetchone()[0]


def test_a_story_that_keeps_failing_does_not_hold_the_only_slot(ex):
    client, chat, db = ex
    assert client.put("/api/settings", json={"cap": 1}).status_code == 200
    chat.chat_replies = [{"status": 422, "message": "this article always fails"}]
    run(client)
    failed = db.conn.execute("SELECT story_id FROM story_facts WHERE sig IS NULL").fetchone()[0]
    run(client)
    read = {r["story_id"]: r["sig"] for r in db.conn.execute("SELECT story_id, sig FROM story_facts")}
    assert len(read) == 2 and read[failed] is None, "the next run reads another story before it tries this one again"


def test_coverage_only_story_does_not_use_an_extraction_slot(ex):
    client, _, db = ex
    assert client.put("/api/settings", json={"cap": 1}).status_code == 200
    story = FX.case["figures_story"]
    with db.tx() as c:
        for fid in {a.feed for a in FX.articles if a.story == story}:
            f = repo.get_feed(c, fid)
            repo.upsert_feed(c, f.model_copy(update={"cfg": f.cfg.model_copy(update={"paywall": "yes"})}))
    r = run(client)
    assert r["stats"]["extracted"] == 1
    assert any("with no readable articles" in line for line in lines(r))
    assert not db.conn.execute("SELECT 1 FROM llm_calls WHERE story_id=?", (story,)).fetchone()


def test_gate_rejects_each_failure_class(cfg, pipeline_db):
    """Hand-corrupted model output for one article: missing quote, changed number, lost attribution."""
    art = next(a for a in FX.articles if a.id == FX.case["gate_article"])
    corrupt = FX.case["corrupt"](art)
    with pipeline_db.tx() as c:
        c.execute("DELETE FROM facts")
    chat, emb = FakeLlama(), FakeLlama()
    chat.chat_router = router({art.id: corrupt})
    app = create_app(cfg, pipeline_db, llm=build(cfg, chat_transport=chat.transport(), embed_transport=emb.transport()))
    with TestClient(app) as client:
        run(client)
    rows = {r["text"]: (r["status"], r["drop_reason"], json.loads(r["drop_detail"]))
            for r in pipeline_db.conn.execute("SELECT * FROM facts WHERE article_id=?", (art.id,))}
    missing, number, unattributed = FX.case["gate_texts"]
    assert rows[missing][:2] == ("dropped", "missing")
    st, why, det = rows[number]
    assert (st, why, det["miss"]) == ("dropped", "numbers", ["9"])
    st, _, det = rows[unattributed]
    assert st == "moved" and det["who"] and "said" in det["sentence"]


def test_truncation_and_context_warnings(ex):
    client, chat, _ = ex
    client.put("/api/settings", json={"trunc": 100})
    chat.n_ctx = 700
    r = run(client)
    text = " ".join(lines(r))
    assert "truncated" in text and "did not fit" in text and r["status"] == "warn"
    # what the page shows beside "finished with warnings": the same lines as plain text, no markup
    assert r["warnings"] and all("<" not in w for w in r["warnings"])
    assert any("truncated" in w for w in r["warnings"])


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
    bus, sent = client.app.state.bus, []
    publish = bus.publish
    bus.publish = lambda ev, data: (sent.append((ev, data)), publish(ev, data))
    out = client.post(f"/api/stories/{sid}/extract").json()
    assert out["stories"][sid]["extracted"] is True and out["stories"][sid]["facts"]["checked"]
    assert db.conn.execute("SELECT on_demand FROM story_facts WHERE story_id=?", (sid,)).fetchone()[0] == 1
    # the page's progress bar: one event per article read, then the checks, ending at 1
    prog = [x for ev, x in sent if ev == "extract.progress"]
    assert prog and all(x["id"] == sid for x in prog)
    shares = [x["progress"] for x in prog]
    assert shares == sorted(shares) and shares[0] == 0 and shares[-1] == 1.0
    read = [x["step"] for x in prog if x["step"].startswith("Reading articles")]
    total = int(read[0].rsplit(" ", 1)[1])
    assert read == [f"Reading articles · {n} of {total}" for n in range(total + 1)]


def test_extract_now_unavailable_and_off(cfg, pipeline_db):
    """With no chat server, extract-now answers 503 instead of faking facts."""
    with TestClient(create_app(cfg, pipeline_db, resolver=offline_resolver)) as client:
        sid = next(k for k, v in client.get("/api/derived").json()["stories"].items() if v["indep"] >= 2)
        assert client.post(f"/api/stories/{sid}/extract").status_code == 503
        client.put("/api/settings", json={"provider": "off"})
        assert client.post(f"/api/stories/{sid}/extract").status_code == 409


def test_cap_is_per_run(ex):
    """Each run extracts up to `cap` stories that are new or changed, best first; unchanged ones don't count, and
    every story with facts shows them."""
    client, _, db = ex
    cap = 2
    assert client.put("/api/settings", json={"cap": cap}).status_code == 200
    first = run(client)
    assert first["stats"]["tier_b"] == first["stats"]["extracted"] == cap, lines(first)
    assert any("left for the next run" in line for line in lines(first))
    second = run(client)
    more = min(cap, FX.case["tier_b"] - cap)
    assert more > 0 and second["stats"]["extracted"] == more, lines(second)
    assert any(f"{cap} unchanged" in line for line in lines(second)), lines(second)
    saved = {r[0] for r in db.conn.execute("SELECT story_id FROM story_facts")}
    assert len(saved) == cap + more
    shown = {k for k, v in client.get("/api/derived").json()["stories"].items() if v["tier"] == "B"}
    assert shown == saved


def test_a_run_records_what_each_call_measured_and_the_servers_memory(ex, monkeypatch):
    """Settings → Model's numbers (gz/perf.py): each call names its file and setup, verification adds the verdicts and
    the server's memory is added to that run's calls after extraction and again after the last stage."""
    monkeypatch.setattr(perf, "memory", lambda cfg, role: {"peak_mb": 4321, "anon_mb": 987})
    client, chat, db = ex
    r = run(client)
    assert r["status"] == "ok", lines(r)
    rows = db.conn.execute("SELECT file, profile, reasoning, items, ctx, peak_mb, anon_mb, proposed, verified FROM llm_calls "
                           "WHERE kind='extract'").fetchall()
    assert rows and all(x["file"] and x["profile"] in ("cpu", "gpu") and x["reasoning"] == 0 and x["items"] == 1 for x in rows)
    assert all(x["peak_mb"] == 4321 and x["anon_mb"] == 987 and x["ctx"] for x in rows)
    scored = [x for x in rows if x["proposed"] is not None]
    assert scored and all(0 <= x["verified"] <= x["proposed"] for x in scored)
    assert sum(x["verified"] for x in scored) == db.conn.execute("SELECT COUNT(*) FROM facts WHERE status='verified'").fetchone()[0]
    s = perf.stats(db.conn, client.app.state.cfg)
    (stat,) = [v for k, v in s.items() if k[0] == "chat"]
    assert stat["peak_mb"] == 4321 and stat["verified_pct"] > 0 and stat["articles"] == len(rows)


def chat_memory(db, run_id):
    return {tuple(row) for row in db.conn.execute(
        "SELECT peak_mb, anon_mb FROM llm_calls WHERE run_id=? AND kind='extract'", (run_id,))}


def test_chat_memory_skips_runs_reusing_all_extract_replies(ex, monkeypatch):
    client, _, db = ex
    memory = Mock(return_value={"peak_mb": 4200, "anon_mb": 900})
    monkeypatch.setattr(perf, "memory", memory)
    first = run(client, ["extract", "verify"])  # cache replies without saving the diff
    assert memory.call_count == 2
    memory.reset_mock()
    second = run(client)
    assert second["stats"]["extracted"] > 0 and not chat_memory(db, second["id"])
    memory.assert_not_called()
    assert chat_memory(db, first["id"]) == {(4200, 900)}


async def test_chat_memory_survives_interruption_during_diff(ex, monkeypatch):
    client, _, db = ex
    memory = Mock(return_value={"peak_mb": 4200, "anon_mb": 900})
    monkeypatch.setattr(perf, "memory", memory)
    monkeypatch.setattr(facts_job, "do_diff", AsyncMock(side_effect=asyncio.CancelledError))
    runner = client.app.state.runner
    rid = await runner.start(stages=FACT_STAGES)
    with pytest.raises(asyncio.CancelledError):
        await runner.task
    assert repo.run_get(db.conn, rid)["status"] == "err"
    assert chat_memory(db, rid) == {(4200, 900)}
    memory.assert_called_once_with(client.app.state.cfg, "chat")


@pytest.mark.parametrize(("last", "expected"), [
    pytest.param({"peak_mb": 4800, "anon_mb": 1100}, (4800, 1100), id="higher"),
    pytest.param({"peak_mb": 3200, "anon_mb": 700}, (4200, 700), id="lower"),
    pytest.param(None, (4200, 900), id="stopped"),
])
def test_chat_memory_after_diff(ex, monkeypatch, last, expected):
    client, _, db = ex
    memory = Mock(return_value={"peak_mb": 4200, "anon_mb": 900})
    monkeypatch.setattr(perf, "memory", memory)
    check_saved = facts_job.check_saved

    async def finish_checks(*args, **kwargs):
        updated = await check_saved(*args, **kwargs)
        memory.return_value = last
        return updated

    monkeypatch.setattr(facts_job, "check_saved", finish_checks)
    r = run(client)
    assert r["status"] == "ok", lines(r)
    assert chat_memory(db, r["id"]) == {expected}
    assert memory.call_count == 2


@pytest.mark.parametrize("failure", ["read", "save"])
@pytest.mark.parametrize("which", [0, 1], ids=["extract", "end"])
def test_chat_memory_failure_keeps_run_result(ex, monkeypatch, failure, which):
    client, _, db = ex
    readings = [{"peak_mb": 4200, "anon_mb": 900}, {"peak_mb": 4800, "anon_mb": 1100}]
    if failure == "read":
        readings[which] = OSError("cannot read server memory")
    else:
        db.conn.execute(f"""CREATE TRIGGER fail_memory BEFORE UPDATE OF peak_mb ON llm_calls
                            WHEN NEW.peak_mb = {readings[which]['peak_mb']}
                            BEGIN SELECT RAISE(ABORT, 'cannot save server memory'); END""")
    monkeypatch.setattr(perf, "memory", Mock(side_effect=readings))
    r = run(client)
    assert r["status"] == "ok", lines(r)
    assert r["stats"]["extracted"] > 0 and "shared" in r["stats"]
    assert db.conn.execute("SELECT COUNT(*) FROM story_facts WHERE run_id=?", (r["id"],)).fetchone()[0] > 0
    assert chat_memory(db, r["id"]) == {(4800, 1100) if which == 0 else (4200, 900)}


def test_embedding_calls_record_the_file_batch_size_and_memory(cfg, pipeline_db, monkeypatch):
    monkeypatch.setattr(perf, "memory", lambda cfg, role: {"peak_mb": 321, "anon_mb": 123})
    llm = build(cfg, chat_transport=FakeLlama().transport(), embed_transport=FakeLlama(model="e5.gguf").transport())
    ids = [r[0] for r in pipeline_db.conn.execute("SELECT id FROM articles ORDER BY id LIMIT 5")]
    with pipeline_db.tx() as c:
        c.execute("DELETE FROM embeddings")
    st = asyncio.run(llm.embedder.ensure(pipeline_db, ids, run_id=None))
    assert st.embedded == len(ids)
    rows = pipeline_db.conn.execute("SELECT file, profile, items, ctx FROM llm_calls WHERE kind='embed' ORDER BY id DESC").fetchall()
    assert rows and sum(r["items"] for r in rows[: st.calls]) == len(ids) and rows[0]["file"] and rows[0]["ctx"] == cfg.embed.ctx
