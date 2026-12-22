"""bench.py's measurement path, offline against the fake llama-server with recorded outputs."""
from __future__ import annotations

import sqlite3
import sys
from contextlib import closing
from pathlib import Path

from fakellama import FakeLlama
from llmfix import router

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import bench  # noqa: E402
from feedfix import FX  # noqa: E402

from gz.db import Database  # noqa: E402
from gz.llm.client import LlamaClient  # noqa: E402
from gz.seed import seed_fixture  # noqa: E402


async def test_measure_reports_real_numbers_from_timings():
    fake = FakeLlama(model="cand.gguf")
    fake.chat_router = router()
    chat = LlamaClient("http://bench.test", 30, transport=fake.transport())
    row = await bench.measure(chat, "cand", "cand.gguf", True, "cpu", cap=10, seed_fx=FX.loaded)
    await chat.aclose()
    assert 0 < row["stories"] <= 10 and row["articles"] == fake.count("chat") > 0 and row["failed_calls"] == 0
    assert 50 < row["verified_pct"] <= 100 and row["dropped_pct"] > 0
    assert row["sec_per_article"] > 0 and 0 < row["prompt_share"] < 1
    assert row["daily"]["seconds"] == round(10 * row["daily"]["articles_per_story"] * row["sec_per_article"])


async def test_measure_reads_a_write_protected_corpus(tmp_path):
    """The labelled corpus is kept read-only. Its working copy must still open for writing."""
    corpus = tmp_path / "corpus.db"
    db = Database(corpus)
    seed_fixture(db, fx=FX.loaded)
    db.close()
    with closing(sqlite3.connect(corpus)) as c:
        c.execute("PRAGMA journal_mode=DELETE")  # one file, as the frozen corpus is
    before = corpus.read_bytes()
    corpus.chmod(0o444)
    fake = FakeLlama(model="cand.gguf")
    fake.chat_router = router()
    chat = LlamaClient("http://bench.test", 30, transport=fake.transport())
    row = await bench.measure(chat, "cand", "cand.gguf", True, "cpu", cap=10, corpus=corpus)
    await chat.aclose()
    assert row["corpus"] and row["articles"] == fake.count("chat")
    assert corpus.read_bytes() == before
