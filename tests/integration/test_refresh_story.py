"""The reader's Refresh ("has this story moved?", pipeline/refresh.py): pages downloaded again, the story read again
only when something changed, and followed from then on. Recorded pages (respx), fake model servers."""
from __future__ import annotations

import respx
from fakellama import FakeLlama
from fastapi.testclient import TestClient
from feedfix import fake_resolver
from llmfix import router

from gz import repo
from gz.llm.services import build
from gz.server import create_app

EXTRA = " ".join(f"Officials added a further detail, number {i}, about what happens next in the case." for i in range(20))


def page(text: str) -> str:
    paras = "".join(f"<p>{p}</p>" for p in [*text.split("\n\n"), EXTRA])
    return f"<html><head><title>x</title></head><body><article>{paras}</article></body></html>"


def test_refresh_reads_a_story_again_only_when_it_changed(cfg, pipeline_db):
    chat, emb = FakeLlama(model="qwen-test-1.7b.gguf"), FakeLlama(model="e5.gguf")
    chat.chat_router = router()
    llm = build(cfg, chat_transport=chat.transport(), embed_transport=emb.transport())
    with TestClient(create_app(cfg, pipeline_db, llm=llm, resolver=fake_resolver)) as client:
        stories = client.get("/api/derived").json()["stories"]
        sid = next(k for k, v in stories.items() if v["indep"] >= 2 and v["tier"] == "A")
        assert client.post(f"/api/stories/{sid}/extract").status_code == 200
        c = pipeline_db.conn
        arts = c.execute("SELECT a.id, a.url, a.text FROM articles a JOIN story_articles s ON s.article_id = a.id "
                         "JOIN feeds f ON f.id = a.feed_id WHERE s.story_id = ? AND f.video = 0 ORDER BY a.id",
                         (sid,)).fetchall()
        target = arts[0]
        sent: list[str] = []
        with respx.mock(assert_all_called=False) as mock:
            for a in arts:
                mock.get(a["url"]).mock(side_effect=lambda req, a=a: (sent.append(a["url"]), respx.MockResponse(
                    200, html=page(a["text"])) if a["id"] == target["id"] else respx.MockResponse(404))[1])
            first = client.post(f"/api/stories/{sid}/refresh")
            assert first.status_code == 200, first.text
            r = first.json()["refresh"]
            assert r["tried"] == len(sent) > 0 and r["changed"] == 1 and r["failed"] == len(sent) - 1 and r["read"]
            assert EXTRA[:40] in c.execute("SELECT text FROM articles WHERE id=?", (target["id"],)).fetchone()[0]
            assert sid in repo.followed(c)
            # the same pages again: nothing changed, so the model is not asked
            asked = chat.count("chat")
            r2 = client.post(f"/api/stories/{sid}/refresh").json()["refresh"]
            assert r2["changed"] == 0 and not r2["read"] and chat.count("chat") == asked
            # nothing changed, but the story was checked: the reader's "Updated" moves to now
            from gz.time import parse_iso, utc_now
            updated = parse_iso(client.get("/api/derived").json()["stories"][sid]["updated"])
            assert abs((utc_now() - updated).total_seconds()) < 60
        # a page that fails never takes away full text it gave before
        with respx.mock(assert_all_called=False) as mock:
            for a in arts:
                mock.get(a["url"]).respond(503)
            r3 = client.post(f"/api/stories/{sid}/refresh").json()["refresh"]
        assert r3["failed"] == r3["tried"] and not r3["read"]
        assert EXTRA[:40] in c.execute("SELECT text FROM articles WHERE id=?", (target["id"],)).fetchone()[0]


def test_refresh_writes_the_summary_a_story_has_none_of_without_reading_it_again(cfg, pipeline_db):
    # the live case (s15408): a story read, its summary left out; Refresh is the only button it has
    chat, emb = FakeLlama(model="qwen-test-1.7b.gguf"), FakeLlama(model="e5.gguf")
    chat.chat_router = router()
    llm = build(cfg, chat_transport=chat.transport(), embed_transport=emb.transport())
    with TestClient(create_app(cfg, pipeline_db, llm=llm, resolver=fake_resolver)) as client:
        c = pipeline_db.conn
        for sid, v in client.get("/api/derived").json()["stories"].items():  # the first that gets one when read
            if v["indep"] >= 2 and client.post(f"/api/stories/{sid}/extract").status_code == 200:
                facts, made = repo.story_facts_raw(c, [sid])[sid]
                if facts["summary"].get("lines"):
                    break
        else:
            raise AssertionError("no fixture story gets a summary when it is read")
        with pipeline_db.tx() as t:
            repo.update_story_facts(t, sid, {**facts, "summary": {"v": "sum1", "form": "picked", "lines": [],
                                                                  "fail": "fewer than 2 outlets"}}, made)
            t.execute("DELETE FROM model_outputs WHERE data LIKE '{\"summary\"%'")  # as if it were never asked
        with respx.mock(assert_all_called=False) as mock:
            mock.route().respond(404)  # no page changed
            r = client.post(f"/api/stories/{sid}/refresh").json()["refresh"]
            assert r["changed"] == 0 and not r["read"] and r["summary"]
            again = client.post(f"/api/stories/{sid}/refresh").json()["refresh"]
        assert repo.story_facts_raw(c, [sid])[sid][0]["summary"]["lines"]
        assert repo.story_facts_raw(c, [sid])[sid][1] == made  # saved in place, not read again
        assert not again["summary"]  # the same lines asked again are not asked of the model


def test_refresh_with_the_model_off_only_downloads(cfg, pipeline_db):
    with TestClient(create_app(cfg, pipeline_db, resolver=fake_resolver)) as client:
        sid = next(k for k, v in client.get("/api/derived").json()["stories"].items() if v["indep"] >= 2)
        client.put("/api/settings", json={"provider": "off"})
        with respx.mock(assert_all_called=False) as mock:
            mock.route().respond(404)
            r = client.post(f"/api/stories/{sid}/refresh").json()["refresh"]
        assert r["read"] is False and r["changed"] == 0
