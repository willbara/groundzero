"""The optional grouping model's server (config `[grouping]`): a second embed llama-server, up only while a run embeds
with it, so it holds no memory between runs. Facts are always matched with the main embedding model, whose
thresholds (pipeline/diff.py) were set on it."""
from __future__ import annotations

import asyncio
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import TYPE_CHECKING

from ..config import ROOT, Config, EmbedCfg
from .client import LlamaClient, LLMError
from .embed import Embedder

if TYPE_CHECKING:
    from ..pipeline.pairs import Score

READY_S = 30   # how long the server may take to load


def folder(cfg: Config) -> Path:
    p = Path(cfg.grouping.dir).expanduser()
    return p if p.is_absolute() else ROOT / p


@asynccontextmanager
async def embedder(cfg: Config, score: Score) -> AsyncIterator[Embedder]:
    g = cfg.grouping
    client = LlamaClient(g.url, g.timeout_s)
    proc = None
    try:
        if g.start:
            model = folder(cfg) / "model.gguf"
            if not model.is_file():
                raise LLMError(f"{model.name} is missing")
            proc = await asyncio.create_subprocess_exec(
                str(ROOT / "scripts" / "llama.sh"), "run", "embed", cwd=ROOT,
                env={**os.environ, "GZ_EMBED_MODEL": str(model), "GZ_EMBED_URL": g.url},
                stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
            for _ in range(READY_S * 5):
                if proc.returncode is not None:
                    raise LLMError("its server stopped while starting")
                if (await client.status()).ok:
                    break
                await asyncio.sleep(.2)
            else:
                raise LLMError(f"its server was not ready in {READY_S} s")
        em = Embedder(client, EmbedCfg(url=g.url, name=score.name, passage_prefix=score.prefix))
        em.expected_file = "model.gguf"
        yield em
    finally:
        await client.aclose()
        if proc and proc.returncode is None:
            proc.terminate()
            try:
                await asyncio.wait_for(proc.wait(), 10)
            except TimeoutError:
                proc.kill()
                await proc.wait()
