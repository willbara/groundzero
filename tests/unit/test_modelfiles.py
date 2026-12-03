"""Settings → Model's model files (gz/modelfiles.py), on a temporary models/ folder and a stand-in Hugging Face."""
from __future__ import annotations

import asyncio
import hashlib
import json
import struct

import httpx
import pytest

from gz.config import Config
from gz.modelfiles import TESTED, ModelFiles, Refused, quant

GGUF = b"GGUF" + b"\0" * 2044


def gguf(arch: str) -> bytes:
    """A header like llama.cpp writes: magic, version, counts, then general.architecture as a string."""
    key, val = b"general.architecture", arch.encode()
    return b"GGUF" + struct.pack("<IQQ", 3, 0, 1) + struct.pack("<Q", len(key)) + key + struct.pack("<IQ", 8, len(val)) + val


def make(tmp_path, handler=None):
    models = tmp_path / "models"
    models.mkdir()
    for name, arch in ((TESTED["chat"], "qwen35"), ("Other-3B-Q8_0.gguf", "llama"), (TESTED["embed"], "bert"), ("bge-small-Q8_0.gguf", "bert")):
        (models / name).write_bytes(gguf(arch))
    (models / "chat.gguf").symlink_to(TESTED["chat"])
    (models / "embed.gguf").symlink_to(TESTED["embed"])
    transport = httpx.MockTransport(handler) if handler else None
    return ModelFiles(Config(), transport=transport, root=tmp_path), models


def test_lists_files_with_their_roles_and_leaves_links_out(tmp_path):
    m, _ = make(tmp_path)
    d = m.listing()
    by = {f["name"]: f for f in d["files"]}
    assert set(by) == {TESTED["chat"], "Other-3B-Q8_0.gguf", TESTED["embed"], "bge-small-Q8_0.gguf"}
    assert by[TESTED["chat"]]["arch"] == "qwen35" and not by[TESTED["chat"]]["embedder"] and by["bge-small-Q8_0.gguf"]["embedder"]
    assert by[TESTED["chat"]]["roles"] == ["chat"] and by[TESTED["chat"]]["tested"] == ["chat"]
    assert by["Other-3B-Q8_0.gguf"]["roles"] == [] and by["Other-3B-Q8_0.gguf"]["quant"] == "Q8_0"
    assert d["active"] == {"chat": TESTED["chat"], "embed": TESTED["embed"]} and d["disk"]["free"] > 0


def test_quant_is_read_from_the_name():
    assert quant("Qwen3.5-4B-Q4_K_M.gguf") == "Q4_K_M"
    assert quant("Unsloth-Qwen3.5-9B-UD-Q4_K_XL.gguf") == "UD-Q4_K_XL"
    assert quant("model-bf16.gguf") == "BF16" and quant("plain.gguf") == ""


def test_switching_the_chat_model_repoints_its_link_only(tmp_path):
    m, models = make(tmp_path)
    assert m.activate("chat", "Other-3B-Q8_0.gguf") == TESTED["chat"]
    assert (models / "chat.gguf").is_symlink() and (models / "chat.gguf").resolve().name == "Other-3B-Q8_0.gguf"
    assert m.active()["embed"] == TESTED["embed"]
    with pytest.raises(Refused, match="embedding"):
        m.activate("embed", "Other-3B-Q8_0.gguf")
    for bad in ("../secrets.gguf", "chat.gguf", "missing.gguf", "x.bin", "bge-small-Q8_0.gguf"):
        with pytest.raises(Refused):
            m.activate("chat", bad)


def test_a_model_in_use_isnt_deleted(tmp_path):
    m, models = make(tmp_path)
    with pytest.raises(Refused, match="chat"):
        m.delete(TESTED["chat"])
    m.delete("Other-3B-Q8_0.gguf")
    assert not (models / "Other-3B-Q8_0.gguf").exists()
    with pytest.raises(Refused):
        m.delete("../models/chat.gguf")


def hub(body: bytes, sha: str | None = None, status: int = 200):
    def handler(req: httpx.Request) -> httpx.Response:
        if "/api/models/" in req.url.path:
            return httpx.Response(200, json=[
                {"type": "file", "path": "New-1B-Q4_K_M.gguf", "size": 99, "lfs": {"size": len(body)}},
                {"type": "file", "path": "mmproj-F16.gguf", "size": 5},
                {"type": "file", "path": "README.md", "size": 5}])
        return httpx.Response(status, content=body, headers={"x-linked-etag": f'"{sha or hashlib.sha256(body).hexdigest()}"',
                                                             "x-linked-size": str(len(body))})
    return handler


def test_hugging_face_lists_only_model_files(tmp_path):
    m, _ = make(tmp_path, hub(GGUF))
    files = asyncio.run(m.hf_files("someone/New-GGUF"))
    assert [f["name"] for f in files] == ["New-1B-Q4_K_M.gguf"] and files[0]["size"] == len(GGUF)
    with pytest.raises(Refused):
        asyncio.run(m.hf_files("not a repo"))


def fetch(m, path="New-1B-Q4_K_M.gguf"):
    async def go():
        d = m.download("someone/New-GGUF", path)
        await d.task
        return d
    return asyncio.run(go())


def test_a_download_is_checked_before_it_lands(tmp_path):
    m, models = make(tmp_path, hub(GGUF))
    d = fetch(m)
    assert d.state == "done" and d.done == len(GGUF) and (models / "New-1B-Q4_K_M.gguf").read_bytes() == GGUF
    assert not list(models.glob(".*.part"))
    with pytest.raises(Refused, match="already"):
        m.download("someone/New-GGUF", "New-1B-Q4_K_M.gguf")


@pytest.mark.parametrize("body,sha,why", [(GGUF, "0" * 64, "checksum"), (b"<html>nope</html>", None, "GGUF")])
def test_a_bad_download_is_thrown_away(tmp_path, body, sha, why):
    m, models = make(tmp_path, hub(body, sha))
    d = fetch(m)
    assert d.state == "failed" and why in d.error
    assert not (models / "New-1B-Q4_K_M.gguf").exists() and not list(models.glob(".*.part"))


def test_names_outside_models_are_refused(tmp_path):
    m, _ = make(tmp_path, hub(GGUF))
    for repo, path in (("someone/x", "../../etc/passwd.gguf"), ("someone/x", "/abs.gguf"), ("bad repo", "a.gguf")):
        with pytest.raises(Refused):
            m.download(repo, path)
    json.dumps(m.listing())  # what the page reads stays plain data


def test_a_benchmark_is_shown_only_for_the_prompt_in_use(tmp_path, monkeypatch):
    m, _ = make(tmp_path)
    f = tmp_path / "bench.json"
    monkeypatch.setenv("GZ_BENCH_FILE", str(f))
    row = {"file": TESTED["chat"], "profile": "cpu", "sec_per_article": 20.0, "verified_pct": 90.0, "facts_per_article": 4.0, "peak_rss_gb": 4.5}
    gpu = {**row, "file": "Other-3B-Q8_0.gguf", "profile": "gpu"}
    f.write_text(json.dumps({"prompt_version": "v1-old", "when": "20261124-1413", "rows": [row]}))
    d = m.listing()
    assert d["benchmark"] is None and all(x["bench"] is None for x in d["files"])
    f.write_text(json.dumps({"prompt_version": m.cfg.chat.prompt, "when": "20261201-2300", "rows": [row, gpu]}))
    d = m.listing()
    by = {x["name"]: x["bench"] for x in d["files"]}
    assert d["benchmark"] == {"when": "20261201-2300"} and by[TESTED["chat"]]["facts_per_article"] == 4.0
    assert by["Other-3B-Q8_0.gguf"] is None                       # GPU timings aren't shown as the CPU's
