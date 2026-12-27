"""A made-up GitHub for the llama.cpp build tests: release archives whose "llama-server" is a shell script, and an httpx
mock of the releases API and the download host."""
from __future__ import annotations

import hashlib
import io
import re
import tarfile

import httpx

SERVER = "#!/bin/sh\necho 'version: 1.0.0-dev (build {build}, commit abcdef123)'\n"


def archive(build: int, *, evil: bool = False, libs_only: bool = False) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        script = SERVER.format(build=build).encode()
        members = ((f"llama-b{build}/libcudart.so", b"lib", 0o644),) if libs_only else (
            (f"llama-b{build}/llama-server", script, 0o755), (f"llama-b{build}/libggml.so", b"lib", 0o644))
        for name, data, mode in members:
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(data), mode
            t.addfile(info, io.BytesIO(data))
        if evil:
            info = tarfile.TarInfo(f"llama-b{build}/../../escaped.txt")
            info.size = 1
            t.addfile(info, io.BytesIO(b"x"))
    return buf.getvalue()


def github(builds: dict[int, bytes], *, wrong_digest: bool = False, claim: dict[int, int] | None = None):
    """A mock of the two GitHub endpoints and the download host. `claim` makes a release's program report another build."""
    files = {}
    releases = []
    for n, data in builds.items():
        tag = f"b{n}"
        assets = []
        for name in (f"llama-{tag}-bin-ubuntu-x64.tar.gz", f"llama-{tag}-bin-ubuntu-vulkan-x64.tar.gz",
                     f"llama-{tag}-bin-ubuntu-cuda-13.5-x64.tar.gz", f"cudart-llama-{tag}-bin-ubuntu-cuda-13.5-x64.tar.gz"):
            blob = data if name.startswith("llama-") else archive(n, libs_only=True)
            if claim and n in claim and name.startswith("llama-"):
                blob = archive(claim[n])
            files[(tag, name)] = blob
            digest = "sha256:" + ("0" * 64 if wrong_digest else hashlib.sha256(blob).hexdigest())
            assets.append({"name": name, "size": len(blob), "digest": digest})
        releases.append({"tag_name": tag, "published_at": "2026-12-20T10:00:00Z", "assets": assets})

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/releases"):
            return httpx.Response(200, json=releases)
        if m := re.search(r"/releases/tags/(b\d+)$", path):
            rel = next((r for r in releases if r["tag_name"] == m.group(1)), None)
            return httpx.Response(200, json=rel) if rel else httpx.Response(404)
        if m := re.search(r"/download/(b\d+)/(.+)$", path):
            blob = files.get((m.group(1), m.group(2)))
            return httpx.Response(200, content=blob) if blob else httpx.Response(404)
        return httpx.Response(404)
    return httpx.MockTransport(handler)
