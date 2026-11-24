from __future__ import annotations

import asyncio

from fastapi import APIRouter, Request

router = APIRouter(prefix="/api")


@router.get("/llm/status")
async def llm_status(request: Request):
    """Real health of the chat and embed servers: model, n_ctx, slots, latency. Backs "Test connection"."""
    llm = request.app.state.llm
    chat, emb = await asyncio.gather(llm.chat.status(), llm.embed_client.status())
    return {"chat": chat.as_dict(), "embed": {**emb.as_dict(), "name": llm.embedder.model}}
