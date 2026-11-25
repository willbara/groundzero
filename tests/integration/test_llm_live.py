"""Opt-in: talks to the real llama-server processes from config/models.toml. `uv run pytest -m llm`"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from gz.config import get_config
from gz.llm.client import LlamaClient

pytestmark = pytest.mark.llm

REFERENCE = Path(__file__).resolve().parent.parent / "golden" / "embed_reference.json"


@pytest.fixture
async def chat():
    c = LlamaClient(get_config().chat.url, 300)
    st = await c.status()
    if not st.ok:
        pytest.fail(f"chat server {c.base} is {st.state}: start it with scripts/llama.sh start chat")
    yield c
    await c.aclose()


@pytest.fixture
async def embedc():
    c = LlamaClient(get_config().embed.url, 120)
    st = await c.status()
    if not st.ok:
        pytest.fail(f"embed server {c.base} is {st.state}: start it with scripts/llama.sh start embed")
    yield c
    await c.aclose()


async def test_chat_props(chat):
    st = await chat.status()
    assert st.n_ctx and st.n_ctx >= 2048 and st.model


async def test_chat_json_schema_no_think(chat):
    schema = {"type": "object", "properties": {"answer": {"type": "string"}}, "required": ["answer"],
              "additionalProperties": False}
    r = await chat.chat([{"role": "user", "content": "Reply with the word ok."}], schema=schema, max_tokens=40)
    assert isinstance(r.data, dict) and "answer" in r.data
    assert "<think>" not in r.content and r.timings.prompt_tokens > 0 and r.timings.prompt_ms > 0


async def test_tokenize_truncate(chat):
    text = "word " * 500
    cut, n, was_cut = await chat.truncate(text, 100)
    assert was_cut and n > 100 and len(await chat.tokenize(cut)) <= 101


async def test_embeddings_match_the_reference_model(embedc):
    """A bad GGUF conversion loads and answers but maps most words to one token, so every text looks alike.
    The server must produce the official model's token ids exactly and (quantized) nearly its vectors."""
    items = json.loads(REFERENCE.read_text())["items"]
    wrong = [i["text"] for i in items if await embedc.tokenize(i["text"]) != i["tokens"][1:-1]]  # minus <s> </s>
    assert not wrong, f"{len(wrong)}/{len(items)} texts tokenize differently from the reference, e.g. {wrong[:2]}"
    vecs, _ = await embedc.embed([i["text"] for i in items], get_config().embed.name)
    got = np.array(vecs, dtype=np.float32)
    got /= np.linalg.norm(got, axis=1, keepdims=True)
    sims = (got * np.array([i["vec"] for i in items], dtype=np.float32)).sum(axis=1)
    assert sims.min() >= 0.99, f"worst match {sims.min():.4f}: {items[int(sims.argmin())]['text']}"
