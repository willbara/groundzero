"""What each model file has measured on this machine's own runs (Settings → Model, beside each file).

Every extract and embed call is recorded in llm_calls with the file served, whether it ran on the CPU or the GPU, the
context it ran with and (for the chat model) whether it was let think. Verification adds how many of the facts it gave
had their quote found, and a run's end adds the server's memory. `stats` turns the newest calls of each file into the
numbers the page shows. Nothing here is a benchmark: it is what your articles took, so it changes with your hardware,
feeds and settings.
"""
from __future__ import annotations

import re
import sqlite3
import statistics
import subprocess
from pathlib import Path

from . import servers
from .config import ROOT, Config, _p
from .modelfiles import FOLDERS

WINDOW = 200     # the newest calls of a file and setup that its numbers are taken from
ROLE_OF = {"extract": "chat", "embed": "embed"}


def served_file(cfg: Config, role: str, reported: str | None = None) -> str:
    """The model file the role's server runs: the name it reports when that is a file of the folder (a server started
    on the real file), else the file the role's link names now (the link's own name when it can't be read)."""
    link = _p(cfg.chat.model if role == "chat" else cfg.embed.model)
    if reported and (link.parent / FOLDERS[role] / f"{reported}.gguf").is_file():
        return f"{reported}.gguf"
    try:
        return link.resolve(strict=True).name
    except OSError:
        return link.name


def serving(cfg: Config, role: str, reported: str | None = None) -> dict:
    """How the role's server runs now: its file, CPU or GPU, context and, for chat, whether reasoning is on."""
    out = {"file": served_file(cfg, role, reported), "profile": servers.Servers(cfg).profile(role),
           "ctx": cfg.chat.ctx if role == "chat" else cfg.embed.ctx}
    if role == "chat":
        out["reasoning"] = servers.reasoning_on()
    return out


def _pid_on_port(url: str) -> int | None:
    """The process listening on a local server's port (`ss`), for servers neither systemd nor llama.sh started."""
    host, _, port = url.removeprefix("http://").removeprefix("https://").partition("/")[0].rpartition(":")
    if host not in ("127.0.0.1", "localhost", "[::1]") or not port.isdigit():
        return None
    try:
        out = subprocess.run(["ss", "-H", "-ltnp", f"sport = :{port}"], capture_output=True, text=True, timeout=5,
                             check=False).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.search(r"pid=(\d+)", out)
    return int(m.group(1)) if m else None


def _server_pid(cfg: Config, role: str) -> int | None:
    u = servers.Servers(cfg).unit(role)
    if u and u.pid:
        return u.pid
    try:                                              # a server started by hand (scripts/llama.sh start)
        return int((ROOT / "data" / "run" / f"{role}.pid").read_text().strip())
    except (OSError, ValueError):
        return _pid_on_port(cfg.chat.url if role == "chat" else cfg.embed.url)


def memory(cfg: Config, role: str) -> dict | None:
    """The model server's peak resident memory since it started and the part of it that isn't the model file's pages, in
    MB, read from the process. None when the server isn't a local process this app can see."""
    pid = _server_pid(cfg, role)
    if not pid:
        return None
    try:
        if not (Path("/proc") / str(pid) / "comm").read_text().startswith("llama-server"):
            return None
        status = (Path("/proc") / str(pid) / "status").read_text()
    except OSError:
        return None
    kb = {}
    for line in status.splitlines():
        k, _, v = line.partition(":")
        if k in ("VmHWM", "RssAnon") and v.split():
            kb[k] = int(v.split()[0])
    if "VmHWM" not in kb:
        return None
    return {"peak_mb": round(kb["VmHWM"] / 1024), "anon_mb": round(kb.get("RssAnon", 0) / 1024)}


def stats(c: sqlite3.Connection, cfg: Config) -> dict[tuple[str, str], dict]:
    """Per (role, file name): the numbers for the setup (CPU or GPU, reasoning) it last ran as."""
    by_name = {m.name: f for f, m in cfg.embed_models.items() if m.name}
    groups: dict[tuple, list] = {}
    # each file's and setup's newest WINDOW calls, so a busy file doesn't push another one's out
    for r in c.execute(
            "SELECT * FROM (SELECT id, kind, file, model, profile, reasoning, items, prompt_ms, gen_ms, prompt_tokens, "
            "completion_tokens, ok, proposed, verified, peak_mb, anon_mb, ctx, at, ROW_NUMBER() OVER (PARTITION BY kind, "
            "COALESCE(file, model, ''), COALESCE(profile, ''), COALESCE(reasoning, 0) ORDER BY id DESC) AS n "
            "FROM llm_calls WHERE kind IN ('extract','embed')) WHERE n <= ? ORDER BY id DESC", (WINDOW,)):
        role = ROLE_OF[r["kind"]]
        # a call from before files were recorded names its model: the file less .gguf (chat), or the vector cache name
        file = r["file"] or (by_name.get(r["model"]) if role == "embed" else
                             r["model"] + ".gguf" if r["model"] and r["model"] != "chat" else None)
        if file:
            groups.setdefault((role, file, r["profile"] or "", bool(r["reasoning"])), []).append(r)
    latest: dict[tuple[str, str], tuple] = {}
    for key, rows in groups.items():
        if (key[0], key[1]) not in latest or rows[0]["id"] > latest[(key[0], key[1])][1][0]["id"]:
            latest[(key[0], key[1])] = (key, rows)
    return {k: _summary(key, rows) for k, (key, rows) in latest.items()}


def _share(part: float, whole: float) -> float | None:
    return 100 * part / whole if whole else None


def _summary(key: tuple, rows: list) -> dict:
    role, _, profile, reasoning = key
    good = [r for r in rows if r["ok"]]
    withmem = [r for r in rows if r["peak_mb"] is not None]
    out = {"profile": profile, "reasoning": reasoning, "calls": len(rows), "failed": len(rows) - len(good),
           "failed_pct": _share(len(rows) - len(good), len(rows)), "last": rows[0]["at"],
           "peak_mb": max((r["peak_mb"] for r in withmem), default=None),
           "anon_mb": withmem[0]["anon_mb"] if withmem else None, "ctx": next((r["ctx"] for r in rows if r["ctx"]), None)}
    if role == "chat":
        timed = [r for r in good if (r["prompt_ms"] or 0) + (r["gen_ms"] or 0) > 0]
        secs = sorted(((r["prompt_ms"] or 0) + (r["gen_ms"] or 0)) / 1000 for r in timed)
        gen_ms = sum(r["gen_ms"] or 0 for r in timed)
        prompt_ms = sum(r["prompt_ms"] or 0 for r in timed)
        scored = [r for r in good if r["proposed"] is not None]
        proposed = sum(r["proposed"] for r in scored)
        out.update(articles=len(good),
                   sec_per_article=statistics.median(secs) if secs else None,
                   sec_slowest=secs[min(len(secs) - 1, int(len(secs) * 0.9))] if secs else None,
                   tok_per_s=sum(r["completion_tokens"] or 0 for r in timed) / (gen_ms / 1000) if gen_ms else None,
                   prompt_tok_per_s=sum(r["prompt_tokens"] or 0 for r in timed) / (prompt_ms / 1000) if prompt_ms else None,
                   verified_pct=_share(sum(r["verified"] or 0 for r in scored), proposed),
                   facts_per_article=sum(r["verified"] or 0 for r in scored) / len(scored) if scored else None)
    else:
        batches = [r for r in good if r["items"] and r["prompt_ms"]]
        ms = sum(r["prompt_ms"] for r in batches)
        out.update(articles=sum(r["items"] for r in batches),
                   articles_per_s=sum(r["items"] for r in batches) / (ms / 1000) if ms else None)
    return out
