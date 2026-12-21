"""The chat model on any OpenAI-compatible server: a provider's API, or Ollama, LM Studio, vLLM or llama-server running
elsewhere on this computer or network. Chat only; embeddings always use the app's own server.

It stands in for `LlamaClient`, and differs where such servers do:
  - the key, if one is set, goes in an `Authorization: Bearer` header and never into an error, a log or a reply;
  - there is no /tokenize, so article length is counted at CHARS_PER_TOKEN;
  - llama.cpp's own request fields are not sent, and a field the server refuses is left out from then on (`_learn`);
  - a model seen thinking is asked not to (the app's own runs with it off), and given more room if it does anyway;
  - a busy server (429, 5xx) is asked again after the wait it names;
  - the tokens of every call are counted, so a run can stop at a limit (`over_limit`).
"""
from __future__ import annotations

import asyncio
import copy
import json
import time

import httpx

from ..config import ChatApiCfg, place_of
from .client import LlamaClient, LLMError, LLMUnavailable, Status

CHARS_PER_TOKEN = 4
CONTEXT = 32_768       # what the prompt is fitted to: the server doesn't say, and the longest prompt is about 10,000 tokens
THINKING_ROOM = 4096   # extra output for a model that spends its limit on thinking and returns nothing
RETRIES, LONGEST_WAIT_S = 3, 30
STATUS_S, STATUS_OUTSIDE_S = 4, 300   # how long an answer about its health is reused; a provider is asked rarely
SIZE_LIMITS = {"maxItems", "minItems", "maxLength", "minLength"}  # not every server's schema support has these
FORMATS = ("no_sizes", "json_object", "no_format")  # tried in this order when the server refuses the output schema


class _Refused(LLMError):
    def __init__(self, status: int, text: str):
        super().__init__(f"HTTP {status} {text[:300]}")
        self.status, self.text = status, text


def _without_sizes(x):
    if isinstance(x, dict):
        return {k: _without_sizes(v) for k, v in x.items() if k not in SIZE_LIMITS}
    return [_without_sizes(v) for v in x] if isinstance(x, list) else x


def _wait_s(r: httpx.Response, attempt: int) -> float:
    try:
        wait = float(r.headers.get("retry-after", ""))
    except ValueError:   # absent, or a date
        wait = 2.0 ** attempt
    return min(max(wait, 0.0), LONGEST_WAIT_S)


class ApiChat(LlamaClient):
    def __init__(self, cfg: ChatApiCfg, transport: httpx.AsyncBaseTransport | None = None):
        super().__init__(cfg.url or "http://not-set.invalid", cfg.timeout_s, transport=transport)
        self.cfg, self._transport = cfg, transport
        self._key = cfg.key.get_secret_value().strip() if cfg.key else ""
        if self._key:
            self.http.headers["Authorization"] = f"Bearer {self._key}"
        # shared by every session of this client
        self._learned: set[str] = set()
        self._health: dict = {}
        self._begin(0)

    def renewed(self, cfg: ChatApiCfg) -> ApiChat:
        """A client for changed settings. This one is left open for a request that is still using it."""
        return ApiChat(cfg, transport=self._transport)

    def forget_health(self) -> None:
        self._health.clear()

    def _begin(self, limit: int) -> None:
        self.limit, self.tokens_in, self.tokens_out = limit, 0, 0

    def session(self, limit: int = 0) -> ApiChat:
        """This client with its own token count, for one run or one request. 0: no limit."""
        s = copy.copy(self)
        s._begin(limit)
        return s

    @property
    def over_limit(self) -> bool:
        return bool(self.limit) and self.tokens_in + self.tokens_out >= self.limit

    def _no_entry(self) -> str:
        return "refused the token" if self._key else "needs a token"

    def _safe(self, text: str) -> str:
        return text.replace(self._key, "[key]") if self._key else text

    # ── requests ──
    async def _post(self, path: str, body: dict, retries: int = RETRIES) -> dict:
        for attempt in range(retries + 1):
            try:
                r = await self.http.post(path, json=body)
            except httpx.TimeoutException as e:
                raise LLMError(f"{path}: timeout after {self.timeout:.0f}s") from e
            except httpx.TransportError as e:
                self.forget_health()
                raise LLMUnavailable(f"{self.base} unreachable: {type(e).__name__}") from e
            # an account out of credit also answers 429, and waiting doesn't help it
            busy = r.status_code >= 500 or (r.status_code == 429 and "quota" not in r.text.lower())
            if busy and attempt < retries:
                await asyncio.sleep(_wait_s(r, attempt))
                continue
            if r.status_code in (401, 403):
                self.forget_health()
                raise LLMError(f"the API server {self._no_entry()} (HTTP {r.status_code})")
            if r.status_code != 200:
                raise _Refused(r.status_code, self._safe(r.text))
            try:
                data = r.json()
            except ValueError as e:
                raise LLMError("the API server's answer isn't JSON: check its address, which usually ends in /v1") from e
            if not isinstance(data, dict) or not data.get("choices"):   # LM Studio answers a wrong address with 200
                raise LLMError(f"the API server's answer isn't a chat completion: {self._safe(r.text)[:200]}")
            return data
        raise AssertionError("unreachable")

    def _chat_body(self, messages, schema, max_tokens, temperature, seed, no_think) -> dict:
        body = {"model": self.cfg.model, "messages": messages, "max_tokens": max_tokens, "temperature": temperature,
                "seed": seed, "stream": False}
        if schema is not None:
            body["response_format"] = {"type": "json_schema", "json_schema": {"name": "reply", "strict": True,
                                                                              "schema": schema}}
        return body

    @staticmethod
    def _fit(body: dict, learned: frozenset[str]) -> dict:
        """`body` as this server takes it."""
        b = {k: v for k, v in body.items() if f"no_{k}" not in learned}
        if "effort_none" in learned and "no_reasoning_effort" not in learned:
            b["reasoning_effort"] = "none"
        if "thinking" in learned:
            b["max_tokens"] += THINKING_ROOM
        if "completion_tokens" in learned:
            b["max_completion_tokens"] = b.pop("max_tokens")
        if "response_format" in b:
            schema = b["response_format"]["json_schema"]["schema"]
            if learned & {"json_object", "no_format"}:  # the server won't hold the model to the schema, so it is told it
                first, *rest = b["messages"]
                b["messages"] = [{**first, "content": f"{first['content']}\n\nReply with only JSON that fits this schema:\n"
                                                      f"{json.dumps(schema)}"}, *rest]
                b["response_format"] = {"type": "json_object"}
            elif "no_sizes" in learned:
                b["response_format"] = {"type": "json_schema", "json_schema": {**b["response_format"]["json_schema"],
                                                                               "schema": _without_sizes(schema)}}
            if "no_format" in learned:
                del b["response_format"]
        return b

    @staticmethod
    def _learn(text: str, sent: frozenset[str]) -> str | None:
        """What to change after a refusal, or None when it isn't about a field this can change."""
        t = text.lower()
        if "max_completion_tokens" in t and "completion_tokens" not in sent:
            return "completion_tokens"
        for name in ("reasoning_effort", "temperature", "seed"):
            if name == "reasoning_effort" and "effort_none" not in sent:
                continue   # it was not sent
            if name in t and f"no_{name}" not in sent:
                return f"no_{name}"
        if any(w in t for w in ("response_format", "schema", "maxitems", "maxlength", "json_object", "grammar")):
            return next((f for f in FORMATS if f not in sent), None)
        return None

    async def _complete(self, body: dict) -> dict:
        while True:   # ends: each time round, one more thing is known about the server
            sent = frozenset(self._learned)
            try:
                data = await self._post("/chat/completions", self._fit(body, sent))
            except _Refused as e:
                change = self._learn(e.text, sent) if e.status in (400, 422) else None
                if change is None:
                    raise
                self._learned.add(change)
                continue
            choice = (data.get("choices") or [{}])[0]
            message = choice.get("message") or {}
            content = message.get("content") or ""
            usage = data.get("usage") or {}
            self.tokens_in += int(usage.get("prompt_tokens") or
                                  sum(len(m["content"]) for m in body["messages"]) // CHARS_PER_TOKEN)
            self.tokens_out += int(usage.get("completion_tokens") or len(content) // CHARS_PER_TOKEN)
            thought = message.get("reasoning_content") or message.get("reasoning") or \
                (usage.get("completion_tokens_details") or {}).get("reasoning_tokens")
            nothing = choice.get("finish_reason") == "length" and not content.strip()
            if (thought or nothing) and "effort_none" not in sent:
                self._learned.add("effort_none")
                if nothing:
                    continue
            elif nothing and "thinking" not in sent:
                self._learned.add("thinking")
                continue
            return data

    # ── health ──
    @staticmethod
    def _is_list(r: httpx.Response) -> bool:
        try:
            data = r.json()
        except ValueError:
            return False
        return isinstance(data, list) or (isinstance(data, dict) and "data" in data)

    async def status(self) -> Status:
        """Whether the server answers and takes the key, from its list of models: a request that costs nothing."""
        down = Status(url=self.base, ok=False, state="down", model=self.cfg.model or None)
        if not self.cfg.ready:
            down.url, down.error = "", "no API server is set up"
            return down
        if self._health and time.monotonic() < self._health["until"]:
            return copy.copy(self._health["status"])
        t0 = time.perf_counter()
        st = down
        try:
            r = await self.http.get("/models", timeout=10)
        except httpx.HTTPError as e:
            st.error = "it took too long to answer" if isinstance(e, httpx.TimeoutException) else "it doesn't answer"
        else:
            st.latency_ms = round((time.perf_counter() - t0) * 1000, 1)
            if r.status_code in (401, 403):
                st.error = f"it {self._no_entry()}"
            elif r.status_code >= 500:
                st.error = f"HTTP {r.status_code}"
            elif r.status_code == 200 and not self._is_list(r):
                st.error = "nothing like OpenAI's API is at this address"
            else:   # some servers have no list (404); the first request then tells
                st.ok, st.state, st.slots = True, "ok", self.cfg.parallel
        self._health.update(status=st, until=time.monotonic() + (STATUS_OUTSIDE_S if st.ok and place_of(self.cfg.url) == "outside" else STATUS_S))
        return copy.copy(st)

    # ── tokens: counted by length, so `truncate` works as it does for llama-server ──
    async def tokenize(self, text: str) -> list[str]:
        return [text[i:i + CHARS_PER_TOKEN] for i in range(0, len(text), CHARS_PER_TOKEN)]

    async def detokenize(self, tokens: list[str]) -> str:
        return "".join(tokens)
