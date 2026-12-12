"""What each model file has measured on this machine's own runs (Settings → Model, beside each file).

Every extract and embed call is recorded in llm_calls with the file served, whether it ran on the CPU or the GPU, and
(for the chat model) whether it was let think. Verification adds how many of the facts it gave had their quote found.
`stats` turns the newest calls of each file into the numbers the page shows. Nothing here is a benchmark: it is what
your articles took, so it changes with your hardware, feeds and settings.
"""
from __future__ import annotations

import sqlite3

from . import servers
from .config import Config, _p

WINDOW = 200     # the newest calls of a file and setup that its numbers are taken from
ROLE_OF = {"extract": "chat", "embed": "embed"}


def served_file(cfg: Config, role: str) -> str:
    """The model file the role's link names now (the link's own name when it can't be read)."""
    link = _p(cfg.chat.model if role == "chat" else cfg.embed.model)
    try:
        return link.resolve(strict=True).name
    except OSError:
        return link.name


def serving(cfg: Config, role: str) -> dict:
    """How the role's server runs now: its file, CPU or GPU and, for chat, whether reasoning is on."""
    out = {"file": served_file(cfg, role), "profile": servers.Servers(cfg).profile(role)}
    if role == "chat":
        out["reasoning"] = servers.reasoning_on()
    return out


def stats(c: sqlite3.Connection, cfg: Config) -> dict[tuple[str, str], dict]:
    """Per (role, file name): the numbers for the setup (CPU or GPU, reasoning) it last ran as."""
    by_name = {m.name: f for f, m in cfg.embed_models.items() if m.name}
    groups: dict[tuple, list] = {}
    for r in c.execute("SELECT kind, file, model, profile, reasoning, items, prompt_ms, gen_ms, prompt_tokens, "
                       "completion_tokens, ok, proposed, verified, at FROM llm_calls "
                       "WHERE kind IN ('extract','embed') ORDER BY id DESC LIMIT 8000"):
        role = ROLE_OF[r["kind"]]
        # a call from before files were recorded names its model: the file less .gguf (chat), or the vector cache name
        file = r["file"] or (by_name.get(r["model"]) if role == "embed" else
                             r["model"] + ".gguf" if r["model"] and r["model"] != "chat" else None)
        if not file:
            continue
        g = groups.setdefault((role, file, r["profile"] or "", bool(r["reasoning"])), [])
        if len(g) < WINDOW:
            g.append(r)
    latest: dict[tuple[str, str], tuple] = {}
    for key, rows in groups.items():
        if (key[0], key[1]) not in latest or rows[0]["at"] > latest[(key[0], key[1])][1][0]["at"]:
            latest[(key[0], key[1])] = (key, rows)
    return {k: _summary(key, rows) for k, (key, rows) in latest.items()}


def _summary(key: tuple, rows: list) -> dict:
    role, _, profile, reasoning = key
    good = [r for r in rows if r["ok"]]
    out = {"profile": profile, "reasoning": reasoning, "calls": len(rows), "failed": len(rows) - len(good),
           "last": rows[0]["at"]}
    if role == "chat":
        timed = [r for r in good if (r["prompt_ms"] or 0) + (r["gen_ms"] or 0) > 0]
        gen_ms = sum(r["gen_ms"] or 0 for r in timed)
        scored = [r for r in good if r["proposed"] is not None]
        proposed = sum(r["proposed"] for r in scored)
        out.update(articles=len(good),
                   sec_per_article=sum((r["prompt_ms"] or 0) + (r["gen_ms"] or 0) for r in timed) / len(timed) / 1000 if timed else None,
                   tok_per_s=sum(r["completion_tokens"] or 0 for r in timed) / (gen_ms / 1000) if gen_ms else None,
                   verified_pct=100 * sum(r["verified"] or 0 for r in scored) / proposed if proposed else None,
                   facts_per_article=sum(r["verified"] or 0 for r in scored) / len(scored) if scored else None)
    else:
        batches = [r for r in good if r["items"] and r["prompt_ms"]]
        ms = sum(r["prompt_ms"] for r in batches)
        out.update(articles=sum(r["items"] for r in batches),
                   articles_per_s=sum(r["items"] for r in batches) / (ms / 1000) if ms else None)
    return out

