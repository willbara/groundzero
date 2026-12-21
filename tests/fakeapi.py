"""A fake OpenAI-compatible server: a bearer token, /v1/models and /v1/chat/completions, and none of llama-server's own
endpoints or fields. `refuse` holds what it answers 400 to, as such servers word it."""
from __future__ import annotations

import json

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, PlainTextResponse

KEY = "sk-test-not-a-real-key"
FIELDS = {"model", "messages", "max_tokens", "max_completion_tokens", "temperature", "seed", "stream", "response_format",
          "reasoning_effort"}


class FakeApi:
    def __init__(self, key: str = KEY):
        self.key, self.calls, self.router, self.reply = key, [], None, '{"facts": []}'
        self.refuse: list = []       # functions: body -> the 400's message, or None
        self.queue: list = []        # responses given before anything else
        self.models_asked = 0
        self.usage = {"prompt_tokens": 1000, "completion_tokens": 100}
        self.app = FastAPI()

        @self.app.get("/v1/models")
        def models(request: Request):
            self.models_asked += 1
            return self._denied(request) or {"object": "list", "data": [{"id": "some-model"}]}

        @self.app.post("/v1/chat/completions")
        async def chat(request: Request):
            body = await request.json()
            if no := self._denied(request):
                return no
            if self.queue:
                status, text, headers = self.queue.pop(0)
                return PlainTextResponse(text, status, headers)
            assert set(body) <= FIELDS, f"a field only llama-server knows: {set(body) - FIELDS}"
            for check in self.refuse:
                if why := check(body):
                    return JSONResponse({"error": {"message": why}}, 400)
            self.calls.append(body)
            reply = self.router(body) if self.router else self.reply
            finish = "stop"
            if isinstance(reply, tuple):
                reply, finish = reply
            content = reply if isinstance(reply, str) else json.dumps(reply)
            return {"model": body["model"], "usage": self.usage,
                    "choices": [{"message": {"role": "assistant", "content": content}, "finish_reason": finish}]}

    def _denied(self, request: Request):
        if self.key and request.headers.get("authorization") != f"Bearer {self.key}":
            return JSONResponse({"error": {"message": f"Incorrect key: {request.headers.get('authorization')}"}}, 401)

    def transport(self) -> httpx.AsyncBaseTransport:
        return httpx.ASGITransport(app=self.app)
