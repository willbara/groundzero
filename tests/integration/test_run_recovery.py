"""The inbox can finish interrupted work with the feed writes and stage results already on disk."""
from __future__ import annotations

import asyncio
import sqlite3
from contextlib import closing
from datetime import timedelta
from types import SimpleNamespace

import pytest

from gz import repo, settings
from gz.db import Database
from gz.ingest import fetch, fulltext
from gz.llm import embed
from gz.models import Article, Feed, FeedCfg, Folder
from gz.pipeline import runner, scheduler
from gz.time import parse_iso, to_iso, utc_now


def add_feed(c, feed_id, folder, *, interval="inherit", paused=False):
    repo.upsert_feed(c, Feed(id=feed_id, folder=folder, name=feed_id, url=f"https://example.test/{feed_id}",
                            paused=paused, cfg=FeedCfg(interval=interval)))


def test_fetch_deadlines_honor_each_feed_override_and_backoff(empty_db):
    now = utc_now().replace(microsecond=0)
    settings = {"schedule": "Hourly", "folderRules": {"slow": {"schedule": "Every 3 hours"}}}
    with empty_db.tx() as c:
        for fid in ("base", "slow"):
            repo.upsert_folder(c, Folder(id=fid, name=fid))
        add_feed(c, "ordinary", "base")
        add_feed(c, "folder", "slow")
        add_feed(c, "override", "slow", interval="Every 30 min")
        add_feed(c, "paused", "base", paused=True)
        for fid in ("ordinary", "folder", "override"):
            repo.update_feed_fetch_state(c, fid, last_fetch_at=to_iso(now - timedelta(minutes=25)))
        assert fetch.next_fetch_at(c, settings, now) == now + timedelta(minutes=5)
        repo.update_feed_fetch_state(c, "override", next_try_at=to_iso(now + timedelta(minutes=40)))
        assert fetch.next_fetch_at(c, settings, now) == now + timedelta(minutes=35)
        repo.update_feed_fetch_state(c, "ordinary", next_try_at=to_iso(now + timedelta(hours=4)))
        assert fetch.next_fetch_at(c, settings, now) == now + timedelta(minutes=40)


@pytest.mark.asyncio
@pytest.mark.parametrize("interrupted", ["ingest", "quality", "embed", "cluster", "tally"])
async def test_restart_resumes_interrupted_collection(cfg, empty_db, tmp_path, monkeypatch, interrupted):
    with empty_db.tx() as c:
        repo.upsert_folder(c, Folder(id="f", name="F"))
        add_feed(c, "source", "f")
        older = repo.run_create(c, "fetch", None, None)
        repo.run_finish(c, older, "ok", {"fetched": 1})
        then = to_iso(utc_now() - timedelta(hours=1))
        c.execute("UPDATE runs SET finished_at=? WHERE id=?", (then, older))
        settings.save(c, {"provider": "off"})

    hit, hold = asyncio.Event(), asyncio.Event()
    calls = []
    finishing = False

    async def record_fetch(_fetcher, _client, jobs):
        calls.append("ingest")
        if interrupted == "ingest" and not finishing:
            hit.set()
            await hold.wait()
        return [
            fetch.FetchResult(feed_id=f.id, status=200, entries=[fetch.Entry(
                guid="story", url="https://example.test/post", title="Council votes on park hours",
                summary="The council voted on the park's hours.", content="", published=None, img=None)])
            for f, _, _ in jobs
        ]

    async def process(ctx):
        calls.append(ctx.stage)
        if ctx.stage == interrupted and not finishing:
            hit.set()
            await hold.wait()

    monkeypatch.setattr(fetch.Fetcher, "fetch_all", record_fetch)
    for stage in scheduler.FETCH_STAGES[1:]:
        monkeypatch.setitem(runner.STAGE_FUNCS, stage, process)
    prior = runner.Runner(empty_db, cfg)
    rid = await prior.start("fetch", scheduler.FETCH_STAGES)
    await asyncio.wait_for(hit.wait(), 2)
    # The copy has only what was durable when a process is killed. Graceful cancellation would run finally.
    copied = tmp_path / "restarted.db"
    with closing(sqlite3.connect(copied)) as dst:
        empty_db.conn.backup(dst)
    await prior.stop()

    finishing = True
    calls.clear()
    with closing(Database(copied)) as recovered:
        with recovered.tx() as c:
            assert repo.run_get(c, rid)["status"] == "running"
            assert repo.rank_run_times(c) == [then]
            before = utc_now()
            repo.mark_stale_runs(c)
            assert repo.run_get(c, rid)["status"] == "err"
            if interrupted != "ingest":
                assert repo.run_get(c, rid)["stats"]["fetched"] == 1
                times = repo.rank_run_times(c)
                assert len(times) == 2 and times[1] == then and parse_iso(times[0]) <= before
        nxt = runner.Runner(recovered, cfg)
        schedule = scheduler.Scheduler(nxt, lambda: settings.load(recovered.conn),
                                       lambda s, now: fetch.next_fetch_at(recovered.conn, s, now),
                                       resume=nxt.resume_pending)
        resumed = await schedule.tick()
        await asyncio.wait_for(nxt.task, 2)
        assert repo.run_get(recovered.conn, resumed)["status"] == "ok"
        assert repo.run_to_resume(recovered.conn) is None
        assert calls == scheduler.FETCH_STAGES[scheduler.FETCH_STAGES.index(interrupted):]
        assert recovered.conn.execute("SELECT COUNT(*) FROM articles").fetchone()[0] == 1
        assert recovered.conn.execute("SELECT COUNT(*) FROM feed_fetch_log").fetchone()[0] == 1


@pytest.mark.asyncio
async def test_shutdown_before_first_stage_closes_the_pending_run(cfg, empty_db):
    runs = runner.Runner(empty_db, cfg)
    rid = await runs.start("manual", ["tally"])
    await runs.stop()
    assert not runs.active and not runs._lock.locked()
    assert repo.run_get(empty_db.conn, rid)["status"] == "err"
    assert repo.run_to_resume(empty_db.conn) == (rid, "manual", ["tally"])


@pytest.mark.asyncio
async def test_waiter_cancellation_does_not_cancel_server_run(cfg, empty_db, monkeypatch):
    entered, finish = asyncio.Event(), asyncio.Event()

    async def tally(_ctx):
        entered.set()
        await finish.wait()

    monkeypatch.setitem(runner.STAGE_FUNCS, "tally", tally)
    runs = runner.Runner(empty_db, cfg)
    waiter = asyncio.create_task(runs.run("manual", ["tally"]))
    await asyncio.wait_for(entered.wait(), 2)
    rid = runs.active
    waiter.cancel()
    with pytest.raises(asyncio.CancelledError):
        await waiter
    assert repo.run_get(empty_db.conn, rid)["status"] == "running"
    finish.set()
    await asyncio.wait_for(runs.task, 2)
    assert repo.run_get(empty_db.conn, rid)["status"] == "ok"


@pytest.mark.asyncio
async def test_queued_manual_run_survives_an_interrupted_fetch(cfg, empty_db, monkeypatch):
    entered, finish = asyncio.Event(), asyncio.Event()
    calls = []

    async def tally(ctx):
        calls.append((ctx.trigger, ctx.force))
        entered.set()
        await finish.wait()

    monkeypatch.setitem(runner.STAGE_FUNCS, "tally", tally)
    before = runner.Runner(empty_db, cfg)
    await before.start("fetch", ["tally"])
    await asyncio.wait_for(entered.wait(), 2)
    assert before.queue_after_fetch(stages=["tally"], force=True)
    assert not before.queue_after_fetch(stages=["tally"])
    await before.stop()

    finish.set()
    after = runner.Runner(empty_db, cfg)
    for _ in range(2):
        assert await after.resume_pending() is not None
        await asyncio.wait_for(after.task, 2)
    assert await after.resume_pending() is None
    assert calls == [("fetch", False), ("fetch", False), ("manual", True)]


@pytest.mark.asyncio
@pytest.mark.parametrize("stages", [("extract", "verify", "diff"), ("diff",)])
async def test_fact_processing_resumes_with_the_original_requested_stages(cfg, empty_db, monkeypatch, stages):
    entered, finish = asyncio.Event(), asyncio.Event()
    calls = []

    async def process(ctx):
        calls.append(ctx.stage)
        if ctx.stage == "diff":
            entered.set()
            await finish.wait()

    for stage in stages:
        monkeypatch.setitem(runner.STAGE_FUNCS, stage, process)
    pending = runner.Runner(empty_db, cfg)
    rid = await pending.start("manual", list(stages))
    await asyncio.wait_for(entered.wait(), 2)
    await pending.stop()
    assert repo.run_to_resume(empty_db.conn) == (rid, "manual", list(stages))

    finish.set()
    calls.clear()
    assert await pending.resume_pending() is not None
    await asyncio.wait_for(pending.task, 2)
    assert calls == list(stages)


@pytest.mark.asyncio
async def test_quality_and_embedding_discard_results_for_a_superseded_snapshot(cfg, empty_db, monkeypatch):
    with empty_db.tx() as c:
        repo.upsert_folder(c, Folder(id="f", name="F"))
        add_feed(c, "source", "f")
        aid = repo.insert_article(c, Article(id=0, feed="source", title="Council meets",
                                             url="https://example.test/story", text="Feed summary", at=utc_now()))
        settings.save(c, {"headlineImages": False})

    async def outdated_page(*args):
        with empty_db.tx() as c:
            repo.update_article(c, aid, text="Downloaded by Refresh", text_quality="F", fulltext_at=to_iso(utc_now()))
        return fulltext.FullText(quality="F", text="Earlier download")

    async def no_icons(*args):
        pass

    monkeypatch.setattr(fulltext, "fetch_fulltext", outdated_page)
    monkeypatch.setattr(runner, "_source_icons", no_icons)
    rid = await runner.Runner(empty_db, cfg).run("fetch", ["quality"])
    assert repo.get_article(empty_db.conn, aid).text == "Downloaded by Refresh"
    assert repo.run_get(empty_db.conn, rid)["stats"]["fulltext_ok"] == 0

    class Model:
        async def embed(self, texts, model, *, expected_file=None):
            with empty_db.tx() as c:
                if repo.get_article(c, aid).text == "Downloaded by Refresh":
                    repo.update_article(c, aid, text="Newly edited article")
                    assert "Downloaded by Refresh" in texts[0]
            return [[1.0, 0.0]], SimpleNamespace(wall_ms=1, prompt_tokens=10)

    vectors = embed.Embedder(Model(), cfg.embed)
    assert (await vectors.ensure(empty_db, [aid])).embedded == 0
    assert (await vectors.ensure(empty_db, [aid])).embedded == 1
