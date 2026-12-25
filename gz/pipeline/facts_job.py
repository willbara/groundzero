"""extract → verify → diff for a set of stories. Used by the run's three stages and by "extract now"."""
from __future__ import annotations

import asyncio
import copy
import json
import logging
import sqlite3
import time
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass

import numpy as np

from .. import perf, repo, servers
from ..config import Config
from ..db import Database
from ..llm import embed, prompts
from ..llm.api import CONTEXT, ApiChat
from ..llm.client import LLMError, LLMUnavailable
from ..llm.services import LLM, using
from ..models import Article, Feed
from . import diff, groupcheck, summary, trial
from .digest import Derived
from .extract import ExtractOptions, StoryResult, extract_story, pick_articles, record_call, signature
from .text import esc

Log = Callable[..., None]


@dataclass
class Job:
    result: StoryResult
    rows: list[dict]
    sig: str | None

    @property
    def story(self) -> Derived:
        return self.result.story


class SourceRemoved(RuntimeError):
    pass


def cluster_label(sid: str) -> str:
    """The UI's short cluster id (cluster id: 'c-' + first 4 hex of FNV-1a)."""
    h = 2166136261
    for ch in sid:
        h = ((h ^ ord(ch)) * 16777619) & 0xFFFFFFFF
    return "c-" + format(h, "x")[:4]


async def options(llm: LLM, cfg: Config, settings: dict) -> ExtractOptions:
    st = await llm.chat.status()
    if not st.ok:
        raise LLMUnavailable(f"chat server {llm.chat.base} is {st.state}" + (f": {st.error}" if st.error else ""))
    if isinstance(llm.chat, ApiChat):   # no model file, build or memory of this computer's to record
        name = cfg.chat_api.model
        return ExtractOptions(model=name, trunc=int(settings.get("trunc", 1500)), max_tokens=cfg.chat.max_tokens,
                              temperature=cfg.chat.temperature, seed=cfg.chat.seed, slot_ctx=CONTEXT,
                              parallel=cfg.chat_api.parallel, embed_model=cfg.embed.name,
                              served={"file": f"api:{name}", "profile": "api"})
    parallel = st.slots or cfg.chat.parallel
    return ExtractOptions(model=st.model or cfg.chat.name, trunc=int(settings.get("trunc", 1500)),
                          max_tokens=cfg.chat.max_tokens, temperature=cfg.chat.temperature, seed=cfg.chat.seed,
                          no_think=not servers.reasoning_on(), slot_ctx=st.n_ctx or cfg.chat.ctx // max(1, parallel),
                          parallel=parallel, embed_model=cfg.embed.name, served={**perf.serving(cfg, "chat", st.model),
                                      "ctx": st.n_ctx or cfg.chat.ctx},
                          memory=lambda: perf.memory(cfg, "chat"))


def chosen_articles(c: sqlite3.Connection, d: Derived, feeds: dict[str, Feed], hint: set[str],
                    embed_model: str, latest: bool = False) -> tuple[list[Article], list[str]]:
    """What one extraction of `d` reads (extract.pick_articles), using the saved article vectors. `latest`: the
    story is followed (repo.followed), so its newest development is read."""
    return pick_articles(d, feeds, hint, embed.load(c, embed_model, [a.id for a in d.arts]), latest)


def paywall_hint(db: Database) -> set[str]:
    return set(json.loads(repo.meta_get(db.conn, "paywall_hint") or "[]"))


def record_chat_memory(db: Database, run_id: int | None, opt: ExtractOptions) -> None:
    """Sample after extraction and again after the last stage, unless every reply was reused."""
    if run_id is None or opt.memory is None:
        return
    try:
        file = opt.served.get("file")
        if not db.conn.execute("SELECT 1 FROM llm_calls WHERE run_id=? AND kind='extract' AND file IS ? LIMIT 1",
                               (run_id, file)).fetchone():
            return
        if mem := opt.memory():
            with db.tx() as c:
                repo.record_memory(c, run_id, "extract", file, mem)
    except Exception:
        logging.getLogger(__name__).exception("Could not record chat memory for run %s", run_id)


async def do_extract(db: Database, llm: LLM, opt: ExtractOptions, stories: list[Derived], feeds: dict[str, Feed],
                     run_id: int | None, log: Log, progress: Callable[[float], None] = lambda f: None,
                     on_article: Callable[[int, int], None] = lambda done, total: None,
                     follow: Collection[str] = ()) -> list[Job]:
    """`progress` gets the share of stories done; `on_article` (articles done, articles in the story) each article.
    Stories in `follow` are read from their newest development (repo.followed). When an API server's token limit is
    reached, the stories not read yet are taken out of `stories`: a later run reads them."""
    hint = paywall_hint(db)
    names = {f.id: f.name for f in feeds.values()}
    folders = {f.id: f.name for f in repo.list_folders(db.conn)}
    system_tokens = len(await llm.chat.tokenize(prompts.active().SYSTEM))
    sem = asyncio.Semaphore(max(1, opt.parallel))
    jobs: list[Job] = []
    trunc = ctxcut = cutoff = 0
    for i, d in enumerate(stories):
        if llm.chat.over_limit:
            left = len(stories) - i
            log(f'<span class="w">token limit reached</span>: {left} {"story" if left == 1 else "stories"} left for the next run',
                "warn")
            del stories[i:]
            break
        picks, skipped = chosen_articles(db.conn, d, feeds, hint, opt.embed_model, d.id in follow)
        cid = cluster_label(d.id)
        title = esc(d.title[:44]) + ("…" if len(d.title) > 44 else "")
        if not picks:
            log(f"skip {cid} “{title}” · only coverage-only feeds (paywalled or video)")
            continue
        done = [0]

        def finished(total: int = len(picks), done: list[int] = done) -> None:
            done[0] += 1
            on_article(done[0], total)

        on_article(0, len(picks))
        ars = await extract_story(llm.chat, d, picks, names, opt, system_tokens, sem,
                                  saved=lambda key: repo.model_output(db.conn, key), on_done=finished)
        with db.tx() as c:
            for ar in ars:
                if ar.reused:
                    continue
                record_call(c, run_id, d.id, ar, opt.model, opt.served)
                if ar.data is not None and not ar.error:
                    repo.save_model_output(c, ar.key, ar.article.id, ar.data, ar.cut_off)
        sr = StoryResult(story=d, picks=picks, skipped=skipped, articles=ars)
        trunc += sum(1 for a in ars if a.truncated)
        ctxcut += sum(1 for a in ars if a.ctx_cut)
        cutoff += sum(1 for a in ars if a.cut_off)
        errs = [a.error for a in ars if a.error]
        reused = sum(a.reused for a in ars)
        if sr.failed:
            log(f'<span class="e">failed</span> {cid} “{title}”: {esc(errs[0])}', "warn")
        else:
            log(f"extract {cid} [{esc(folders.get(d.folder, d.folder))} · {esc(opt.model)}] “{title}” · "
                f"{len(picks)} {'article' if len(picks) == 1 else 'articles'} · {sr.seconds:.1f}s"
                + (f" · {reused} unchanged, not read again" if reused else "")
                + (f" · {len(skipped)} coverage-only skipped" if skipped else "")
                + (f' · <span class="w">{len(errs)} failed</span>' if errs else ""), "warn" if errs else "info")
            # Keep checked partial results visible. Without a completed signature the next run
            # retries failed requests, reusing the successful replies already saved above.
            jobs.append(Job(sr, sr.rows(), None if errs else signature(picks)))
        progress((i + 1) / max(1, len(stories)))
    record_chat_memory(db, run_id, opt)
    if trunc:
        log(f'<span class="w">truncated</span> {trunc} {"article" if trunc == 1 else "articles"} to {opt.trunc} tokens '
            "(input truncation setting)")
    if cutoff:
        log(f'<span class="w">output limit</span> {cutoff} {"article" if cutoff == 1 else "articles"} hit the '
            f"{opt.max_tokens}-token output limit; the complete facts before the cut were kept. Raise chat.max_tokens.",
            "warn")
    if ctxcut:
        log(f'<span class="w">truncated</span> {ctxcut} below {opt.trunc} tokens: the prompt did not fit the '
            f"{opt.slot_ctx}-token slot context with {opt.max_tokens} output tokens. Raise -c or lower trunc.", "warn")
    return jobs


def _still_there(c, j: Job) -> bool:
    """Whether every article the model was given is still in the story. It is slow, and a source can be removed
    meanwhile: saving then would fail (taking every other story's facts with it) or bring back that outlet's quotes."""
    ids = [a.id for a in j.story.arts]
    return len(ids) == c.execute("SELECT COUNT(*) FROM story_articles WHERE story_id=? AND article_id IN "
                                 "(SELECT value FROM json_each(?))", (j.story.id, json.dumps(ids))).fetchone()[0]


def _log_removed(log: Log, j: Job) -> None:
    log(f"not saved {cluster_label(j.story.id)}: a source was removed while it was being extracted")


def do_verify(db: Database, jobs: list[Job], run_id: int | None, log: Log) -> dict[str, int]:
    """Check each job's rows and save them. A job that can no longer be saved is taken out of `jobs`."""
    counts = {"verified": 0, "moved": 0, "dropped": 0}
    reasons: dict[str, int] = {}
    gone = []
    with db.tx() as c:
        for j in jobs:
            if not _still_there(c, j):
                gone.append(j)
                continue
            diff.verify_rows(j.rows, j.story.arts)
            repo.save_pipeline_rows(c, j.story.id, j.rows, run_id)
            repo.record_verdicts(c, run_id, j.rows)
            for r in j.rows:
                counts[r["status"]] += 1
                if r["status"] == "dropped":
                    reasons[r["info"]["why"]] = reasons.get(r["info"]["why"], 0) + 1
    for j in gone:  # logged after the transaction: logging opens its own
        _log_removed(log, j)
        jobs.remove(j)
    log(f'support check · quote found, numbers match, attribution kept · <span class="ok">{counts["verified"]} quotes '
        f'verified</span> · <span class="k">{counts["moved"]} re-attributed</span> · <span class="e">{counts["dropped"]} '
        f"dropped</span>" + (f" ({', '.join(f'{v} {k}' for k, v in sorted(reasons.items()))})" if reasons else ""))
    return counts


async def _embed(llm: LLM, texts: list[str]) -> np.ndarray | None:
    if not texts:
        return None
    return await llm.embedder.embed_texts(texts)


async def _slots(llm: LLM) -> asyncio.Semaphore:
    try:
        st = await llm.chat.status()
        n = (st.slots or 1) if st.ok else 1
    except LLMError:
        n = 1
    return asyncio.Semaphore(max(1, n))


async def check_groups(llm: LLM, f: dict, arts, sem: asyncio.Semaphore, saved: dict | None = None) -> bool:
    """Give `f` the group check's verdict on every match its page would show (groupcheck.py), reusing `saved`
    verdicts for the same lines. Returns whether `f` changed."""
    asked = groupcheck.asked_about(f, arts)
    if "group_check" in f and not groupcheck.needs(f, asked):
        return False
    f["group_check"] = await groupcheck.check(llm.chat, asked, sem, f.get("group_check") or saved)
    return True


def _log_check(log: Log, verdicts: list[dict], seconds: float, what: str) -> None:
    n = groupcheck.summary(verdicts)
    if not n["asked"]:
        return
    log(f"group check{what} · {n['asked']} {'match' if n['asked'] == 1 else 'matches'} · "
        f'<span class="ok">{n["shown"]} shown</span> · {n["out"]} {"line" if n["out"] == 1 else "lines"} '
        f"to individual voices · {seconds:.1f}s"
        + (f' · <span class="e">{n["errors"]} failed, not shown</span>' if n["errors"] else ""),
        "warn" if n["errors"] else "info")


def _as_read(c: sqlite3.Connection, saved: dict[str, tuple[dict, str]]) -> dict[str, dict]:
    """Copies of saved results with their quotes bound to the articles read, as the page loads them. The model is
    asked about these; what it answers is written onto the result as stored."""
    return repo.bind_saved_quotes(c, {sid: copy.deepcopy(f) for sid, (f, _) in saved.items()})


async def check_saved(db: Database, llm: LLM, arts_of: dict[str, list], log: Log) -> set[str]:
    """Check saved results whose page would show a match the group check has no verdict on: saved before the
    check existed, its call failed, or the page now shows a match it wasn't asked about. `arts_of` gives each
    story's articles as the page has them. Returns the stories whose result was updated."""
    saved = repo.story_facts_raw(db.conn, list(arts_of))
    read = _as_read(db.conn, saved)
    todo = {sid: v for sid, v in saved.items()
            if groupcheck.needs(read[sid], groupcheck.asked_about(read[sid], arts_of[sid]))}
    if not todo:
        return set()
    try:
        st = await llm.chat.status()
    except LLMError as e:
        st = None
        why = str(e)[:120]
    if st is None or not st.ok:
        log(f'<span class="w">group check skipped</span> on {len(todo)} saved '
            f'{"result" if len(todo) == 1 else "results"}: chat server {esc(st.state if st else why)}; '
            "their matches stay hidden until it runs", "warn")
        return set()
    sem, verdicts, done, t0 = asyncio.Semaphore(max(1, st.slots or 1)), [], set(), time.perf_counter()
    for sid, (f, made) in todo.items():
        if llm.chat.over_limit:
            break
        await check_groups(llm, read[sid], arts_of[sid], sem)
        verdict = read[sid]["group_check"]
        with db.tx() as c:
            if repo.update_story_facts(c, sid, {**f, "group_check": verdict}, made):
                done.add(sid)
        verdicts.append(verdict)
    _log_check(log, verdicts, time.perf_counter() - t0, " on saved results")
    return done


async def remake_summary(db: Database, llm: LLM, cfg: Config, settings: dict, d: Derived, feeds: Sequence[Feed]) -> bool:
    """Make the summary of a story whose facts are saved, from those facts, without reading it again (Refresh calls
    this when the story's articles are unchanged: a story whose summary was left out, or made by code since
    changed, gets one). The same lines asked of the same model again reuse the saved reply, so an unchanged story
    costs no call. Returns whether the saved summary changed. Never fails: a model that is down or a failed call
    leaves the saved result as it was."""
    got = repo.story_facts_raw(db.conn, [d.id]).get(d.id)
    if not got:
        return False
    f, made = got
    try:
        llm = using(llm, settings)
        opt = await options(llm, cfg, settings)
    except LLMError:
        return False
    names = {x.id: x.name for x in feeds}
    read = _as_read(db.conn, {d.id: got})[d.id]
    new, out = await summary.make(llm.chat, {k: v for k, v in read.items() if k != "summary"}, d.arts, d.title, names,
                                  await _slots(llm), opt.model, saved=lambda key: repo.model_output(db.conn, key))
    if new.get("error") or new == f.get("summary"):
        return False
    with db.tx() as c:
        if out:
            repo.save_model_output(c, out[0], out[1], out[2], False)
        return bool(repo.update_story_facts(c, d.id, {**f, "summary": new}, made))  # not if read again meanwhile


# Stories taken through the group check, then the summary draft, then its repeat check, together. Calls of one kind in a
# row share their instructions in the server's prompt cache; more at once would save little and lose more if a run stops.
AT_ONCE = 8


async def do_diff(db: Database, llm: LLM, jobs: list[Job], run_id: int | None, model: str, log: Log,
                  on_demand: bool = False) -> dict[str, int]:
    tot = {"shared": 0, "unique": 0, "claims": 0}
    embed_ok = True
    sem, verdicts, t0 = await _slots(llm), [], time.perf_counter()
    names = {f.id: f.name for f in repo.list_feeds(db.conn)}
    made: dict[str, int] = {}
    t_sum = 0.0
    todo = list(jobs)
    for n in range(0, len(todo), AT_ONCE):
        shapes: list[tuple[Job, dict]] = []
        for j in todo[n:n + AT_ONCE]:
            facts = [r for r in j.rows if r["kind"] == "unique" and r["status"] == "verified"]
            figs = [r for r in j.rows if r["kind"] == "figure" and r["status"] == "verified"]
            fv = lv = None
            if embed_ok:
                try:
                    fv = await _embed(llm, [r["t"] for r in facts])
                    lv = await _embed(llm, [r["label"] for r in figs])
                except LLMError as e:
                    embed_ok = False
                    log(f'<span class="w">fact embed unavailable</span> ({esc(str(e)[:120])}): facts are kept per outlet, '
                        "not grouped", "warn")
                    fv = lv = None
            shaped = diff.build(j.rows, fv, lv, j.story.arts, j.story.feeds)
            before = repo.story_facts_raw(db.conn, [j.story.id]).get(j.story.id, ({}, None))[0]
            await check_groups(llm, shaped, j.story.arts, sem, saved=before.get("group_check"))
            verdicts.append(shaped["group_check"])
            shapes.append((j, shaped))
        t1 = time.perf_counter()
        drafts = [await summary.draft(llm.chat, shaped, j.story.arts, j.story.title, names, sem, model,
                                      saved=lambda key: repo.model_output(db.conn, key)) for j, shaped in shapes]
        t_sum += time.perf_counter() - t1
        for (j, shaped), draft in zip(shapes, drafts, strict=True):
            t1 = time.perf_counter()
            shaped["summary"], new = await summary.finish(llm.chat, draft, sem)
            t_sum += time.perf_counter() - t1
            kind = "failed" if shaped["summary"].get("error") else shaped["summary"].get("form", "none") \
                if shaped["summary"]["lines"] else "none"
            made[kind] = made.get(kind, 0) + 1
            with db.tx() as c:
                if new:  # kept even if the story can't be saved: the same lines won't be asked again
                    repo.save_model_output(c, new[0], new[1], new[2], False)
                if saved := _still_there(c, j):  # again: comparing waits on the embedding server
                    repo.save_story_facts(c, j.story.id, shaped, run_id, model, prompts.active().VERSION, j.sig, on_demand)
                    if on_demand:
                        repo.set_story_extracted(c, j.story.id, j.sig, on_demand=True)
            if not saved:
                _log_removed(log, j)
                jobs.remove(j)
                continue
            trial.record(db, j, shaped, run_id, model, prompts.active().VERSION, on_demand)
            tot["shared"] += len(shaped["shared"])
            tot["unique"] += len(shaped["unique"])
            tot["claims"] += len(shaped["claims"])
    _log_check(log, verdicts, time.perf_counter() - t0 - t_sum, "")
    if made:
        log(f"summary · {made.get('written', 0)} written · {made.get('picked', 0)} picked lines · "
            f"{made.get('none', 0)} too few lines · {t_sum:.1f}s"
            + (f' · <span class="e">{made["failed"]} failed, no card</span>' if made.get("failed") else ""),
            "warn" if made.get("failed") else "info")
    log(f"fact-level embed + diff: {tot['shared']} shared, {tot['unique']} unique, {tot['claims']} attributed claims")
    return tot


# Extract now's progress: reading the articles is most of the time; matching, the group check and the summary the rest.
READ_SHARE = 0.85


async def extract_now(db: Database, llm: LLM, cfg: Config, settings: dict, d: Derived, feeds: list[Article] | list,
                      log: Log, progress: Callable[[float, str], None] = lambda f, step: None,
                      follow: bool = False) -> list[Job]:
    """On-demand extraction of one story (does not count toward the cap). `progress` gets (share done, step);
    `follow`: read its newest development."""
    llm = using(llm, settings)
    opt = await options(llm, cfg, settings)
    fmap = {f.id: f for f in feeds}

    def read(done: int, total: int) -> None:
        progress(READ_SHARE * done / max(1, total), f"Reading articles · {done} of {total}")

    jobs = await do_extract(db, llm, opt, [d], fmap, None, log, on_article=read, follow={d.id} if follow else ())
    extracted = bool(jobs)
    progress(READ_SHARE, "Checking quotes")
    do_verify(db, jobs, None, log)
    progress(READ_SHARE + 0.03, "Matching outlets and writing the summary")
    await do_diff(db, llm, jobs, None, opt.model, log, on_demand=True)
    progress(1.0, "Done")
    if extracted and not jobs:
        raise SourceRemoved("a source was removed while this story was being extracted; nothing was saved")
    return jobs
