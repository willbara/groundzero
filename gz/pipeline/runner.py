"""Pipeline runs: one at a time, each stage logging to run_log (and the live event stream).

Stages (the Pipeline view's cards): ingest → quality → embed → cluster → tally → extract → verify → diff.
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
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from .. import memory, repo
from .. import settings as user_settings
from ..config import Config
from ..db import Database
from ..ingest import fetch as ingest_fetch
from ..ingest import files, fulltext, icons, images
from ..ingest.ssrf import Guard, Resolver
from ..llm import embed, grouping, prompts
from ..llm.api import ApiChat
from ..llm.client import LLMError
from ..llm.services import using
from ..time import to_iso, utc_now
from . import cluster, extract, facts_job, pairs, trial
from .digest import Settings as DigestSettings
from .digest import derive
from .text import esc

log = logging.getLogger("gz.runner")

STAGES = ["ingest", "quality", "embed", "cluster", "tally", "extract", "verify", "diff"]
FACT_STAGES = {"extract", "verify", "diff"}
QUEUED_RUN = "queued_manual_run"
# What a failure in a stage means for the rest of the run:
#   abort  later stages depend on it; the run ends with status err
#   warn   later stages can still run on what is there; the run ends with status warn
FAILURE_POLICY = {"ingest": "warn", "quality": "warn", "embed": "abort", "cluster": "abort", "tally": "abort",
                  "extract": "warn", "verify": "abort", "diff": "warn"}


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
    trigger: str = "manual"   # "fetch" for a scheduled fetch (the cheap stages only), else a whole run
    wanted: list[str] = field(default_factory=list)  # the stages this run goes through

    def log(self, html: str, level: str = "info") -> None:
        with self.db.tx() as c:
            line = repo.run_log(c, self.run_id, self.stage, html, level)
        if level == "warn":
            self.warnings.extend(repo.run_warnings([html]))
            if self.status == "ok":
                self.status = "warn"
        if self.emit:
            self.emit("run.log", line)

    def progress(self, frac: float) -> None:
        if self.emit:
            self.emit("run.stage", {"run_id": self.run_id, "stage": self.stage, "index": STAGES.index(self.stage),
                                    "progress": round(max(0.0, min(1.0, frac)), 3), "trigger": self.trigger,
                                    "wanted": self.wanted})

    def after_stage(self, **values: Any) -> dict:
        pending = self.stats.get("_pending", self.wanted)
        if pending:
            if pending[0] not in FACT_STAGES and pending[0] == self.stage:
                pending = pending[1:]
            elif pending[0] in FACT_STAGES and self.stage == pending[-1]:
                # Extract and Verify share in-memory jobs with Diff. Replay the requested stages from saved
                # model replies if the whole set hasn't finished.
                pending = []
        return {**self.stats, **values, "_pending": pending, "_checkpoint_at": to_iso(utc_now())}


StageFn = Callable[[RunContext], Awaitable[None]]
STAGE_FUNCS: dict[str, StageFn] = {}


def stage(name: str):
    def deco(fn: StageFn) -> StageFn:
        STAGE_FUNCS[name] = fn
        return fn
    return deco


async def _in_thread(fn, *args):
    """A worker thread keeps running after cancellation. Wait for its writes before releasing the run slot."""
    task = asyncio.create_task(asyncio.to_thread(fn, *args))
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        await asyncio.gather(task, return_exceptions=True)
        raise


# ── ingest ───────────────────────────────────────────────────────────────────

@stage("ingest")
async def stage_ingest(ctx: RunContext) -> None:
    c = ctx.db.conn
    feeds = list(repo.feeds_with_fetch_state(c))
    jobs, skipped = [], {}
    for f, row in feeds:
        interval = ingest_fetch.feed_interval(f, ctx.settings)
        why = "paused" if f.paused else (None if ctx.force else ingest_fetch.due(row, ctx.now, interval))
        if why:
            skipped[f.id] = why
            continue
        jobs.append((f, row["etag"], row["last_modified"]))
    ctx.log(f"fetch {len(jobs)} of {len(feeds)} feeds · built-in fetcher"
            + (f" · {len(skipped)} skipped ({', '.join(sorted(set(skipped.values())))})" if skipped else ""))
    ic = user_settings.ingest_cfg(ctx.cfg.ingest, ctx.settings)
    fetcher = ingest_fetch.Fetcher(ctx.guard, ic.user_agent, ic.timeout_s, ic.per_host_concurrency, ic.total_concurrency)
    async with ctx.guard.client() as client:
        results = await fetcher.fetch_all(client, jobs)
    ctx.progress(0.7)
    by_id = {f.id: f for f, _, _ in jobs}
    n304 = n_err = 0
    stored = []
    deleted: set[int] = set()
    with ctx.db.tx() as t:
        feed_only = user_settings.load(t)["fulltext"] == "feed"
        same_mode = feed_only == (ctx.settings.get("fulltext") == "feed")
        for res in results:
            f = by_id[res.feed_id]
            st = ingest_fetch.store_result(t, f, res, ctx.now, int(ctx.settings.get("staleAfter") or ingest_fetch.STALE_HOURS),
                                          feed_only=feed_only, use_validators=same_mode or not res.not_modified)
            if not st.stored:
                continue
            stored.append(res)
            ctx.new_articles += st.new
            ctx.revised += st.revised
            if res.error:
                n_err += 1
            elif res.not_modified:
                n304 += 1
        if days := int(ctx.settings.get("deleteAfter") or 0):  # off unless chosen in Settings
            deleted = set(repo.delete_old(t, ctx.now - timedelta(days=days)))
            ctx.new_articles = [a for a in ctx.new_articles if a not in deleted]  # some arrive already too old
            ctx.revised = [a for a in ctx.revised if a not in deleted]
        stats = ctx.after_stage(fetched=len(stored), not_modified=n304, errors=n_err, new=len(ctx.new_articles),
                                revised=len(ctx.revised), deleted=len(deleted))
        repo.run_checkpoint(t, ctx.run_id, stats)
    ctx.stats = stats
    for res in stored:
        if res.error:
            ctx.log(f'<span class="e">error</span> {esc(by_id[res.feed_id].name)}: {esc(res.error)}', "warn")
    fetched = {r.feed_id for r in stored}
    stale = [f for f in repo.list_feeds(c) if f.health == "warn" and f.id in fetched]
    for f in stale:
        ctx.log(f'<span class="w">stale</span> {esc(f.name)}')
    ctx.log(f"conditional GET: {n304} of {len(stored)} feeds answered 304 Not Modified")
    ctx.log(f'<span class="ok">{len(ctx.new_articles)} new {"article" if len(ctx.new_articles) == 1 else "articles"}</span>'
            + (f" · {len(ctx.revised)} edited" if ctx.revised else ""))
    if deleted:
        ctx.log(f"deleted {len(deleted)} {'article' if len(deleted) == 1 else 'articles'} over {days} days old")
    if ctx.emit:
        for aid in ctx.new_articles:
            ctx.emit("article.new", {"id": aid})
        for aid in ctx.revised:
            ctx.emit("article.edited", {"id": aid})


# ── quality (full text) ─────────────────────────────────────────────────────

def full_text_queue(c, wanted: list[str], blocked, limit: int, since: datetime):
    """(articles whose page to fetch, newest first; how many in the window are coverage-only). Only feeds whose pages
    get fetched are queried: other articles never get fulltext_at, so a limit over all untried rows would fill up with
    them and starve the pages still waiting."""
    marks = lambda ids: ",".join("?" * len(ids))  # noqa: E731
    rows = c.execute(f"SELECT id, feed_id, url, text, summary FROM articles WHERE fulltext_at IS NULL "
                     f"AND feed_id IN ({marks(wanted)}) ORDER BY first_seen_at DESC, id DESC LIMIT ?",
                     (*wanted, limit)).fetchall()
    coverage_only = c.execute(f"SELECT COUNT(*) FROM articles WHERE +fulltext_at IS NULL AND +feed_id IN "
                              f"({marks(blocked)}) AND published_at >= ?", (*blocked, to_iso(since))).fetchone()[0]
    return rows, coverage_only


@stage("quality")
async def stage_quality(ctx: RunContext) -> None:
    c = ctx.db.conn
    ic = user_settings.ingest_cfg(ctx.cfg.ingest, ctx.settings)
    feeds = {f.id: f for f in repo.list_feeds(c)}
    global_off = ctx.settings.get("fulltext") == "feed"
    blocked = {f.id for f in feeds.values() if f.video or f.cfg.paywall == "yes"}
    wanted = [] if global_off else [f.id for f in feeds.values() if f.id not in blocked and f.cfg.ft != "feed"]
    rows, coverage_only = full_text_queue(c, wanted, blocked, ic.fulltext_max_per_run, _window_start(ctx))
    todo = [(r, feeds[r["feed_id"]]) for r in rows]
    limiter = fulltext.HostRateLimit(ic.fulltext_rate_per_host_s)
    ctx.log(f"full text: {len(todo)} pages to fetch · {coverage_only} coverage-only in the window (paywalled or video)")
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
    accepted = []
    with ctx.db.tx() as t:
        for r, _, res in results:
            current = repo.article_row_by_url(t, r["url"])
            if current is None or current["id"] != r["id"] or current["fulltext_at"] is not None:
                continue  # a manual Refresh finished while this batch was downloading
            accepted.append(r["id"])
            cols: dict[str, Any] = {"fulltext_at": ctx.now.strftime("%Y-%m-%dT%H:%M:%SZ"), "fulltext_note": res.note}
            if res.quality == "F":
                cols.update(text=res.text, text_quality="F")
                if res.text != current["text"]:
                    repo.forget_vectors(t, r["id"])  # made from the old text; the embed stage redoes it
            repo.update_article(t, r["id"], **cols)
        furniture = repo.drop_page_furniture(t, since=ctx.now - timedelta(days=int(ctx.settings["furnitureDays"])),
                                             also=accepted)
        # Worked out afresh each time, from the feeds as they are now (one may have been removed during the fetch)
        auto = [f.id for f in repo.list_feeds(t) if f.cfg.paywall == "auto" and f.cfg.ft != "feed" and not f.video]
        repo.meta_set(t, "paywall_hint", json.dumps(repo.walled_feeds(t, auto)))
    q = repo.article_text_counts(c, _window_start(ctx))
    kept = set(accepted) - set(furniture)
    nf = sum(1 for r, _, res in results if res.quality == "F" and r["id"] in kept)
    if furniture:
        # not a warning: it is handled, and a site that does this would otherwise mark every run
        ctx.log(f'<span class="w">{len(furniture)} pages gave page furniture, not the article</span> (same opening as '
                "another from that feed): kept the feed summary")
    ctx.log(f"text_quality in the window: {q.get('F', 0)} full · {q.get('P', 0)} partial · {q.get('T', 0)} teaser"
            f" · {nf} of {len(results)} pages gave full text · {len(json.loads(repo.meta_get(c, 'paywall_hint') or '[]'))} feeds paywalled")
    ctx.stats.update(fulltext_tried=len(results), fulltext_ok=nf)
    await _headline_images(ctx, limiter, feeds)
    await _source_icons(ctx, limiter)


async def _source_icons(ctx: RunContext, limiter: fulltext.HostRateLimit) -> None:
    """Look for an icon for each source that doesn't come with one: until one turns up, then now and again."""
    c = ctx.db.conn
    ic = user_settings.ingest_cfg(ctx.cfg.ingest, ctx.settings)
    folder = icons.directory(ctx.db.path)
    with ctx.db.tx() as t:
        repo.forget_missing_icons(t, files.stored(folder, "png"))
    feeds = {f.id: f for f in repo.list_feeds(c)}  # as they are now
    due = repo.feeds_due_for_icon(c, ctx.now - timedelta(hours=icons.RETRY_HOURS),
                                  ctx.now - timedelta(days=icons.REFRESH_DAYS))
    wanted = [f for i in due
              if (f := feeds.get(i)) and not icons.bundled(ctx.cfg.web_dir, f.domain)]
    found: list = []
    if wanted:
        sources = [icons.Source(f.id, f.domain, f.url, repo.recent_article_urls(c, f.id),
                                ingest_fetch.user_agent(f, ic.user_agent)) for f in wanted]
        async with ctx.guard.client() as client:
            finder = icons.Finder(client, limiter, folder, ic.timeout_s)

            async def one(s):
                return s, await finder.find(s)

            found = await asyncio.gather(*(one(s) for s in sources))
    with ctx.db.tx() as t:
        for s, res in found:
            repo.set_icon(t, s.feed_id, res.name, res.note, ctx.now)
    files.sweep(folder, repo.icons_in_use(c), "png")
    if wanted:
        ok = sum(1 for _, res in found if res.name)
        ctx.log(f"source icons: {ok} of {len(wanted)} found")
        ctx.stats.update(icons_wanted=len(wanted), icons_found=ok)


async def _headline_images(ctx: RunContext, limiter: fulltext.HostRateLimit, feeds: dict) -> None:
    """Fetch the app's copy of each new headline image, and let go of those the page no longer shows."""
    c = ctx.db.conn
    ic = user_settings.ingest_cfg(ctx.cfg.ingest, ctx.settings)
    since = _window_start(ctx)
    folder = images.directory(ctx.db.path)
    with ctx.db.tx() as t:
        repo.forget_missing_images(t, files.stored(folder, "jpg"))
    wanted = ctx.settings.get("headlineImages", True)  # off: none are fetched; those stored stay until they age out
    rows = repo.image_queue(c, since, images.TRIES, ic.images_max_per_run) if wanted else []
    got: list = []
    if rows:
        async with ctx.guard.client() as client:
            fetcher = images.Fetcher(client, limiter, folder, ic.timeout_s)

            async def one(r):
                f = feeds.get(r["feed_id"])
                ua = ingest_fetch.user_agent(f, ic.user_agent) if f else ic.user_agent
                return r, await fetcher.get(r["img"], ua)

            got = await asyncio.gather(*(one(r) for r in rows))
    with ctx.db.tx() as t:
        for r, res in got:
            repo.set_image(t, r["id"], res.name, res.note, images.TRIES if res.final else r["image_tries"] + 1)
        repo.drop_old_images(t, since)
    files.sweep(folder, repo.images_in_use(c), "jpg")
    if rows:
        ok = sum(1 for _, res in got if res.name)
        ctx.log(f"headline images: {ok} of {len(rows)} fetched")
        ctx.stats.update(images_tried=len(rows), images_ok=ok)


# ── embed ────────────────────────────────────────────────────────────────────

def _window_start(ctx: RunContext) -> datetime:
    return ctx.now - timedelta(hours=float(ctx.settings.get("window", 72)))


def _llm(ctx: RunContext):
    llm = ctx.services.get("llm")
    if llm is None:
        raise RuntimeError("no model servers configured")
    if "llm_in_use" not in ctx.services:  # one for the whole run: an API server's tokens are counted on it
        ctx.services["llm_in_use"] = using(llm, ctx.settings)
    return ctx.services["llm_in_use"]


def _log_tokens(ctx: RunContext) -> None:
    """What the run used of an API server, kept with the run."""
    chat = getattr(ctx.services.get("llm_in_use"), "chat", None)
    if isinstance(chat, ApiChat) and (chat.tokens_in or chat.tokens_out):
        ctx.stats.update(api_tokens_in=chat.tokens_in, api_tokens_out=chat.tokens_out)
        ctx.log(f"API server · {chat.tokens_in:,} tokens sent · {chat.tokens_out:,} received")


@stage("embed")
async def stage_embed(ctx: RunContext) -> None:
    llm = _llm(ctx)
    c = ctx.db.conn
    ids = repo.article_ids_in_play(c, _window_start(ctx))
    todo = len(embed.missing(c, llm.embedder.model, ids))
    ctx.log(f"embed {todo} of {len(ids)} articles in the window · {esc(llm.embedder.model)} · "
            f"{esc(llm.embed_client.base)}" + (" · rest cached" if todo < len(ids) else ""))
    try:
        st = await llm.embedder.ensure(ctx.db, ids, ctx.run_id, on_batch=lambda d, n: ctx.progress(d / max(1, n)))
    except LLMError as e:
        ctx.services["embed_unavailable"] = True
        ctx.log(f"Embedding unavailable: {esc(str(e))}. New articles stay in Headlines until they can be grouped.", "warn")
        return
    ctx.stats.update(embedded=st.embedded, embed_calls=st.calls, embed_ms=round(st.ms))
    if st.calls:
        ctx.log(f"{st.embedded} embedded in {st.calls} calls · {st.ms / max(1, st.embedded):.0f} ms per article")
    await _embed_for_grouping(ctx)


async def _embed_for_grouping(ctx: RunContext) -> None:
    """The vectors of the optional grouping model. Without them this run groups as if there were none."""
    if not ctx.cfg.grouping.dir:
        return
    try:
        score = pairs.Score(grouping.folder(ctx.cfg) / "pairs.npz")
        # a story's older articles are compared too, so they need vectors as well
        since = _window_start(ctx) - timedelta(hours=float(ctx.settings.get("window", 72)))
        ids = repo.article_ids_in_play(ctx.db.conn, since)
        if embed.missing(ctx.db.conn, score.name, ids):
            async with grouping.embedder(ctx.cfg, score) as em:
                st = await em.ensure(ctx.db, ids, ctx.run_id, on_batch=lambda d, n: ctx.progress(d / max(1, n)))
            ctx.log(f"{st.embedded} embedded for grouping · {st.ms / max(1, st.embedded):.0f} ms per article")
        ctx.services["pair_score"] = score
    except (LLMError, OSError, ValueError, KeyError) as e:
        ctx.log(f"Grouping model unavailable: {esc(str(e))}. This run groups with the main embedding model.", "warn")


# ── cluster ─────────────────────────────────────────────────────────────────

@stage("cluster")
async def stage_cluster(ctx: RunContext) -> None:
    if ctx.services.get("embed_unavailable"):
        ctx.log("Grouping will resume when the embedding server is available.")
        return
    # Sync SQLite and vector work: in a worker thread so the event loop keeps serving pages and events.
    await _in_thread(_cluster, ctx)


def _cluster(ctx: RunContext) -> None:
    llm = _llm(ctx)
    p = cluster.Params.from_settings(ctx.settings)
    c = ctx.db.conn
    score = ctx.services.get("pair_score")
    ctx.log(f"cluster within each folder · {p.window_h:.0f} h window · " + ("grouping model" if score else
            f"threshold {p.sim:.3f}" + (" · entity/time check on" if p.sanity else "")))
    ids = repo.article_ids_in_play(c, _window_start(ctx) - timedelta(hours=p.window_h))
    vectors = embed.load(c, score.name if score else llm.embedder.model, ids)
    with ctx.db.tx() as t:
        res = pairs.cluster_new(t, vectors, p, score) if score else cluster.cluster_new(t, vectors, p)
    ctx.stats.update(joined=len(res.joined), new_stories=len(res.created), refused=len(res.refused))
    ctx.log(f"{len(res.joined)} joined a story · {len(res.created)} started a story"
            + (f" · {len(res.refused)} joins refused by the entity/time check" if res.refused else ""))
    for r in res.refused[:10]:
        ctx.log(f'<span class="w">kept apart</span> article {r["article"]} from {esc(r["story"])} '
                f'(sim {r["sim"]:.2f}): {esc(r["why"])}')
    if res.no_vector:
        ctx.log(f"{len(res.no_vector)} articles have no embedding yet and wait for the next run", "warn")
    if ctx.emit:
        for sid in {s for _, s, _ in res.joined} | set(res.created):
            ctx.emit("story.updated", {"id": sid})


# ── tally ───────────────────────────────────────────────────────────────────

@stage("tally")
async def stage_tally(ctx: RunContext) -> None:
    # derive() is CPU-heavy over the whole window: keep it off the event loop.
    await _in_thread(_tally, ctx)


def _tally(ctx: RunContext) -> None:
    c = ctx.db.conn
    arts = repo.list_articles(c, since=_window_start(ctx), until=ctx.now)
    listed = {a.story for a in arts if a.story}
    flags = repo.story_flags(c, listed)
    result = derive(repo.list_stories(c, ids=listed), arts, repo.list_feeds(c), DigestSettings.from_dict(ctx.settings),
                    extracted={sid for sid, r in flags.items() if r["extracted"]})
    with ctx.db.tx() as t:
        repo.set_story_derived(t, [(d.id, d.tier, d.lead.id) for d in result.stories.values()])
    ctx.services["digest"] = result
    multi = result.ranked()
    folders = {f.id: f.name for f in repo.list_folders(c)}
    for fid, name in folders.items():
        n = sum(1 for d in result.stories.values() if d.folder == fid)
        ctx.log(f"{esc(name)}: {n} {'story' if n == 1 else 'stories'}, "
                f"{len(result.ranked(fid))} with {result.min_sources}+ sources")
    cp = result.totals["copies"]
    ctx.log(f"syndication: {cp} {'copy' if cp == 1 else 'copies'} grouped, counted once · tally · coverage and "
            f"“not covered by” for {len(multi)} {'story' if len(multi) == 1 else 'stories'}")
    ctx.stats.update(stories=result.totals["stories"], multi=len(multi), copies=cp)


# ── extract → verify → diff ─────────────────────────────────────────────────

@stage("extract")
async def stage_extract(ctx: RunContext) -> None:
    s = ctx.settings
    ctx.services["jobs"] = []
    if s.get("provider") == "off":
        ctx.log("LLM off · skipping extraction (tally-only mode)")
        return
    llm = _llm(ctx)
    # Planning reads and derives over the window (sync): in a worker thread, not on the event loop.
    dset, eligible, unchanged, skipped, need, waiting, feeds, follow = await _in_thread(_extract_plan, ctx)
    selection = (f"Extraction this run: {len(need)} of up to {dset.cap} · {eligible} stories meet the cutoff, "
                 f"{unchanged} unchanged" + (f", {skipped} with no readable articles" if skipped else "")
                 + (f", {waiting} new or changed left for the next run" if waiting else ""))
    if not need:
        ctx.log(selection)
        ctx.stats.update(tier_b=0, extracted=0, extract_failed=0, extract_articles=0, extract_s=0)
        return
    opt = await facts_job.options(llm, ctx.cfg, s)
    ctx.services["extract_options"] = opt
    with ctx.db.tx() as t:
        repo.run_set_model(t, ctx.run_id, opt.model, prompts.active().VERSION)
    ctx.log(selection + " · "
            f"{esc(opt.model)} · prompt {prompts.active().VERSION} · trunc {opt.trunc} tokens · ctx {opt.slot_ctx} · "
            f"{opt.parallel} {'slot' if opt.parallel == 1 else 'slots'}")
    jobs = await facts_job.do_extract(ctx.db, llm, opt, need, feeds, ctx.run_id, ctx.log, ctx.progress, follow=follow)
    ctx.services["jobs"] = jobs
    ctx.services["model"] = opt.model
    failed = len(need) - len(jobs)
    secs = sum(j.result.seconds for j in jobs)
    n_art = sum(len(j.result.picks) for j in jobs)
    ctx.stats.update(tier_b=len(need), extracted=len(jobs), extract_failed=failed, extract_articles=n_art,
                     extract_s=round(secs, 1))
    if failed:
        ctx.warnings.append(f"{failed} clusters failed extraction")
        ctx.status = "warn" if ctx.status == "ok" else ctx.status


def _extract_plan(ctx: RunContext):
    """The synchronous part of extraction: which stories and articles need a model call. No model call here."""
    s = ctx.settings
    c = ctx.db.conn
    dset = DigestSettings.from_dict(s)
    meta = repo.story_fact_meta(c)
    allowed = trial.window(c)
    result = ctx.services.get("digest")
    if result is None or allowed:
        arts = repo.list_articles(c, since=_window_start(ctx), until=ctx.now)
        if allowed:  # a trial: stories are picked, and read, from the allowed articles alone
            arts = [a for a in arts if trial.allowed(a, allowed)]
        result = derive(repo.list_stories(c, ids={a.story for a in arts if a.story}), arts, repo.list_feeds(c), dset)
    if allowed:
        for sid, r in meta.items():  # a result the user asked for is not replaced by one from fewer articles
            if r["on_demand"]:
                result.stories.pop(sid, None)
        since, until = allowed
        ctx.log(f"trial · only articles first seen from {to_iso(since)}"
                + (f" to {to_iso(until)}" if until else "") + f" · {len(result.stories)} stories have any")
    chosen = extract.select(result, dset.cutoff_of)
    feeds = {f.id: f for f in repo.list_feeds(c)}
    hint = facts_job.paywall_hint(ctx.db)
    follow = repo.followed(c)  # stories the user asked about ("has it moved?"): read from their newest development
    # the cap is per run: the best-ranked stories whose article set is new or changed; the rest wait for a later run
    changed, skipped = [], 0
    for d in chosen:
        picks, _ = facts_job.chosen_articles(c, d, feeds, hint, ctx.cfg.embed.name, d.id in follow)
        if not picks:
            skipped += 1
        elif d.id not in meta or extract.signature(picks) != meta[d.id]["sig"]:
            changed.append(d)
    # A story whose last reading partly failed has no signature. It waits behind the others, so an article that
    # fails every time can't hold a slot they need.
    changed.sort(key=lambda d: d.id in meta and meta[d.id]["sig"] is None)
    need = changed[:dset.cap]
    return dset, len(chosen), len(chosen) - len(changed) - skipped, skipped, need, len(changed) - len(need), feeds, follow


@stage("verify")
async def stage_verify(ctx: RunContext) -> None:
    await _in_thread(_verify, ctx)


def _verify(ctx: RunContext) -> None:
    jobs = ctx.services.get("jobs") or []
    if not jobs:
        ctx.log("support check: nothing new to check")
        return
    counts = facts_job.do_verify(ctx.db, jobs, ctx.run_id, ctx.log)
    ctx.stats.update(verified=counts["verified"], moved=counts["moved"], dropped=counts["dropped"])


@stage("diff")
async def stage_diff(ctx: RunContext) -> None:
    jobs = ctx.services.get("jobs") or []
    if jobs:
        tot = await facts_job.do_diff(ctx.db, _llm(ctx), jobs, ctx.run_id, ctx.services.get("model", ""), ctx.log)
        ctx.stats.update(shared=tot["shared"])
    else:
        ctx.log("diff: nothing new")
    updated: set[str] = set()
    digest = ctx.services.get("digest")
    if digest is not None and ctx.services.get("llm") is not None and ctx.settings.get("provider") != "off":
        # a result saved before the group check, or whose check failed, shows no match until it has run on it
        updated = await facts_job.check_saved(ctx.db, _llm(ctx), {sid: d.arts for sid, d in digest.stories.items()},
                                              ctx.log)
    if ctx.emit:
        for sid in {j.story.id for j in jobs} | updated:
            ctx.emit("story.updated", {"id": sid})


# ── the run ─────────────────────────────────────────────────────────────────

class Runner:
    def __init__(self, db: Database, cfg: Config, resolver: Resolver | None = None,
                 emit: Callable[[str, dict], None] | None = None, services: dict | None = None):
        self.db, self.cfg, self.resolver, self.emit = db, cfg, resolver, emit
        self.services = services or {}
        self._lock = asyncio.Lock()
        self.active: int | None = None
        self.active_trigger: str | None = None
        self.task: asyncio.Task | None = None
        self.queued: asyncio.Task | None = None

    def guard(self) -> Guard:
        return Guard(self.cfg.ingest.allow_private_cidrs, self.resolver)

    @asynccontextmanager
    async def reserve_idle(self):
        if self.active is not None or self._lock.locked() or (self.queued and not self.queued.done()):
            raise Busy("A run or model change is in progress.")
        async with self._lock:
            yield

    async def start(self, trigger: str = "manual", stages: list[str] | None = None, force: bool = False,
                    *, resume_id: int | None = None, from_queue: bool = False) -> int:
        """Create the run row and launch it in the background. Raises Busy if one is active."""
        if self._lock.locked():
            raise Busy(f"run #{self.active} is active" if self.active is not None else "a model change is in progress")
        if self.queued and not self.queued.done() and self.queued is not asyncio.current_task():
            raise Busy("a manual run is queued")
        await self._lock.acquire()
        try:
            frozen = repo.clock(self.db.conn)[1]
            if frozen and stages is None:
                stages = [s for s in STAGES if s not in ("ingest", "quality")]
            wanted = [s for s in STAGES if s in (stages or STAGES)]
            run_id = self._create(trigger, wanted, resume_id, from_queue)
        except BaseException:
            self._lock.release()
            raise
        self.active, self.active_trigger = run_id, trigger
        self.task = asyncio.create_task(self._run(run_id, wanted, force, trigger))
        return run_id

    def queue_after_fetch(self, trigger: str = "manual", stages: list[str] | None = None, force: bool = False) -> bool:
        """Start this run as soon as the fetch in progress ends ("Run now" during a fetch). False if one is queued."""
        if self.queued and not self.queued.done():
            return False
        with self.db.tx() as c:
            if repo.meta_get(c, QUEUED_RUN):
                return False
            repo.meta_set(c, QUEUED_RUN, json.dumps({"trigger": trigger, "stages": stages, "force": force}))
        fetch = self.task

        async def go() -> None:
            if fetch:
                await asyncio.wait({fetch})
            await self._start_queued()

        self.queued = asyncio.create_task(go())
        return True

    async def _start_queued(self) -> int | None:
        if raw := repo.meta_get(self.db.conn, QUEUED_RUN):
            return await self.start(**json.loads(raw), from_queue=True)
        return None

    async def resume_pending(self) -> int | None:
        """Finish interrupted stages or take a manual request out of the persisted queue."""
        if pending := repo.run_to_resume(self.db.conn):
            rid, trigger, stages = pending
            return await self.start(trigger, stages, resume_id=rid)
        return await self._start_queued()

    async def run(self, trigger: str = "manual", stages: list[str] | None = None, force: bool = False) -> int:
        run_id = await self.start(trigger, stages, force)
        await asyncio.shield(self.task)  # a disconnected API caller does not own the pipeline task
        return run_id

    async def stop(self) -> None:
        for task in (self.queued, self.task):
            if task and not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
        if self.active is not None:  # cancelled before the coroutine's first step
            try:
                with self.db.tx() as c:
                    repo.mark_stale_runs(c, self.active)
            finally:
                self._release()

    def _release(self) -> None:
        self.active = self.active_trigger = None
        self._lock.release()

    def _create(self, trigger: str, stages: list[str], resume_id: int | None, from_queue: bool) -> int:
        with self.db.tx() as c:
            if from_queue:
                repo.meta_set(c, QUEUED_RUN, None)
            return repo.run_create(c, trigger, None, prompts.active().VERSION, stages, resume_id)

    async def _run(self, run_id: int, wanted: list[str], force: bool, trigger: str = "manual") -> None:
        t0 = time.perf_counter()
        ctx = None
        try:
            c = self.db.conn
            now, frozen = repo.clock(c)
            ctx = RunContext(run_id=run_id, db=self.db, cfg=self.cfg, settings=user_settings.load(c), guard=self.guard(), now=now,
                             force=force, emit=self.emit, services=dict(self.services), trigger=trigger, wanted=wanted,
                             stats=repo.run_progress(c, run_id))
            ctx.stage = wanted[0] if wanted else "ingest"
            ctx.log(f'<span class="k">run #{run_id}</span> started · stages {", ".join(wanted)}'
                    + (" · frozen clock: feeds are not fetched" if frozen else ""))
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
                else:
                    saved = ctx.after_stage()
                    with self.db.tx() as c:
                        repo.run_checkpoint(c, run_id, saved)
                    ctx.stats = saved
                ctx.progress(1)
            _log_tokens(ctx)
            if opt := ctx.services.get("extract_options"):
                facts_job.record_chat_memory(self.db, run_id, opt)
            took = time.perf_counter() - t0
            ctx.stats["took_s"] = round(took, 1)
            ctx.stage = wanted[-1] if wanted else STAGES[-1]
            done_cls = "ok" if ctx.status == "ok" else ("w" if ctx.status == "warn" else "e")
            ctx.log(f'<span class="{done_cls}">run #{run_id} finished</span> · {took:.1f}s · status {ctx.status}')
        except asyncio.CancelledError:
            if ctx is not None:
                ctx.status = "err"
                ctx.stats.update(_interrupted=True, error="Run was interrupted")
            raise
        except Exception as e:  # noqa: BLE001
            if ctx is not None:
                ctx.status = "err"
                ctx.stats["error"] = f"{type(e).__name__}: {e}"
            log.error("run %s crashed: %s", run_id, traceback.format_exc())
        finally:
            try:
                with self.db.tx() as c:
                    if ctx is None:
                        repo.mark_stale_runs(c, run_id)
                    else:
                        repo.run_finish(c, run_id, ctx.status, ctx.stats)
                if ctx is not None and (days := int(ctx.settings.get("deleteAfter") or 0)):
                    try:  # its own transaction: failing to tidy up must not lose the run's result
                        with self.db.tx() as c:
                            repo.trim_history(c, utc_now() - timedelta(days=days))
                    except Exception:  # noqa: BLE001
                        log.exception("trimming run history failed")
            finally:
                self._release()
            memory.trim()  # a run frees a lot (page text, vectors); give it back rather than hold it until the next
            if self.emit and ctx is not None:
                self.emit("run.done", {"run_id": run_id, "status": ctx.status, "stats": repo.public_run_stats(ctx.stats),
                                       "trigger": trigger, "warnings": list(dict.fromkeys(ctx.warnings))[:20]})
