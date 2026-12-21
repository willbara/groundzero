"""The chat model on an OpenAI-compatible server (gz/llm/api.py)."""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import httpx
import pytest
from fakeapi import KEY, FakeApi
from pydantic import ValidationError

from gz.config import ChatApiCfg, place_of
from gz.llm import api as api_module
from gz.llm.api import ApiChat
from gz.llm.client import LLMError
from gz.pipeline.groupcheck import SCHEMA

MSGS = [{"role": "system", "content": "Say it."}, {"role": "user", "content": "x"}]


def client(fake: FakeApi, key: str | None = KEY, **over) -> ApiChat:
    return ApiChat(ChatApiCfg(url="https://api.test/v1", model="some-model", key=key, **over), transport=fake.transport())


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    waits = []

    async def sleep(s):
        waits.append(s)
    # only this module's: a server still closing in another thread would spin on a sleep that doesn't
    monkeypatch.setattr(api_module, "asyncio", SimpleNamespace(sleep=sleep))
    return waits


async def test_a_call_sends_the_token_and_only_standard_fields():
    fake = FakeApi()
    r = await client(fake).chat(MSGS, schema=SCHEMA, max_tokens=300)
    assert r.data == {"facts": []}
    body = fake.calls[0]
    assert body["model"] == "some-model" and body["max_tokens"] == 300 and body["messages"] == MSGS
    assert body["response_format"]["json_schema"]["schema"] == SCHEMA


async def test_a_server_that_needs_no_key_gets_no_header():
    fake = FakeApi(key="")
    c = client(fake, key=None)
    assert "authorization" not in c.http.headers
    assert (await c.chat(MSGS, schema=SCHEMA)).data == {"facts": []}


async def test_a_refused_key_is_said_without_repeating_it():
    fake = FakeApi(key="another")
    c = client(fake)
    with pytest.raises(LLMError) as e:
        await c.chat(MSGS)
    assert "refused the token" in str(e.value) and KEY not in str(e.value)
    st = await c.status()
    assert not st.ok and "token" in st.error and KEY not in str(st.as_dict())


async def test_an_error_that_repeats_the_key_is_cleaned():
    fake = FakeApi()
    fake.queue = [(404, f"no such model for {KEY}", {})]
    with pytest.raises(LLMError) as e:
        await client(fake).chat(MSGS)
    assert "404" in str(e.value) and KEY not in str(e.value)


async def test_fields_the_server_refuses_are_left_out_from_then_on():
    fake = FakeApi()
    fake.refuse = [
        lambda b: "Use 'max_completion_tokens' instead of 'max_tokens'." if "max_tokens" in b else None,
        lambda b: "'temperature' does not support 0.1 with this model." if "temperature" in b else None,
        lambda b: "Invalid schema: 'maxItems' is not permitted." if "maxItems" in str(b.get("response_format")) else None,
    ]
    c = client(fake)
    # two at once: the one that is told second must adapt too
    await asyncio.gather(*(c.chat(MSGS, schema=SCHEMA, max_tokens=300) for _ in range(2)))
    for b in fake.calls:
        assert b["max_completion_tokens"] == 300 and "temperature" not in b
        assert b["response_format"]["json_schema"]["schema"]["required"] == ["fact", "state_it"]
    fake.refuse.append(lambda b: pytest.fail("asked in the refused form again") if "max_tokens" in b else None)
    await c.session().chat(MSGS, schema=SCHEMA)


async def test_without_schema_support_the_schema_is_asked_for_in_words():
    fake = FakeApi()
    fake.refuse = [lambda b: "response_format is not supported" if "response_format" in b else None]
    fake.reply = '```json\n{"facts": []}\n```'
    assert (await client(fake).chat(MSGS, schema=SCHEMA)).data == {"facts": []}
    assert "state_it" in fake.calls[0]["messages"][0]["content"] and MSGS[0]["content"] == "Say it."


async def test_another_400_is_an_error_not_a_loop():
    fake = FakeApi()
    fake.refuse = [lambda b: "the schema is wrong whatever you do"]
    with pytest.raises(LLMError, match="400"):
        await client(fake).chat(MSGS, schema=SCHEMA)


async def test_a_busy_server_is_asked_again_after_the_wait_it_names(no_waiting):
    fake = FakeApi()
    fake.queue = [(429, "slow down", {"retry-after": "7"}), (503, "busy", {}), (429, "later", {"retry-after": "9999"})]
    await client(fake).chat(MSGS)
    assert no_waiting == [7, 2, api_module.LONGEST_WAIT_S]


async def test_no_credit_left_is_not_waited_on(no_waiting):
    fake = FakeApi()
    fake.queue = [(429, '{"error": {"code": "insufficient_quota"}}', {})]
    with pytest.raises(LLMError, match="insufficient_quota"):
        await client(fake).chat(MSGS)
    assert no_waiting == []


async def test_a_model_that_thinks_is_asked_not_to():
    fake = FakeApi()
    fake.router = lambda b: '{"facts": []}' if b.get("reasoning_effort") == "none" else ("", "length")
    c = client(fake)
    assert (await c.chat(MSGS, schema=SCHEMA, max_tokens=300)).data == {"facts": []}
    await c.session().chat(MSGS, schema=SCHEMA, max_tokens=300)
    assert [b.get("reasoning_effort") for b in fake.calls] == [None, "none", "none"]
    assert {b["max_tokens"] for b in fake.calls} == {300}


async def test_thinking_beside_a_good_answer_keeps_the_answer():
    fake = FakeApi()
    fake.usage = {**fake.usage, "completion_tokens_details": {"reasoning_tokens": 50}}
    c = client(fake)
    await c.chat(MSGS)
    await c.chat(MSGS)
    assert [b.get("reasoning_effort") for b in fake.calls] == [None, "none"]


async def test_a_server_that_cannot_turn_thinking_off_gives_more_room():
    fake = FakeApi()
    fake.refuse = [lambda b: "Unsupported value: 'reasoning_effort' does not support 'none'" if "reasoning_effort" in b else None]
    fake.router = lambda b: ("", "length") if b["max_tokens"] <= 300 else '{"facts": []}'
    assert (await client(fake).chat(MSGS, schema=SCHEMA, max_tokens=300)).data == {"facts": []}


async def test_a_model_that_only_thought_gets_more_room():
    fake = FakeApi()
    fake.router = lambda b: ("", "length") if b["max_tokens"] <= 300 else '{"facts": []}'
    c = client(fake)
    assert (await c.chat(MSGS, schema=SCHEMA, max_tokens=300)).data == {"facts": []}
    assert c.tokens_out == 300  # the two wasted calls were paid for too


async def test_a_page_instead_of_an_answer_says_what_to_check():
    fake = FakeApi()
    fake.queue = [(200, "<html>", {})]
    with pytest.raises(LLMError, match="/v1"):
        await client(fake).chat(MSGS)


async def test_each_session_counts_its_own_tokens():
    fake = FakeApi()
    c = client(fake)
    a, b = c.session(2000), c.session()
    await a.chat(MSGS)
    assert (a.tokens_in, a.tokens_out, a.over_limit) == (1000, 100, False)
    await a.chat(MSGS)
    assert a.over_limit and not b.over_limit and b.tokens_in == c.tokens_in == 0


async def test_a_provider_is_rarely_asked_how_it_is():
    fake = FakeApi()
    c = client(fake)
    assert (await c.status()).ok and (await c.session().status()).ok
    assert fake.models_asked == 1
    c.forget_health()   # "Check now"
    await c.status()
    assert fake.models_asked == 2
    assert (await ApiChat(ChatApiCfg()).status()).error == "no API server is set up"


async def test_a_server_nearby_that_goes_away_is_noticed_in_seconds(monkeypatch):
    fake, now = FakeApi(), [100.0]
    monkeypatch.setattr(api_module.time, "monotonic", lambda: now[0])
    c = ApiChat(ChatApiCfg(url="http://127.0.0.1:1234/v1", model="m", key=KEY), transport=fake.transport())
    assert (await c.status()).ok
    fake.key = "now needs another"
    now[0] += 5
    st = await c.status()
    assert not st.ok and st.error == "it refused the token"


def test_an_address_without_a_path_gets_v1():
    assert ChatApiCfg(url="http://127.0.0.1:1234").url == ChatApiCfg(url="http://127.0.0.1:1234/").url == "http://127.0.0.1:1234/v1"
    assert ChatApiCfg(url="https://api.example.com/openai").url == "https://api.example.com/openai"


async def test_an_error_sent_as_200_is_not_a_connection():
    """LM Studio does this for an address it doesn't know."""
    def answer(request):
        return httpx.Response(200, json={"error": "Unexpected endpoint or method."})
    c = ApiChat(ChatApiCfg(url="http://127.0.0.1:1234/wrong", model="m"), transport=httpx.MockTransport(answer))
    st = await c.status()
    assert not st.ok and "address" in st.error
    with pytest.raises(LLMError, match="Unexpected endpoint"):
        await c.chat(MSGS)


async def test_a_server_that_wants_a_token_says_so():
    assert (await client(FakeApi(), key=None).status()).error == "it needs a token"


async def test_text_is_cut_by_length():
    cut, n, was_cut = await client(FakeApi()).truncate("abcdefghij", 2)
    assert (cut, n, was_cut) == ("abcdefgh", 3, True)


@pytest.mark.parametrize("url,where", [
    ("http://localhost:11434/v1", "here"), ("http://127.0.0.1:1234/v1", "here"), ("http://[::1]:8000/v1", "here"),
    ("http://192.168.1.20:8000/v1", "network"), ("http://gpu-box:8000/v1", "network"), ("http://nas.local/v1", "network"),
    ("http://100.80.1.2:8000/v1", "network"), ("https://api.example.com/v1", "outside"), ("https://8.8.8.8/v1", "outside")])
def test_where_a_server_is(url, where):
    assert place_of(url) == where and ChatApiCfg(url=url + "/").url == url


@pytest.mark.parametrize("url", ["http://api.example.com/v1", "http://8.8.8.8/v1", "https://me:secret@api.example.com/v1",
                                 "https://api.example.com/v1?key=secret", "api.example.com/v1", "file:///etc/passwd",
                                 "http://169.254.169.254/v1"])
def test_addresses_that_are_refused(url):
    with pytest.raises(ValidationError):
        ChatApiCfg(url=url)
