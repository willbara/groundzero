"""Removing a source while the real chat model is reading it. The fake-model cases (test_feed_removal.py) remove it
between two calls; here the removal goes through the app while a call is still being answered.

Opt-in, with the chat and embed servers running: `uv run pytest -m llm tests/integration/test_feed_removal_llm.py`
(GZ_CHAT__URL points it at another chat server)."""
from __future__ import annotations

import threading
import time

import httpx
import pytest
from fastapi.testclient import TestClient
from test_feed_removal import assert_nothing_from, counts
from test_pipeline_extract import FACT_STAGES, lines

from gz.pipeline import facts_job
from gz.server import create_app

pytestmark = pytest.mark.llm


@pytest.fixture
def real(cfg, seeded_db):
    for what, url in (("chat", cfg.chat.url), ("embed", cfg.embed.url)):
        try:
            httpx.get(f"{url}/health", timeout=5).raise_for_status()
        except httpx.HTTPError:
            pytest.fail(f"no {what} server at {url}: start it with scripts/llama.sh start {what}")
    with seeded_db.tx() as c:  # the pipeline must produce the facts itself
        c.execute("DELETE FROM facts")
        c.execute("DELETE FROM meta WHERE key LIKE 'facts_flags:%'")
    with TestClient(create_app(cfg, seeded_db)) as client:
        yield client, seeded_db


def watch_first_call(mp) -> tuple[threading.Event, dict]:
    """Note the first story given to the model, say when that has begun, and time its end."""
    original, begun, seen = facts_job.extract_story, threading.Event(), {}

    async def watched(*a, **kw):
        first = not seen
        if first:
            seen.update(story=a[1].id, quoted=a[2][0].feed)
            begun.set()
        out = await original(*a, **kw)
        if first:
            seen["answered"] = time.monotonic()
        return out

    mp.setattr(facts_job, "extract_story", watched)
    return begun, seen


def remove(client, db, seen, whole_story: bool) -> dict:
    """Delete, through the app, one source whose article the model has in hand, or all of that story's sources."""
    sid = seen["story"]
    feeds = [r[0] for r in db.conn.execute(
        "SELECT DISTINCT a.feed_id FROM articles a JOIN story_articles sa ON sa.article_id=a.id "
        "WHERE sa.story_id=? ORDER BY a.feed_id", (sid,))]
    gone = {"story": sid, "feeds": feeds if whole_story else [seen["quoted"]]}
    time.sleep(0.3)  # let the request reach the model
    for f in gone["feeds"]:
        r = client.delete(f"/api/feeds/{f}")
        assert r.status_code == 200, r.text
    gone["removed"] = time.monotonic()
    return gone


def wait_for_run(client, run_id: int, timeout_s: float = 900) -> dict:
    end = time.monotonic() + timeout_s
    while time.monotonic() < end:
        r = client.get(f"/api/runs/{run_id}").json()
        if r["status"] != "running":
            return r
        time.sleep(0.5)
    raise AssertionError(f"run {run_id} did not finish")


@pytest.mark.parametrize("whole_story", [False, True], ids=["story goes on", "story goes"])
def test_removing_a_source_while_the_model_reads_it(real, whole_story):
    client, db = real
    with pytest.MonkeyPatch.context() as mp:
        begun, seen = watch_first_call(mp)
        started = client.post("/api/runs", json={"stages": FACT_STAGES, "force": True})
        assert started.status_code in (200, 202), started.text
        assert begun.wait(120)
        gone = remove(client, db, seen, whole_story)
        r = wait_for_run(client, started.json()["id"])
    assert gone["removed"] < seen["answered"], "the model had already answered: this tested nothing"
    assert r["status"] == "ok", lines(r)
    assert any("source was removed" in line for line in lines(r)), lines(r)
    assert counts(db.conn, "SELECT COUNT(*) FROM story_facts") > 0
    assert_nothing_from(db.conn, gone, whole_story)
    again = client.post("/api/runs", json={"stages": FACT_STAGES, "force": True, "wait": True}).json()
    assert again["status"] == "ok", lines(again)
    assert not any("source was removed" in line for line in lines(again))


@pytest.mark.parametrize("whole_story", [False, True], ids=["story goes on", "story goes"])
def test_removing_a_source_during_extract_now_with_the_model(real, whole_story):
    client, db = real
    stories = client.get("/api/derived").json()["stories"]
    sid = next(k for k, v in stories.items() if v["indep"] >= 2 and v["tier"] == "A")
    answer = {}
    with pytest.MonkeyPatch.context() as mp:
        begun, seen = watch_first_call(mp)
        asking = threading.Thread(target=lambda: answer.update(r=client.post(f"/api/stories/{sid}/extract")))
        asking.start()
        assert begun.wait(120)
        gone = remove(client, db, seen, whole_story)
        asking.join(900)
    assert gone["removed"] < seen["answered"], "the model had already answered: this tested nothing"
    assert answer["r"].status_code == 409 and "source was removed" in answer["r"].json()["detail"], answer["r"].text
    assert_nothing_from(db.conn, gone, whole_story)
