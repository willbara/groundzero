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


def make(tmp_path, handler=None, loose=False):
    """models/ with the layout the app keeps: a folder per role and a link to each active file. `loose` is the layout
    before the folders: every file beside the links."""
    models = tmp_path / "models"
    chat, embedding = (models, models) if loose else (models / "chat", models / "embedding")
    for d in {chat, embedding}:
        d.mkdir(parents=True, exist_ok=True)
    for d, name, arch in ((chat, TESTED["chat"], "qwen35"), (chat, "Other-3B-Q8_0.gguf", "llama"),
                          (embedding, TESTED["embed"], "bert"), (embedding, "bge-small-Q8_0.gguf", "bert")):
        (d / name).write_bytes(gguf(arch))
    prefix = lambda d: "" if loose else f"{d.name}/"  # noqa: E731
    (models / "chat.gguf").symlink_to(prefix(chat) + TESTED["chat"])
    (models / "embed.gguf").symlink_to(prefix(embedding) + TESTED["embed"])
    transport = httpx.MockTransport(handler) if handler else None
    return ModelFiles(Config(), transport=transport, root=tmp_path), models


def test_lists_each_folders_files_with_what_is_active_and_leaves_links_out(tmp_path):
    m, _ = make(tmp_path)
    d = m.listing()
    chat, embed = d["roles"]["chat"], d["roles"]["embed"]
    assert chat["folder"] == "models/chat" and embed["folder"] == "models/embedding"
    by = {f["name"]: f for f in chat["files"]}
    assert set(by) == {TESTED["chat"], "Other-3B-Q8_0.gguf"}
    assert {f["name"] for f in embed["files"]} == {TESTED["embed"], "bge-small-Q8_0.gguf"}
    assert by[TESTED["chat"]]["arch"] == "qwen35" and by[TESTED["chat"]]["active"] and by[TESTED["chat"]]["tested"]
    assert not by["Other-3B-Q8_0.gguf"]["active"] and by["Other-3B-Q8_0.gguf"]["quant"] == "Q8_0"
    assert chat["active"] == TESTED["chat"] and embed["active"] == TESTED["embed"] and d["disk"]["free"] > 0


def test_files_loose_in_models_are_filed_into_their_folders(tmp_path):
    m, models = make(tmp_path, loose=True)
    assert sorted(x.name for x in (models / "chat").iterdir()) == sorted([TESTED["chat"], "Other-3B-Q8_0.gguf"])
    assert sorted(x.name for x in (models / "embedding").iterdir()) == sorted([TESTED["embed"], "bge-small-Q8_0.gguf"])
    assert not [x for x in models.iterdir() if x.suffix == ".gguf" and not x.is_symlink()]
    assert (models / "chat.gguf").resolve() == (models / "chat" / TESTED["chat"]).resolve()
    assert (models / "embed.gguf").resolve() == (models / "embedding" / TESTED["embed"]).resolve()
    assert m.active() == {"chat": TESTED["chat"], "embed": TESTED["embed"]}
    assert m.tidy() == []                                            # nothing left to move the second time


def test_quant_is_read_from_the_name():
    assert quant("Qwen3.5-4B-Q4_K_M.gguf") == "Q4_K_M"
    assert quant("Unsloth-Qwen3.5-9B-UD-Q4_K_XL.gguf") == "UD-Q4_K_XL"
    assert quant("model-bf16.gguf") == "BF16" and quant("plain.gguf") == ""


def test_switching_a_model_repoints_its_link_only(tmp_path):
    m, models = make(tmp_path)
    assert m.activate("chat", "Other-3B-Q8_0.gguf") == TESTED["chat"]
    assert (models / "chat.gguf").is_symlink() and (models / "chat.gguf").resolve().name == "Other-3B-Q8_0.gguf"
    assert m.active()["embed"] == TESTED["embed"]
    for bad in ("../secrets.gguf", "chat.gguf", "missing.gguf", "x.bin", "bge-small-Q8_0.gguf"):
        with pytest.raises(Refused):
            m.activate("chat", bad)                                  # not in the chat folder
    with pytest.raises(Refused, match="role"):
        m.activate("images", "Other-3B-Q8_0.gguf")


def test_switching_the_embedding_model_gives_the_embedder_its_own_name(tmp_path):
    m, models = make(tmp_path)
    m.cfg.use_embed_file(TESTED["embed"])
    assert (m.cfg.embed.name, m.cfg.embed.query_prefix) == ("multilingual-e5-small-spm", "query: ")   # its entry
    assert m.activate("embed", "bge-small-Q8_0.gguf") == TESTED["embed"]
    assert (models / "embed.gguf").resolve().name == "bge-small-Q8_0.gguf"
    assert m.cfg.embed.name == "bge-small-Q8_0" and m.cfg.embed.pooling == "mean" and m.cfg.embed.query_prefix == ""
    with pytest.raises(Refused):
        m.activate("embed", "Other-3B-Q8_0.gguf")                    # a chat file is not in the embedding folder


def test_an_embedding_file_cannot_be_the_chat_model(tmp_path):
    m, models = make(tmp_path)
    (models / "chat" / "Misfiled-bert.gguf").write_bytes(gguf("bert"))
    with pytest.raises(Refused, match="embedding model"):
        m.activate("chat", "Misfiled-bert.gguf")


def test_a_model_in_use_isnt_deleted(tmp_path):
    m, models = make(tmp_path)
    with pytest.raises(Refused, match="chat"):
        m.delete("chat", TESTED["chat"])
    with pytest.raises(Refused, match="embed"):
        m.delete("embed", TESTED["embed"])
    m.delete("chat", "Other-3B-Q8_0.gguf")
    m.delete("embed", "bge-small-Q8_0.gguf")
    assert not (models / "chat" / "Other-3B-Q8_0.gguf").exists() and not (models / "embedding" / "bge-small-Q8_0.gguf").exists()
    with pytest.raises(Refused):
        m.delete("chat", "../models/chat.gguf")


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
    files = asyncio.run(m.hf_files("someone/New-GGUF", "embed"))
    assert [f["name"] for f in files] == ["New-1B-Q4_K_M.gguf"] and files[0]["size"] == len(GGUF)
    with pytest.raises(Refused):
        asyncio.run(m.hf_files("not a repo"))


def fetch(m, path="New-1B-Q4_K_M.gguf", role="chat"):
    async def go():
        d = m.download("someone/New-GGUF", path, role)
        await d.task
        return d
    return asyncio.run(go())


def test_a_download_is_checked_before_it_lands(tmp_path):
    m, models = make(tmp_path, hub(GGUF))
    d = fetch(m)
    assert d.state == "done" and d.done == len(GGUF) and (models / "chat" / "New-1B-Q4_K_M.gguf").read_bytes() == GGUF
    assert not list(models.rglob(".*.part"))
    with pytest.raises(Refused, match="already"):
        m.download("someone/New-GGUF", "New-1B-Q4_K_M.gguf")
    e = fetch(m, role="embed")                                       # the same name may be in the other folder
    assert e.state == "done" and (models / "embedding" / "New-1B-Q4_K_M.gguf").exists()


@pytest.mark.parametrize("body,sha,why", [(GGUF, "0" * 64, "checksum"), (b"<html>nope</html>", None, "GGUF")])
def test_a_bad_download_is_thrown_away(tmp_path, body, sha, why):
    m, models = make(tmp_path, hub(body, sha))
    d = fetch(m)
    assert d.state == "failed" and why in d.error
    assert not (models / "chat" / "New-1B-Q4_K_M.gguf").exists() and not list(models.rglob(".*.part"))


def test_names_outside_models_are_refused(tmp_path):
    m, _ = make(tmp_path, hub(GGUF))
    for repo, path in (("someone/x", "../../etc/passwd.gguf"), ("someone/x", "/abs.gguf"), ("bad repo", "a.gguf")):
        with pytest.raises(Refused):
            m.download(repo, path)
    json.dumps(m.listing())  # what the page reads stays plain data


def test_the_listing_carries_what_each_file_measured(tmp_path):
    m, _ = make(tmp_path)
    d = m.listing({("chat", TESTED["chat"]): {"articles": 12, "sec_per_article": 4.2}})
    by = {f["name"]: f["perf"] for f in d["roles"]["chat"]["files"]}
    assert by[TESTED["chat"]]["articles"] == 12 and by["Other-3B-Q8_0.gguf"] is None


def test_a_file_with_no_entry_gets_its_own_cache_name_and_defaults():
    cfg = Config()
    cfg.use_embed_file("new-embed-Q8_0.gguf")
    assert (cfg.embed.name, cfg.embed.pooling, cfg.embed.ctx, cfg.embed.batch) == ("new-embed-Q8_0", "mean", 512, 16)
    assert cfg.embed.query_prefix == cfg.embed.passage_prefix == ""
    cfg.use_embed_file(TESTED["embed"])                                  # the tested model has its entry
    assert (cfg.embed.name, cfg.embed.passage_prefix) == ("multilingual-e5-small-spm", "passage: ")


def test_tidy_leaves_alone_what_it_cannot_place(tmp_path):
    models = tmp_path / "models"
    (models / "chat").mkdir(parents=True)
    elsewhere = tmp_path / "lm-studio"
    elsewhere.mkdir()
    (elsewhere / "Outside.gguf").write_bytes(gguf("llama"))
    (models / "chat.gguf").symlink_to(elsewhere / "Outside.gguf")      # a link to a file outside models/
    (models / "embed.gguf").symlink_to("Missing.gguf")                 # a link to nothing
    (models / "Dupe.gguf").write_bytes(gguf("llama"))
    (models / "chat" / "Dupe.gguf").write_bytes(gguf("qwen"))          # the name is taken in its folder
    (models / ".Half.gguf.part").write_bytes(b"GGUF")                  # a download in progress
    (models / "notes.txt").write_text("keep")
    m = ModelFiles(Config(), root=tmp_path)
    assert (models / "chat.gguf").resolve() == (elsewhere / "Outside.gguf").resolve()
    assert (models / "embed.gguf").is_symlink() and not (models / "embed.gguf").exists()
    assert (models / "Dupe.gguf").exists() and gguf("qwen") == (models / "chat" / "Dupe.gguf").read_bytes()
    assert (models / ".Half.gguf.part").exists() and (models / "notes.txt").exists()
    assert m.active() == {"chat": None, "embed": None}                 # nothing in the folders is in use
