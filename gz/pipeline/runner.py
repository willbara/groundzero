"""Pipeline runs: one at a time, each stage logging to run_log (and the live event stream).

Stages (the Pipeline view's cards): ingest → quality → embed → cluster → tally → extract → verify → diff → render.
A run executes a chosen subset in this order. Stage functions are registered in STAGE_FUNCS; a stage
that raises is logged and the run continues where that is safe (see FAILURE_POLICY).
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
import traceback
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from .. import repo
from .. import settings as user_settings
from ..config import Config
from ..db import Database
from ..ingest import fetch as ingest_fetch
from ..ingest import fulltext
from ..ingest.ssrf import Guard, Resolver
from ..time import parse_iso, utc_now
from .text import esc

log = logging.getLogger("gz.runner")

STAGES = ["ingest", "quality", "embed", "cluster", "tally", "extract", "verify", "diff", "render"]
# What a failure in a stage means for the rest of the run:
#   abort  later stages depend on it; the run ends with status err
#   warn   later stages can still run on what is there; the run ends with status warn
FAILURE_POLICY = {"ingest": "warn", "quality": "warn", "embed": "abort", "cluster": "abort", "tally": "abort",
                  "extract": "warn", "verify": "abort", "diff": "warn", "render": "warn"}


class Busy(RuntimeError):
    pass


@dataclass
class RunContext:
    run_id: int
    db: Database
    cfg: Config
    settings: dict
    guard: Guard
    now: datetime
    force: bool = False
    emit: Callable[[str, dict], None] | None = None
    stage: str = ""
    status: str = "ok"
    stats: dict[str, Any] = field(default_factory=dict)
    new_articles: list[int] = field(default_factory=list)
    revised: list[int] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    services: dict[str, Any] = field(default_factory=dict)

    def log(self, html: str, level: str = "info") -> None:
        with self.db.tx() as c:
            line = repo.run_log(c, self.run_id, self.stage, html, level)
        if level == "warn" and self.status == "ok":
            self.status = "warn"
        if self.emit:
            self.emit("run.log", line)

    def progress(self, frac: float) -> None:
        if self.emit:
            self.emit("run.stage", {"run_id": self.run_id, "stage": self.stage, "index": STAGES.index(self.stage),
                                    "progress": round(max(0.0, min(1.0, frac)), 3)})


StageFn = Callable[[RunContext], Awaitable[None]]
STAGE_FUNCS: dict[str, StageFn] = {}


def stage(name: str):
    def deco(fn: StageFn) -> StageFn:
        STAGE_FUNCS[name] = fn
        return fn
    return deco


# ── ingest ───────────────────────────────────────────────────────────────────

@stage("ingest")
async def stage_ingest(ctx: RunContext) -> None:
    c = ctx.db.conn
    feeds = repo.list_feeds(c)
    default_interval = ingest_fetch.INTERVALS.get(ctx.settings.get("schedule", "Hourly"), 60)
    jobs, skipped = [], {}
    for f in feeds:
        row = repo.feed_row(c, f.id)
        why = "paused" if f.paused else (None if ctx.force else ingest_fetch.due(row, f, ctx.now, default_interval))
        if why:
            skipped[f.id] = why
            continue
        jobs.append((f, row["etag"], row["last_modified"]))
    ctx.log(f"fetch {len(jobs)} of {len(feeds)} feeds · built-in fetcher"
            + (f" · {len(skipped)} skipped ({', '.join(sorted(set(skipped.values())))})" if skipped else ""))
    ic = ctx.cfg.ingest
    fetcher = ingest_fetch.Fetcher(ctx.guard, ic.user_agent, ic.timeout_s, ic.per_host_concurrency, ic.total_concurrency)
    async with ctx.guard.client() as client:
        results = await fetcher.fetch_all(client, jobs)
    ctx.progress(0.7)
    by_id = {f.id: f for f in feeds}
    n304 = n_err = 0
    with ctx.db.tx() as t:
        for res in results:
            f = by_id[res.feed_id]
            st = ingest_fetch.store_result(t, f, res, ctx.now)
            ctx.new_articles += st.new
            ctx.revised += st.revised
            if res.error:
                n_err += 1
            elif res.not_modified:
                n304 += 1
    for res in results:
        if res.error:
            ctx.log(f'<span class="e">error</span> {esc(by_id[res.feed_id].name)}: {esc(res.error)}', "warn")
    stale = [f for f in repo.list_feeds(c) if f.health == "warn" and f.id in {r.feed_id for r in results}]
    for f in stale:
        ctx.log(f'<span class="w">stale</span> {esc(f.name)}')
    ctx.log(f"conditional GET: {n304} of {len(results)} feeds answered 304 Not Modified")
    ctx.log(f'<span class="ok">{len(ctx.new_articles)} new {"article" if len(ctx.new_articles) == 1 else "articles"}</span>'
            + (f" · {len(ctx.revised)} edited" if ctx.revised else ""))
    ctx.stats.update(fetched=len(results), not_modified=n304, errors=n_err, new=len(ctx.new_articles),
                     revised=len(ctx.revised))
    if ctx.emit:
        for aid in ctx.new_articles:
            ctx.emit("article.new", {"id": aid})
        for aid in ctx.revised:
            ctx.emit("article.edited", {"id": aid})


# ── quality (full text) ─────────────────────────────────────────────────────

@stage("quality")
async def stage_quality(ctx: RunContext) -> None:
    c = ctx.db.conn
    ic = ctx.cfg.ingest
    feeds = {f.id: f for f in repo.list_feeds(c)}
    global_off = ctx.settings.get("fulltext") == "feed"
    rows = c.execute("SELECT id, feed_id, url, text, summary FROM articles WHERE fulltext_at IS NULL "
                     "ORDER BY first_seen_at DESC, id DESC LIMIT 500").fetchall()
    todo, coverage_only = [], 0
    for r in rows:
        f = feeds.get(r["feed_id"])
        if f is None:
            continue
        if f.video or f.cfg.paywall == "yes":
            coverage_only += 1
            continue
        if global_off or f.cfg.ft == "feed":
            continue
        todo.append((r, f))
    todo = todo[: ic.fulltext_max_per_run]
    limiter = fulltext.HostRateLimit(ic.fulltext_rate_per_host_s)
    ctx.log(f"full text: {len(todo)} pages to fetch · {coverage_only} coverage-only (paywalled or video)")
    done = 0

    async def one(r, f):
        nonlocal done
        ua = ingest_fetch.user_agent(f, ic.user_agent)
        res = await fulltext.fetch_fulltext(client, limiter, r["url"], "selector" if f.cfg.ft == "selector" else "reader",
                                            f.cfg.sel, ua, ic.timeout_s)
        done += 1
        ctx.progress(done / max(1, len(todo)))
        return r, f, res

    async with ctx.guard.client() as client:
        results = await asyncio.gather(*(one(r, f) for r, f in todo))
    paywalled: set[str] = set()
    with ctx.db.tx() as t:
        for r, f, res in results:
            cols: dict[str, Any] = {"fulltext_at": ctx.now.strftime("%Y-%m-%dT%H:%M:%SZ"), "fulltext_note": res.note}
            if res.quality == "F":
                cols.update(text=res.text, text_quality="F")
            if res.paywall and f.cfg.paywall == "auto":
                paywalled.add(f.id)
            repo.update_article(t, r["id"], **cols)
        if paywalled:
            hint = set(json.loads(repo.meta_get(t, "paywall_hint") or "[]")) | paywalled
            repo.meta_set(t, "paywall_hint", json.dumps(sorted(hint)))
    q = repo.article_text_counts(c)
    nf = sum(1 for *_, res in results if res.quality == "F")
    ctx.log(f"text_quality: {q.get('F', 0)} full · {q.get('P', 0)} partial · {q.get('T', 0)} teaser"
            f" · {nf} of {len(results)} pages gave full text · {len(json.loads(repo.meta_get(c, 'paywall_hint') or '[]'))} feeds paywalled")
    ctx.stats.update(fulltext_tried=len(results), fulltext_ok=nf)


# ── cluster (placeholder until phase 5: every new article starts its own story) ─

@stage("cluster")
async def stage_cluster_singletons(ctx: RunContext) -> None:
    with ctx.db.tx() as c:
        n = assign_singletons(c)
    ctx.log(f"cluster: embeddings not wired yet · {n} new single-article stories")


def assign_singletons(c) -> int:
    rows = c.execute("SELECT a.id, a.published_at, f.folder_id FROM articles a JOIN feeds f ON f.id=a.feed_id "
                     "LEFT JOIN story_articles sa ON sa.article_id=a.id WHERE sa.story_id IS NULL "
                     "ORDER BY a.published_at, a.id").fetchall()
    for r in rows:
        sid = f"x{r['id']}"
        at = parse_iso(r["published_at"])
        repo.create_story(c, sid, r["folder_id"], at)
        repo.add_to_story(c, sid, r["id"], at)
    return len(rows)


# ── the run ─────────────────────────────────────────────────────────────────

class Runner:
    def __init__(self, db: Database, cfg: Config, resolver: Resolver | None = None,
                 emit: Callable[[str, dict], None] | None = None, services: dict | None = None):
        self.db, self.cfg, self.resolver, self.emit = db, cfg, resolver, emit
        self.services = services or {}
        self._lock = asyncio.Lock()
        self.active: int | None = None
        self.task: asyncio.Task | None = None

    def guard(self) -> Guard:
        return Guard(self.cfg.ingest.allow_private_cidrs, self.resolver)

    async def start(self, trigger: str = "manual", stages: list[str] | None = None, force: bool = False) -> int:
        """Create the run row and launch it in the background. Raises Busy if one is active."""
        if self._lock.locked():
            raise Busy(f"run #{self.active} is active")
        await self._lock.acquire()
        try:
            run_id = self._create(trigger)
        except BaseException:
            self._lock.release()
            raise
        self.active = run_id
        self.task = asyncio.create_task(self._run(run_id, stages, force))
        return run_id

    async def run(self, trigger: str = "manual", stages: list[str] | None = None, force: bool = False) -> int:
        run_id = await self.start(trigger, stages, force)
        await self.task
        return run_id

    def _create(self, trigger: str) -> int:
        with self.db.tx() as c:
            return repo.run_create(c, trigger, self.services.get("model_name"), self.services.get("prompt_version"))

    async def _run(self, run_id: int, stages: list[str] | None, force: bool) -> None:
        t0 = time.perf_counter()
        wanted = [s for s in STAGES if s in (stages or STAGES)]
        s = user_settings.load(self.db.conn)
        ctx = RunContext(run_id=run_id, db=self.db, cfg=self.cfg, settings=s, guard=self.guard(), now=utc_now(),
                         force=force, emit=self.emit, services=self.services)
        try:
            ctx.stage = wanted[0] if wanted else "ingest"
            ctx.log(f'<span class="k">run #{run_id}</span> started · stages {", ".join(wanted)}')
            for name in wanted:
                ctx.stage = name
                ctx.progress(0)
                fn = STAGE_FUNCS.get(name)
                if fn is None:
                    ctx.log(f"{name}: not implemented yet · skipped")
                    continue
                try:
                    await fn(ctx)
                except Exception as e:  # noqa: BLE001 - per-stage failure policy below
                    log.exception("stage %s failed", name)
                    policy = FAILURE_POLICY.get(name, "abort")
                    ctx.log(f'<span class="e">{esc(name)} failed</span>: {esc(type(e).__name__)}: {esc(str(e)[:300])}',
                            "err")
                    ctx.warnings.append(f"{name}: {e}")
                    if policy == "abort":
                        ctx.status = "err"
                        break
                    ctx.status = "warn"
                ctx.progress(1)
            took = time.perf_counter() - t0
            ctx.stats["took_s"] = round(took, 1)
            ctx.stage = wanted[-1] if wanted else "render"
            done_cls = "ok" if ctx.status == "ok" else ("w" if ctx.status == "warn" else "e")
            ctx.log(f'<span class="{done_cls}">run #{run_id} finished</span> · {took:.1f}s · status {ctx.status}')
        except Exception as e:  # noqa: BLE001
            ctx.status = "err"
            ctx.stats["error"] = f"{type(e).__name__}: {e}"
            log.error("run %s crashed: %s", run_id, traceback.format_exc())
        finally:
            with self.db.tx() as c:
                repo.run_finish(c, run_id, ctx.status, ctx.stats)
            self.active = None
            self._lock.release()
            if self.emit:
                self.emit("run.done", {"run_id": run_id, "status": ctx.status, "stats": ctx.stats})
