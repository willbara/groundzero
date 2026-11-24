"""A fake llama-server for tests: the endpoints Groundzero uses, served in-process via httpx.ASGITransport.

Embeddings are a deterministic hashed bag of words (so related headlines really are similar);
chat completions replay recorded outputs. Nothing here is a model.
"""
from __future__ import annotations

import hashlib
import json
import re

import httpx
import numpy as np
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

DIM = 256
_W = re.compile(r"[a-z0-9]{3,}")
_STOP = set("the and for with from that this into after over about says said will has have are was were its".split())


def hash_embed(text: str) -> list[float]:
    v = np.zeros(DIM, dtype=np.float32)
    for w in _W.findall(text.lower()):
        if w in _STOP:
            continue
        h = int(hashlib.md5(w.encode()).hexdigest(), 16)
        v[h % DIM] += 1.0 if (h >> 9) & 1 else -1.0
    n = np.linalg.norm(v)
    return (v / n if n else v).tolist()


class FakeLlama:
    def __init__(self, model="fake-model.gguf", n_ctx=4096, slots=1):
        self.model, self.n_ctx, self.slots = model, n_ctx, slots
        self.up = True
        self.loading = False
        self.calls: list[tuple[str, dict]] = []
        self.chat_replies: list[str | dict] = []   # queue of contents (str) or full error dicts {"status": 500}
        self.default_reply = '{"facts": []}'
        self.chat_router = None                    # optional: body -> content
        self.die_after_chats: int | None = None    # simulate the server being killed mid-run
        self.app = self._build()

    def transport(self) -> httpx.AsyncBaseTransport:
        fake = self

        class T(httpx.AsyncBaseTransport):
            async def handle_async_request(self, request):
                if not fake.up:
                    raise httpx.ConnectError("connection refused", request=request)
                return await httpx.ASGITransport(app=fake.app).handle_async_request(request)
        return T()

    def _build(self) -> FastAPI:
        app = FastAPI()

        @app.get("/health")
        def health():
            if self.loading:
                return JSONResponse({"error": {"code": 503, "message": "Loading model"}}, 503)
            return {"status": "ok"}

        @app.get("/props")
        def props():
            return {"default_generation_settings": {"n_ctx": self.n_ctx}, "total_slots": self.slots,
                    "model_path": f"/models/{self.model}"}

        @app.post("/tokenize")
        async def tokenize(req: Request):
            body = await req.json()
            self.calls.append(("tokenize", body))
            return {"tokens": [hash(w) % 50000 for w in body["content"].split()]}

        @app.post("/detokenize")
        async def detokenize(req: Request):
            body = await req.json()
            # tokens are words here; the caller only needs a prefix back
            return {"content": " ".join(self._words[: len(body["tokens"])])}

        @app.post("/v1/embeddings")
        async def embeddings(req: Request):
            body = await req.json()
            self.calls.append(("embed", body))
            inputs = body["input"] if isinstance(body["input"], list) else [body["input"]]
            return {"model": self.model, "data": [{"index": i, "embedding": hash_embed(t)} for i, t in enumerate(inputs)],
                    "usage": {"prompt_tokens": sum(len(t.split()) for t in inputs)}}

        @app.post("/v1/chat/completions")
        async def chat(req: Request):
            body = await req.json()
            self.calls.append(("chat", body))
            if self.die_after_chats is not None and self.count("chat") > self.die_after_chats:
                self.up = False
                return JSONResponse({"error": {"code": 500, "message": "killed"}}, 500)
            reply = self.chat_replies.pop(0) if self.chat_replies else (
                self.chat_router(body) if self.chat_router else self.default_reply)
            if isinstance(reply, dict) and "status" in reply:
                return JSONResponse({"error": reply}, reply["status"])
            finish = "stop"
            if isinstance(reply, dict) and "content" in reply:      # {"content": "...", "finish_reason": "length"}
                finish, reply = reply.get("finish_reason", "stop"), reply["content"]
            content = reply if isinstance(reply, str) else json.dumps(reply)
            n_prompt = sum(len(m["content"].split()) for m in body["messages"])
            return {"model": self.model, "choices": [{"message": {"role": "assistant", "content": content},
                                                      "finish_reason": finish}],
                    "usage": {"prompt_tokens": n_prompt, "completion_tokens": len(content.split())},
                    "timings": {"prompt_n": n_prompt, "prompt_ms": 12.5 * n_prompt / 10, "predicted_n": len(content.split()),
                                "predicted_ms": 40.0}}

        self._words: list[str] = []

        @app.middleware("http")
        async def remember_words(request: Request, call_next):
            if request.url.path == "/tokenize":
                body = json.loads(await request.body())
                self._words = body["content"].split()
            return await call_next(request)

        return app

    def count(self, kind: str) -> int:
        return sum(1 for k, _ in self.calls if k == kind)
