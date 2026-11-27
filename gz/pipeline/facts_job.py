"""extract → verify → diff for a set of stories. Used by the run's three stages and by "extract now"."""
from __future__ import annotations

import asyncio
import json
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from .. import repo
from ..config import Config
from ..db import Database
from ..llm import embed, prompts
from ..llm.client import LLMError, LLMUnavailable
from ..llm.services import LLM
from ..models import Article, Feed
from . import diff, trial
from .digest import Derived
from .extract import ExtractOptions, StoryResult, extract_story, pick_articles, record_call, signature
from .text import esc

Log = Callable[..., None]


@dataclass
class Job:
    result: StoryResult
    rows: list[dict]
    sig: str

    @property
    def story(self) -> Derived:
        return self.result.story


class SourceRemoved(RuntimeError):
    pass


def cluster_label(sid: str) -> str:
    """The UI's short cluster id (demo clusterId: 'c-' + first 4 hex of FNV-1a)."""
    h = 2166136261
    for ch in sid:
        h = ((h ^ ord(ch)) * 16777619) & 0xFFFFFFFF
    return "c-" + format(h, "x")[:4]


async def options(llm: LLM, cfg: Config, settings: dict) -> ExtractOptions:
    st = await llm.chat.status()
    if not st.ok:
        raise LLMUnavailable(f"chat server {llm.chat.base} is {st.state}" + (f": {st.error}" if st.error else ""))
    parallel = st.slots or cfg.chat.parallel
    return ExtractOptions(model=st.model or cfg.chat.name, trunc=int(settings.get("trunc", 1000)),
                          max_tokens=cfg.chat.max_tokens, temperature=cfg.chat.temperature, seed=cfg.chat.seed,
                          no_think=cfg.chat.no_think, slot_ctx=st.n_ctx or cfg.chat.ctx // max(1, parallel),
                          parallel=parallel, embed_model=cfg.embed.name)


def chosen_articles(c: sqlite3.Connection, d: Derived, feeds: dict[str, Feed], hint: set[str],
                    embed_model: str) -> tuple[list[Article], list[str]]:
    """What one extraction of `d` reads (extract.pick_articles), using the saved article vectors."""
    return pick_articles(d, feeds, hint, embed.load(c, embed_model, [a.id for a in d.arts]))


def paywall_hint(db: Database) -> set[str]:
    return set(json.loads(repo.meta_get(db.conn, "paywall_hint") or "[]"))


async def do_extract(db: Database, llm: LLM, opt: ExtractOptions, stories: list[Derived], feeds: dict[str, Feed],
                     run_id: int | None, log: Log, progress: Callable[[float], None] = lambda f: None) -> list[Job]:
    hint = paywall_hint(db)
    names = {f.id: f.name for f in feeds.values()}
    folders = {f.id: f.name for f in repo.list_folders(db.conn)}
    system_tokens = len(await llm.chat.tokenize(prompts.active().SYSTEM))
    sem = asyncio.Semaphore(max(1, opt.parallel))
    jobs: list[Job] = []
    trunc = ctxcut = cutoff = 0
    for i, d in enumerate(stories):
        picks, skipped = chosen_articles(db.conn, d, feeds, hint, opt.embed_model)
        cid = cluster_label(d.id)
        title = esc(d.title[:44]) + ("…" if len(d.title) > 44 else "")
        if not picks:
            log(f"skip {cid} “{title}” · only coverage-only feeds (paywalled or video)")
            continue
        ars = await extract_story(llm.chat, d, picks, names, opt, system_tokens, sem,
                                  saved=lambda key: repo.model_output(db.conn, key))
        with db.tx() as c:
            for ar in ars:
                if ar.reused:
                    continue
                record_call(c, run_id, d.id, ar, opt.model)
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
            jobs.append(Job(sr, sr.rows(), signature(picks)))
        progress((i + 1) / max(1, len(stories)))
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


async def do_diff(db: Database, llm: LLM, jobs: list[Job], run_id: int | None, model: str, log: Log,
                  on_demand: bool = False) -> dict[str, int]:
    tot = {"shared": 0, "unique": 0, "claims": 0}
    embed_ok = True
    for j in list(jobs):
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
        with db.tx() as c:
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
    log(f"fact-level embed + diff: {tot['shared']} shared, {tot['unique']} unique, {tot['claims']} attributed claims")
    return tot


async def extract_now(db: Database, llm: LLM, cfg: Config, settings: dict, d: Derived, feeds: list[Article] | list,
                      log: Log) -> list[Job]:
    """On-demand extraction of one story (does not count toward the daily cap)."""
    opt = await options(llm, cfg, settings)
    fmap = {f.id: f for f in feeds}
    jobs = await do_extract(db, llm, opt, [d], fmap, None, log)
    extracted = bool(jobs)
    do_verify(db, jobs, None, log)
    await do_diff(db, llm, jobs, None, opt.model, log, on_demand=True)
    if extracted and not jobs:
        raise SourceRemoved("a source was removed while this story was being extracted; nothing was saved")
    return jobs
