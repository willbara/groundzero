"""A restart must not re-extract stories that have not changed (a wasted model call each on a CPU host).

Each run is its own Python process with its own string-hash salt, as after a real restart."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from gz.pipeline.extract import signature

TESTS = Path(__file__).resolve().parents[1]
RUN = """
import json, sys
from pathlib import Path
from fastapi.testclient import TestClient
from conftest import make_cfg, offline_resolver
from fakellama import FakeLlama
from feedfix import FX
from llmfix import router
from gz.db import Database
from gz.llm.services import build
from gz.seed import seed_fixture
from gz.server import create_app

cfg = make_cfg(Path(sys.argv[1]))
db = Database(cfg.db_path)
if sys.argv[2] == "first":
    seed_fixture(db, fx=FX.loaded)
    with db.tx() as c:
        c.execute("DELETE FROM facts")
        c.execute("DELETE FROM meta WHERE key LIKE 'facts_flags:%'")
chat, emb = FakeLlama(model="qwen-test-1.7b.gguf"), FakeLlama(model="e5.gguf")
chat.chat_router = router()
app = create_app(cfg, db, llm=build(cfg, chat_transport=chat.transport(), embed_transport=emb.transport()),
                 resolver=offline_resolver)
with TestClient(app) as client:
    r = client.post("/api/runs", json={"stages": ["tally", "extract", "verify", "diff"], "force": True, "wait": True})
    print(json.dumps({"status": r.json()["status"], "calls": chat.count("chat"), "stats": r.json()["stats"]}))
"""


def run(tmp_path: Path, which: str, salt: int) -> dict:
    env = {**os.environ, "PYTHONHASHSEED": str(salt),
           "PYTHONPATH": os.pathsep.join([str(TESTS), str(TESTS.parent), str(TESTS.parent / "scripts")])}
    p = subprocess.run([sys.executable, "-c", RUN, str(tmp_path), which], env=env, capture_output=True, text=True,
                       timeout=120)
    assert p.returncode == 0, p.stderr[-3000:]
    return json.loads(p.stdout.splitlines()[-1])


def test_restart_extracts_nothing_new(tmp_path):
    first = run(tmp_path, "first", 1)
    assert first["status"] == "ok" and first["calls"] > 0, first
    again = run(tmp_path, "again", 2)
    assert again["status"] == "ok", again
    assert again["calls"] == 0, f"unchanged stories were sent to the model again: {again}"


def test_signature_sees_every_edit():
    class A:
        def __init__(self, title, text, id=1):
            self.id, self.title, self.text = id, title, text

    base = signature([A("Headline one", "Body text."), A("Other", "More.", 2)])
    assert base == signature([A("Other", "More.", 2), A("Headline one", "Body text.")])  # order doesn't matter
    for changed in (A("Headline two", "Body text."), A("Headline one", "Body test."), A("Headline one", "Body text. ")):
        assert signature([changed, A("Other", "More.", 2)]) != base  # same lengths included
    assert signature([A("Headline one", "Body text.")]) != base
