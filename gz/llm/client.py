"""llama.cpp `llama-server` client: plain httpx, no SDK, so llama-specific fields stay available.

Endpoints used (verify against `llama-server --help` and a test call when installing; llama.cpp moves fast):
  GET  /health                 200 when ready, 503 while loading
  GET  /props                  model path, n_ctx, total_slots
  POST /tokenize, /detokenize  token-accurate truncation
  POST /v1/chat/completions    OpenAI-compatible; we add response_format json_schema, cache_prompt,
                               seed, chat_template_kwargs (thinking off) and read back `timings`
  POST /v1/embeddings          OpenAI-compatible (server started with --embeddings --pooling …)

Retry policy: one retry on timeout or 5xx; the second failure raises LLMError for the caller to record.
"""
from __future__ import annotations

import asyncio
import json
import re
import time
from dataclasses import dataclass, field
from pathlib import PurePath
from typing import Any

import httpx

THINK_RE = re.compile(r"<think>.*?</think>\s*", re.S)
# Nemotron 3.5 (Gemma-4 style template) writes its reasoning as a channel block even with thinking off; the JSON follows
CHANNEL_RE = re.compile(r"<\|channel>.*?<channel\|>\s*", re.S)
FENCE_RE = re.compile(r"\A```(?:json)?\s*(.*?)\s*```\Z", re.S)   # a server that ignores the schema may get fenced JSON


def salvage_json(content: str) -> Any | None:
    """Recover the complete items from JSON cut off mid-way (`finish_reason == "length"`).

    Our schema is {"facts": [ {...}, {...} ]}: back up to the last closing brace that leaves valid JSON once
    the array and object are closed. Returns None if nothing complete is left."""
    ends = [i for i, ch in enumerate(content) if ch == "}"][-24:]
    for i in reversed(ends):
        try:
            return json.loads(content[: i + 1] + "]}")
        except json.JSONDecodeError:
            continue
    return None


class LLMError(RuntimeError):
    pass


class LLMUnavailable(LLMError):
    """The server is down or still loading."""


@dataclass
class Timings:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    prompt_ms: float = 0.0
    gen_ms: float = 0.0
    wall_ms: float = 0.0

    @classmethod
    def from_response(cls, data: dict, wall_ms: float) -> Timings:
        t = data.get("timings") or {}
        u = data.get("usage") or {}
        return cls(prompt_tokens=int(t.get("prompt_n", u.get("prompt_tokens", 0)) or 0),
                   completion_tokens=int(t.get("predicted_n", u.get("completion_tokens", 0)) or 0),
                   prompt_ms=float(t.get("prompt_ms", 0) or 0), gen_ms=float(t.get("predicted_ms", 0) or 0),
                   wall_ms=wall_ms)


@dataclass
class ChatResult:
    content: str
    data: Any | None
    timings: Timings
    model: str = ""
    finish_reason: str = ""
    salvaged: bool = False      # output hit max_tokens; `data` holds only the complete items before the cut
    raw: dict = field(default_factory=dict)


@dataclass
class Status:
    url: str
    ok: bool
    state: str              # ok | loading | down
    latency_ms: float | None = None
    model: str | None = None
    n_ctx: int | None = None
    slots: int | None = None
    per_slot_ctx: int | None = None
    error: str | None = None

    def as_dict(self) -> dict:
        return self.__dict__.copy()


class LlamaClient:
    over_limit = False   # only an API server has a token limit (gz/llm/api.py)

    def __init__(self, base_url: str, timeout_s: float = 120, transport: httpx.AsyncBaseTransport | None = None):
        self.base = base_url.rstrip("/")
        self.timeout = timeout_s
        self.http = httpx.AsyncClient(base_url=self.base, timeout=timeout_s, transport=transport)
        # Benchmark-only switch (scripts/bench.py --no-reasoning-format). With it off, schema calls omit
        # reasoning_format; LFM2.5 fails its grammar sampler when the field is sent (see docs/research/MODEL_BENCHMARKS.md).
        self.reasoning_format_none = True

    async def aclose(self) -> None:
        await self.http.aclose()

    async def _post(self, path: str, body: dict, retries: int = 1) -> dict:
        last: Exception | None = None
        for attempt in range(retries + 1):
            try:
                r = await self.http.post(path, json=body)
            except httpx.TimeoutException as e:
                last = LLMError(f"{path}: timeout after {self.timeout:.0f}s")
                last.__cause__ = e
            except httpx.TransportError as e:
                raise LLMUnavailable(f"{self.base} unreachable: {type(e).__name__}") from e
            else:
                if r.status_code == 503:
                    last = LLMUnavailable(f"{path}: 503 {r.text[:120]}")
                elif r.status_code >= 500:
                    last = LLMError(f"{path}: HTTP {r.status_code} {r.text[:200]}")
                elif r.status_code >= 400:
                    raise LLMError(f"{path}: HTTP {r.status_code} {r.text[:300]}")
                else:
                    return r.json()
            if attempt < retries:
                await asyncio.sleep(0.5)
        assert last is not None
        raise last

    # ── health ──
    async def status(self) -> Status:
        t0 = time.perf_counter()
        try:
            h = await self.http.get("/health", timeout=5)
        except httpx.HTTPError as e:
            return Status(url=self.base, ok=False, state="down", error=type(e).__name__)
        lat = (time.perf_counter() - t0) * 1000
        if h.status_code == 503:
            return Status(url=self.base, ok=False, state="loading", latency_ms=lat, error="loading model")
        if h.status_code != 200:
            return Status(url=self.base, ok=False, state="down", latency_ms=lat, error=f"HTTP {h.status_code}")
        st = Status(url=self.base, ok=True, state="ok", latency_ms=round(lat, 1))
        try:
            p = (await self.http.get("/props", timeout=5)).json()
            dgs = p.get("default_generation_settings") or {}
            st.n_ctx = int(dgs.get("n_ctx") or p.get("n_ctx") or 0) or None
            st.slots = int(p.get("total_slots") or 0) or None
            path = p.get("model_path") or p.get("model_alias") or ""
            st.model = PurePath(path).name.removesuffix(".gguf") if path else None
            if st.n_ctx and st.slots:
                # llama-server reports the per-slot context in default_generation_settings.n_ctx on recent builds
                st.per_slot_ctx = st.n_ctx
        except (httpx.HTTPError, ValueError):
            pass
        return st

    # ── tokens ──
    async def tokenize(self, text: str) -> list[int]:
        return (await self._post("/tokenize", {"content": text, "add_special": False}))["tokens"]

    async def detokenize(self, tokens: list[int]) -> str:
        return (await self._post("/detokenize", {"tokens": tokens}))["content"]

    async def truncate(self, text: str, max_tokens: int) -> tuple[str, int, bool]:
        """Cut text to at most max_tokens tokens. Returns (text, original token count, truncated?)."""
        toks = await self.tokenize(text)
        if len(toks) <= max_tokens:
            return text, len(toks), False
        return await self.detokenize(toks[:max_tokens]), len(toks), True

    # ── chat ──
    def _chat_body(self, messages: list[dict], schema: dict | None, max_tokens: int, temperature: float, seed: int,
                   no_think: bool) -> dict:
        body: dict[str, Any] = {"messages": messages, "max_tokens": max_tokens, "temperature": temperature,
                                "seed": seed, "cache_prompt": True, "stream": False}
        if schema is not None:
            body["response_format"] = {"type": "json_schema", "json_schema": {"name": "facts", "strict": True,
                                                                              "schema": schema}}
        if schema is not None and no_think and self.reasoning_format_none:
            # llama.cpp (b1+, Nov 2026) otherwise files the model's text under `reasoning_content`
            # and returns empty `content` for schema requests (seen with Qwen3-4B-Instruct-2507).
            # With thinking on, the thinking must stay in `reasoning_content`, so `content` is the JSON alone.
            body["reasoning_format"] = "none"
        if no_think:
            body["chat_template_kwargs"] = {"enable_thinking": False}
        return body

    async def _complete(self, body: dict) -> dict:
        return await self._post("/v1/chat/completions", body)

    async def chat(self, messages: list[dict], *, schema: dict | None = None, max_tokens: int = 640,
                   temperature: float = 0.1, seed: int = 42, no_think: bool = True) -> ChatResult:
        body = self._chat_body(messages, schema, max_tokens, temperature, seed, no_think)
        t0 = time.perf_counter()
        data = await self._complete(body)
        wall = (time.perf_counter() - t0) * 1000
        choice = (data.get("choices") or [{}])[0]
        content = (choice.get("message") or {}).get("content") or ""
        content = CHANNEL_RE.sub("", THINK_RE.sub("", content)).strip()
        parsed, salvaged = None, False
        finish = choice.get("finish_reason", "")
        if schema is not None:
            content = FENCE_RE.sub(r"\1", content)
            try:
                parsed = json.loads(content)
            except json.JSONDecodeError as e:
                parsed = salvage_json(content) if finish == "length" else None
                if parsed is None:
                    raise LLMError(f"model returned invalid JSON ({e.msg} at {e.pos}); finish={finish}") from e
                salvaged = True
        return ChatResult(content=content, data=parsed, timings=Timings.from_response(data, wall),
                          model=data.get("model", ""), finish_reason=finish, salvaged=salvaged, raw=data)

    # ── embeddings ──
    async def embed(self, texts: list[str], model: str | None = None, *, expected_file: str | None = None
                    ) -> tuple[list[list[float]], Timings]:
        t0 = time.perf_counter()
        # llama-server echoes a requested model name. Leave it out when checking which file actually served the request.
        body = {"input": texts, **({"model": model} if model and not expected_file else {})}
        data = await self._post("/v1/embeddings", body)
        if expected_file:
            actual = PurePath(str(data.get("model") or "")).name.removesuffix(".gguf")
            if actual != expected_file.removesuffix(".gguf"):
                raise LLMError(f"the embedding server is running {actual or 'an unnamed model'}, not {expected_file}: "
                               "restart it (Settings → Model)")
        wall = (time.perf_counter() - t0) * 1000
        rows = sorted(data.get("data", []), key=lambda d: d.get("index", 0))
        if len(rows) != len(texts):
            raise LLMError(f"/v1/embeddings returned {len(rows)} vectors for {len(texts)} inputs")
        return [r["embedding"] for r in rows], Timings.from_response(data, wall)
