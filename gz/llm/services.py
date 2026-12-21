"""The model servers the pipeline talks to. Built once per app; tests pass fake transports."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import Any

import httpx

from .. import perf
from ..config import Config
from .api import ApiChat
from .client import LlamaClient, LLMUnavailable
from .embed import Embedder


@dataclass
class LLM:
    chat: LlamaClient           # the app's own chat server; `using` puts the API server in its place for a run
    embed_client: LlamaClient
    embedder: Embedder
    api: ApiChat | None = None

    async def aclose(self) -> None:
        await self.chat.aclose()
        await self.embed_client.aclose()
        if self.api:
            await self.api.aclose()


def using(llm: LLM, settings: Mapping[str, Any]) -> LLM:
    """`llm` with the chat model chosen in Settings → Model, for one run or request (it counts its own tokens)."""
    if settings.get("provider") != "api_server":
        return llm
    if llm.api is None:
        raise LLMUnavailable("no API server is set up")
    return replace(llm, chat=llm.api.session(int(settings.get("apiTokens") or 0)))


def build(cfg: Config, chat_transport: httpx.AsyncBaseTransport | None = None,
          embed_transport: httpx.AsyncBaseTransport | None = None,
          api_transport: httpx.AsyncBaseTransport | None = None) -> LLM:
    chat = LlamaClient(cfg.chat.url, cfg.chat.timeout_s, transport=chat_transport)
    emb = LlamaClient(cfg.embed.url, cfg.embed.timeout_s, transport=embed_transport)
    embedder = Embedder(emb, cfg.embed)
    embedder.serving = lambda: perf.serving(cfg, "embed")
    embedder.memory = lambda: perf.memory(cfg, "embed")
    return LLM(chat=chat, embed_client=emb, embedder=embedder, api=ApiChat(cfg.chat_api, transport=api_transport))
