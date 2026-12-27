"""Phase 5 acceptance with a fake llama-server: embed → cluster → tally."""
from __future__ import annotations

from datetime import UTC, datetime

import pytest
import respx
from fakellama import FakeLlama
from fastapi.testclient import TestClient
from feedfix import fake_resolver, seed_feeds
from test_ingest import FeedServer

from gz import repo
from gz.llm.services import build
from gz.pipeline import runner
from gz.server import create_app

STAGES = ["ingest", "embed", "cluster", "tally"]


@pytest.fixture
def pipe(cfg, empty_db, monkeypatch):
    # the test feeds carry fixed dates, so as days pass they would fall outside the grouping window
    monkeypatch.setattr(runner, "_window_start", lambda ctx: datetime(2000, 1, 1, tzinfo=UTC))
    seed_feeds(empty_db)
    srv, chat, emb = FeedServer(), FakeLlama(), FakeLlama(model="multilingual-e5-small-q8.gguf")
    with respx.mock(assert_all_called=False) as mock:
        mock.get(url__regex=r"https://feeds\.example\.test/.*").mock(side_effect=srv.handler)
        app = create_app(cfg, empty_db, resolver=fake_resolver,
                         llm=build(cfg, chat_transport=chat.transport(), embed_transport=emb.transport()))
        with TestClient(app) as client:
            # perFolder: a page loaded before the setting went still sends it; the save must work and folders stay apart
            assert client.put("/api/settings", json={"sim": 0.5, "perFolder": False}).status_code == 200
            yield client, emb, empty_db


def run(client, stages=STAGES):
    r = client.post("/api/runs", json={"stages": stages, "force": True, "wait": True})
    assert r.status_code == 200, r.text
    return r.json()


def test_cluster_pipeline_and_cached_embeddings(pipe):
    client, emb, db = pipe
    r1 = run(client)
    assert r1["status"] == "ok", [ln["html"] for ln in r1["log"]]
    n = db.conn.execute("SELECT COUNT(*) FROM articles").fetchone()[0]
    assert r1["stats"]["embedded"] == n and emb.count("embed") == r1["stats"]["embed_calls"] > 0
    assert db.conn.execute("SELECT COUNT(*) FROM story_articles").fetchone()[0] == n
    assert r1["stats"]["joined"] > 0, "related headlines should cluster at sim 0.5 with the hashed embedder"
    # stories never cross folders (two of the three feeds are News, one is Tech)
    mixed = db.conn.execute("""SELECT sa.story_id FROM story_articles sa JOIN articles a ON a.id=sa.article_id
        JOIN feeds f ON f.id=a.feed_id GROUP BY sa.story_id HAVING COUNT(DISTINCT f.folder_id) > 1""").fetchall()
    assert mixed == []
    # tiers and lead headlines are persisted by the tally stage
    assert db.conn.execute("SELECT COUNT(*) FROM stories WHERE lead_article_id IS NULL").fetchone()[0] == 0
    before = dict(db.conn.execute("SELECT article_id, story_id FROM story_articles").fetchall())
    calls = emb.count("embed")
    r2 = run(client)
    assert r2["stats"]["embedded"] == 0 and emb.count("embed") == calls, "second run must make zero embed calls"
    assert dict(db.conn.execute("SELECT article_id, story_id FROM story_articles").fetchall()) == before
    assert any("rest cached" in ln["html"] for ln in r2["log"])


def test_a_grouping_model_that_cannot_start_leaves_grouping_to_the_main_one(pipe, cfg, tmp_path):
    client, _, db = pipe
    assert client.get("/api/state").json()["groupingModel"] is False
    cfg.grouping.dir = str(tmp_path / "no-such-model")
    assert client.get("/api/state").json()["groupingModel"] is True
    r = run(client)
    lines = [ln["html"] for ln in r["log"]]
    assert r["status"] == "warn" and any("Grouping model unavailable" in ln for ln in lines), lines
    assert r["stats"]["joined"] > 0 and any(ln.startswith("cluster ") and "threshold" in ln for ln in lines)
    assert db.conn.execute("SELECT COUNT(*) FROM articles WHERE waiting=1").fetchone()[0] == 0
    sid = db.conn.execute("SELECT story_id FROM story_articles WHERE sim IS NOT NULL LIMIT 1").fetchone()[0]
    rule = client.get(f"/api/stories/{sid}/grouping").json()["rule"]
    assert rule["method"] == "similarity" and rule["join_score"] == .5


def test_embed_server_down_leaves_headlines_waiting_and_still_tallies(pipe):
    client, emb, db = pipe
    emb.up = False
    r = run(client)
    assert r["status"] == "warn"
    lines = [ln["html"] for ln in r["log"]]
    assert any("Embedding unavailable" in ln and "unreachable" in ln for ln in lines), lines
    assert not any(ln.startswith("cluster ") for ln in lines)
    assert any("syndication:" in ln and "tally" in ln for ln in lines), lines
    newest = repo.list_articles(db.conn)[-1]
    assert any(a["id"] == newest.id and a["s"] is None for a in
               client.get("/api/state", params={"asof": newest.at.isoformat()}).json()["articles"])
    assert client.get("/api/healthz").json() == {"ok": True}
    emb.up = True
    assert run(client)["status"] == "ok"


def test_wrong_embedding_model_never_populates_the_selected_cache(pipe):
    client, emb, db = pipe
    state = client.app.state
    state.llm.embedder.expected_file = "selected-file.gguf"
    r = run(client)
    assert r["status"] == "warn" and any("not selected-file.gguf: restart it" in ln["html"] for ln in r["log"])
    assert not db.conn.execute("SELECT 1 FROM embeddings").fetchone()
    emb.model = "selected-file.gguf"
    assert run(client)["status"] == "ok"
    assert db.conn.execute("SELECT 1 FROM embeddings").fetchone()


def test_llm_status(pipe):
    client, emb, _ = pipe
    s = client.get("/api/llm/status").json()
    assert s["chat"]["state"] == "ok" and s["embed"]["model"] == "multilingual-e5-small-q8"
    emb.up = False
    assert client.get("/api/llm/status").json()["embed"]["state"] == "down"
