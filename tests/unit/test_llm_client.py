from __future__ import annotations

import pytest
from fakellama import FakeLlama

from gz.llm.client import LlamaClient, LLMError, LLMUnavailable


@pytest.fixture
def fake():
    return FakeLlama()


@pytest.fixture
async def client(fake):
    c = LlamaClient("http://chat.test", 5, transport=fake.transport())
    yield c
    await c.aclose()


async def test_status_ok_loading_down(fake, client):
    st = await client.status()
    assert (st.ok, st.state, st.model, st.n_ctx, st.slots) == (True, "ok", "fake-model", 4096, 1)
    assert st.latency_ms is not None
    fake.loading = True
    assert (await client.status()).state == "loading"
    fake.up = False
    st = await client.status()
    assert (st.ok, st.state) == (False, "down")


async def test_truncate_by_tokens(client):
    text = " ".join(f"w{i}" for i in range(100))
    out, n, cut = await client.truncate(text, 10)
    assert (n, cut) == (100, True) and out.split() == [f"w{i}" for i in range(10)]
    out, n, cut = await client.truncate("short text", 10)
    assert (out, n, cut) == ("short text", 2, False)


async def test_chat_schema_params_and_think_strip(fake, client):
    fake.chat_replies = ['<think>hmm</think>\n{"facts": [{"t": "x"}]}']
    r = await client.chat([{"role": "user", "content": "hi there"}], schema={"type": "object"}, max_tokens=300)
    assert r.data == {"facts": [{"t": "x"}]} and "<think>" not in r.content
    body = fake.calls[-1][1]
    assert body["response_format"]["type"] == "json_schema" and body["cache_prompt"] is True
    assert body["chat_template_kwargs"] == {"enable_thinking": False} and body["max_tokens"] == 300
    assert r.timings.prompt_tokens == 2 and r.timings.gen_ms == 40.0


async def test_chat_retries_once_then_fails(fake, client):
    fake.chat_replies = [{"status": 500}, '{"facts": []}']
    assert (await client.chat([{"role": "user", "content": "x"}], schema={})).data == {"facts": []}
    fake.chat_replies = [{"status": 500}, {"status": 500}]
    with pytest.raises(LLMError):
        await client.chat([{"role": "user", "content": "x"}], schema={})
    fake.chat_replies = [{"status": 400}]
    with pytest.raises(LLMError):
        await client.chat([{"role": "user", "content": "x"}])
    assert fake.count("chat") == 5


async def test_invalid_json_is_an_error(fake, client):
    fake.chat_replies = ["not json"]
    with pytest.raises(LLMError, match="invalid JSON"):
        await client.chat([{"role": "user", "content": "x"}], schema={})


async def test_embed_and_unreachable(fake, client):
    vecs, _ = await client.embed(["a b c", "d e f"])
    assert len(vecs) == 2 and len(vecs[0]) == 256
    fake.up = False
    with pytest.raises(LLMUnavailable):
        await client.embed(["x"])
