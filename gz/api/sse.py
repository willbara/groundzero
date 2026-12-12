"""Server-sent events: article.new, article.edited, run.stage, run.log, run.done, story.updated, feed.changed, feed.removed,
folders.changed, extract.progress.

One in-process bus; each connected browser gets its own bounded queue (a slow client loses events
rather than holding memory; it refreshes on the next run.done anyway).
"""
from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

HEARTBEAT_S = 15
QUEUE_MAX = 500


class Bus:
    def __init__(self) -> None:
        self.subs: set[asyncio.Queue] = set()
        self.loop: asyncio.AbstractEventLoop | None = None

    def publish(self, event: str, data: dict) -> None:
        msg = (event, data)
        for q in list(self.subs):
            try:
                q.put_nowait(msg)
            except asyncio.QueueFull:
                pass

    def publish_threadsafe(self, event: str, data: dict) -> None:
        if self.loop and self.loop.is_running():
            self.loop.call_soon_threadsafe(self.publish, event, data)

    async def stream(self, request: Request) -> AsyncIterator[str]:
        q: asyncio.Queue = asyncio.Queue(maxsize=QUEUE_MAX)
        self.subs.add(q)
        try:
            yield "retry: 3000\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    event, data = await asyncio.wait_for(q.get(), timeout=HEARTBEAT_S)
                except TimeoutError:
                    yield ": ping\n\n"
                    continue
                yield f"event: {event}\ndata: {json.dumps(data, separators=(',', ':'))}\n\n"
        finally:
            self.subs.discard(q)


router = APIRouter(prefix="/api")


@router.get("/events")
async def events(request: Request):
    bus: Bus = request.app.state.bus
    return StreamingResponse(bus.stream(request), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})
