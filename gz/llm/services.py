"""The model servers the pipeline talks to. Built once per app; tests pass fake transports."""
from __future__ import annotations

from dataclasses import dataclass

import httpx

from .. import perf
from ..config import Config
from .client import LlamaClient
from .embed import Embedder


@dataclass
class LLM:
    chat: LlamaClient
    embed_client: LlamaClient
    embedder: Embedder

    async def aclose(self) -> None:
        await self.chat.aclose()
        await self.embed_client.aclose()


def build(cfg: Config, chat_transport: httpx.AsyncBaseTransport | None = None,
          embed_transport: httpx.AsyncBaseTransport | None = None) -> LLM:
    chat = LlamaClient(cfg.chat.url, cfg.chat.timeout_s, transport=chat_transport)
    emb = LlamaClient(cfg.embed.url, cfg.embed.timeout_s, transport=embed_transport)
    embedder = Embedder(emb, cfg.embed)
    embedder.serving = lambda: perf.serving(cfg, "embed")
    embedder.memory = lambda: perf.memory(cfg, "embed")
    return LLM(chat=chat, embed_client=emb, embedder=embedder)
