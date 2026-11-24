"""Opt-in: talks to the real llama-server processes from config/models.toml. `uv run pytest -m llm`"""
from __future__ import annotations

import pytest

from gz.config import get_config
from gz.llm.client import LlamaClient

pytestmark = pytest.mark.llm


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


async def test_embeddings(embedc):
    vecs, _ = await embedc.embed(["passage: Orvane reinstates chief designer Mara Quint", "passage: Quint returns to Orvane",
                                  "passage: Storm floods Alder Falls farms"], get_config().embed.name)
    import numpy as np
    m = np.array(vecs)
    m /= np.linalg.norm(m, axis=1, keepdims=True)
    assert m[0] @ m[1] > m[0] @ m[2]
