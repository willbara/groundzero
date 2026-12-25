"""The group check in a run (fake model servers): a match is asked about, its verdict saved with the result, and
only then shown. A result saved without a verdict is checked by the next run; one whose check fails shows no match."""
from __future__ import annotations

import json

from fakellama import FakeLlama
from fastapi.testclient import TestClient
from llmfix import router
from test_pipeline_extract import lines, run

from gz.llm.services import build
from gz.pipeline import groupcheck
from gz.server import create_app

SAID = "The dam broke on Sunday."


def checks(chat) -> int:
    """The questions asked about the match. The summary's repeat check asks the same question about its own sentences."""
    return sum(1 for k, b in chat.calls if k == "chat" and b["messages"][0]["content"] == groupcheck.PROMPT
               and all(SAID in ln for ln in b["messages"][1]["content"].splitlines()))


def page_story(client) -> str:
    (story,) = [p for p in client.get("/api/digest.html").text.split("<h2>") if SAID in p]
    return story


def test_a_match_is_shown_only_once_the_group_check_approves_it(cfg, pipeline_db):
    db = pipeline_db
    with db.tx() as c:
        c.execute("DELETE FROM facts")
    chat, emb = FakeLlama(model="qwen-test-1.7b.gguf"), FakeLlama(model="e5.gguf")
    base = router()
    chat.chat_router = base
    app = create_app(cfg, db, llm=build(cfg, chat_transport=chat.transport(), embed_transport=emb.transport()))
    with TestClient(app) as client:
        assert run(client)["status"] == "ok"
        # a story the run read from two outlets: give both articles one sentence, which the model reports from each
        sid, pair = next((s, ids) for s, ids in (
            (s, [r[0] for r in db.conn.execute(
                "SELECT MIN(l.article_id) FROM llm_calls l JOIN articles a ON a.id=l.article_id WHERE l.story_id=? "
                "GROUP BY a.feed_id ORDER BY 1", (s,))])
            for (s,) in db.conn.execute("SELECT story_id FROM story_facts ORDER BY story_id")) if len(ids) >= 2)
        pair = pair[:2]
        with db.tx() as c:
            for a in pair:
                c.execute("UPDATE articles SET text=? || char(10) || text WHERE id=?", (SAID, a))
            c.execute("DELETE FROM story_facts WHERE story_id=?", (sid,))
        item = {"kind": "fact", "text": "the dam broke.", "quote": SAID.rstrip("."), "who": "", "label": "", "value": ""}
        chat.chat_router = router({a: [item] for a in pair})
        before = checks(chat)
        r = run(client)
        assert r["status"] == "ok", lines(r)
        assert checks(chat) - before == 2  # forward, then reversed
        assert any("group check · 1 match" in ln and "1 shown" in ln for ln in lines(r)), lines(r)
        saved = json.loads(db.conn.execute("SELECT facts FROM story_facts WHERE story_id=?", (sid,)).fetchone()[0])
        (verdict,) = saved["group_check"]["groups"].values()
        assert saved["group_check"]["v"] == groupcheck.VERSION and len(verdict["kept"]) == 2
        assert [a["fact"] for a in verdict["asks"]] == ["(test)", "(test)"]
        assert "Matched across outlets" in page_story(client)

        # a result saved before the check existed: the next run checks it, though nothing is new to read
        with db.tx() as c:
            c.execute("UPDATE story_facts SET facts=json_remove(facts, '$.group_check') WHERE story_id=?", (sid,))
        assert "Matched across outlets" not in page_story(client)
        before = checks(chat)
        r = run(client)
        assert r["stats"]["extracted"] == 0 and checks(chat) - before == 2, lines(r)
        assert "Matched across outlets" in page_story(client)
        before = checks(chat)
        assert checks(chat) == before and run(client)["status"] == "ok" and checks(chat) == before  # asked once

        # the check's calls fail: the match is not shown, and the run says so
        with db.tx() as c:
            c.execute("UPDATE story_facts SET facts=json_remove(facts, '$.group_check') WHERE story_id=?", (sid,))

        def broken(body: dict) -> str:
            return "not json" if body["messages"][0]["content"] == groupcheck.PROMPT else base(body)
        chat.chat_router = broken
        r = run(client)
        assert any("failed, not shown" in ln for ln in lines(r)), lines(r)
        assert "Matched across outlets" not in page_story(client)
        story = page_story(client)
        assert story.count(SAID) == 2  # both outlets' lines are still there, each on its own
