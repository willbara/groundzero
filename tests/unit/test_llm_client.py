from __future__ import annotations

import pytest
from fakellama import FakeLlama

from gz.llm.client import LlamaClient, LLMError, LLMUnavailable, salvage_json
from gz.llm.prompts import v1
from gz.llm.schema import clean_items, clip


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


async def test_chat_strips_nemotron_channel_block(fake, client):
    fake.chat_replies = ['<|channel>thought\nlist the facts first\n<channel|>{"facts": [{"t": "x"}]}']
    r = await client.chat([{"role": "user", "content": "hi there"}], schema={"type": "object"})
    assert r.data == {"facts": [{"t": "x"}]} and "<|channel>" not in r.content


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


def test_salvage_keeps_complete_facts_only():
    cut = '{"facts": [{"kind": "fact", "text": "a", "quote": "b"}, {"kind": "claim", "text": "c", "quote": "d and then it'
    assert salvage_json(cut) == {"facts": [{"kind": "fact", "text": "a", "quote": "b"}]}
    assert salvage_json('{"facts": [{"kind": "fact", "text": "a", "qu') is None
    assert salvage_json("") is None


async def test_output_cut_by_max_tokens_keeps_complete_facts(fake, client):
    """A reply that hit max_tokens mid-fact used to fail the whole article; now the finished facts are kept."""
    cut = '{"facts": [{"kind": "fact", "text": "a", "quote": "b", "who": "", "label": "", "value": ""}, {"kind": "fa'
    fake.chat_replies = [{"content": cut, "finish_reason": "length"}]
    r = await client.chat([{"role": "user", "content": "x"}], schema={"type": "object"})
    assert r.salvaged and r.finish_reason == "length" and len(r.data["facts"]) == 1
    fake.chat_replies = [{"content": cut[:40], "finish_reason": "length"}]
    with pytest.raises(LLMError, match="finish=length"):
        await client.chat([{"role": "user", "content": "x"}], schema={"type": "object"})
    # bad JSON that is not a length cut is still an error, not something to guess at
    fake.chat_replies = ['{"facts": [{"kind": "fact"}, {"ki']
    with pytest.raises(LLMError, match="invalid JSON"):
        await client.chat([{"role": "user", "content": "x"}], schema={"type": "object"})


async def test_schema_requests_disable_reasoning_split(fake, client):
    """llama.cpp otherwise moves schema-request text into `reasoning_content` and returns empty content."""
    fake.chat_replies = ['{"a": 1}']
    await client.chat([{"role": "user", "content": "x"}], schema={"type": "object"})
    assert fake.calls[-1][1]["reasoning_format"] == "none"


async def test_with_thinking_on_the_thinking_stays_apart_from_the_answer(fake, client):
    """A thinking model's `content` is then the JSON alone; its thinking goes to `reasoning_content`."""
    fake.chat_replies = ['{"a": 1}']
    res = await client.chat([{"role": "user", "content": "x"}], schema={"type": "object"}, no_think=False)
    body = fake.calls[-1][1]
    assert "reasoning_format" not in body and "chat_template_kwargs" not in body and res.data == {"a": 1}


def test_clean_items_clip_dedupe_cap():
    long = "word " * 80
    items = clean_items({"facts": [
        {"kind": "fact", "text": "t1", "quote": long, "who": "", "label": "", "value": ""},
        {"kind": "fact", "text": "t2", "quote": "  WORD   word " * 1 + "word " * 79, "who": "", "label": "", "value": ""},  # repeat
        *({"kind": "fact", "text": f"t{i}", "quote": f"q{i}", "who": "", "label": "", "value": ""} for i in range(10))]})
    assert len(items) == v1.MAX_FACTS and items[0]["text"] == "t1"
    q = items[0]["quote"]
    assert len(q) <= v1.MAX_QUOTE_CHARS and long.startswith(q) and not q.endswith(" ")
    assert clip("short", 10) == "short" and clip("alpha beta gamma", 8) == "alpha"


async def test_embed_and_unreachable(fake, client):
    vecs, _ = await client.embed(["a b c", "d e f"])
    assert len(vecs) == 2 and len(vecs[0]) == 256
    fake.up = False
    with pytest.raises(LLMUnavailable):
        await client.embed(["x"])
