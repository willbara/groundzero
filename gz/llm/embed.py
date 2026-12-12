"""Article embeddings from the embed llama-server, cached in SQLite per model.

Only new work: an article is embedded once per model name; changing the model re-embeds everything.
Vectors are L2-normalized float32 blobs, so cosine similarity is a dot product.
"""
from __future__ import annotations

import sqlite3
from collections.abc import Callable, Sequence
from dataclasses import dataclass

import numpy as np

from .. import repo
from ..config import EmbedCfg
from .client import LlamaClient

EMBED_CHARS = 900  # title + opening text; well inside a 512-token embed context


def article_input(title: str, text: str, prefix: str = "") -> str:
    body = (text or "")[:EMBED_CHARS]
    return f"{prefix}{title}\n{body}".strip()


def normalize(m: np.ndarray) -> np.ndarray:
    m = np.asarray(m, dtype=np.float32)
    if m.ndim == 1:
        n = np.linalg.norm(m)
        return m / n if n > 0 else m
    n = np.linalg.norm(m, axis=1, keepdims=True)
    n[n == 0] = 1
    return m / n


def to_blob(v: np.ndarray) -> bytes:
    return np.asarray(v, dtype=np.float32).tobytes()


def from_blob(b: bytes) -> np.ndarray:
    return np.frombuffer(b, dtype=np.float32)


def load(c: sqlite3.Connection, model: str, ids: Sequence[int] | None = None) -> dict[int, np.ndarray]:
    if ids is None:
        rows = c.execute("SELECT article_id, vec FROM embeddings WHERE model=?", (model,))
    else:
        rows = []
        for i in range(0, len(ids), 500):
            chunk = list(ids[i:i + 500])
            rows += c.execute(f"SELECT article_id, vec FROM embeddings WHERE model=? AND article_id IN "
                              f"({','.join('?' * len(chunk))})", (model, *chunk)).fetchall()
    return {r["article_id"]: from_blob(r["vec"]) for r in rows}


def missing(c: sqlite3.Connection, model: str, ids: Sequence[int]) -> list[int]:
    have = set(load(c, model, ids))
    return [i for i in ids if i not in have]


@dataclass
class EmbedStats:
    embedded: int = 0
    calls: int = 0
    ms: float = 0.0


class Embedder:
    def __init__(self, client: LlamaClient, cfg: EmbedCfg):
        self.client, self.cfg = client, cfg
        self.expected_file: str | None = None
        self.serving: Callable[[], dict] = dict   # the file and CPU/GPU recorded with each call (gz/perf.py)
        self.memory: Callable[[], dict | None] = lambda: None   # the server's memory, read when a batch is done

    @property
    def model(self) -> str:
        return self.cfg.name

    async def embed_texts(self, texts: list[str], kind: str = "passage") -> np.ndarray:
        prefix = self.cfg.passage_prefix if kind == "passage" else self.cfg.query_prefix
        vecs, _ = await self.client.embed([prefix + t for t in texts], self.model, expected_file=self.expected_file)
        return normalize(np.array(vecs, dtype=np.float32))

    async def ensure(self, db, article_ids: Sequence[int], run_id: int | None = None, on_batch=None) -> EmbedStats:
        """Embed every article in `article_ids` that has no vector for this model yet."""
        st = EmbedStats()
        cfg, expected = self.cfg.model_copy(), self.expected_file
        todo = missing(db.conn, cfg.name, list(article_ids))
        if not todo:
            return st
        rows = {r["id"]: r for r in db.conn.execute(
            f"SELECT id, title, text FROM articles WHERE id IN ({','.join('?' * len(todo))})", todo)}
        b = max(1, cfg.batch)
        served = self.serving()
        for i in range(0, len(todo), b):
            batch = [rows[a] for a in todo[i:i + b] if a in rows]
            texts = [article_input(r["title"], r["text"], cfg.passage_prefix) for r in batch]
            vecs, t = await self.client.embed(texts, cfg.name, expected_file=expected)
            m = normalize(np.array(vecs, dtype=np.float32))
            st.calls += 1
            st.ms += t.wall_ms
            with db.tx() as c:
                # An article may have been revised or removed while the model was working.
                wrote = c.executemany("INSERT OR IGNORE INTO embeddings(article_id, model, dim, vec) "
                                      "SELECT ?,?,?,? WHERE EXISTS (SELECT 1 FROM articles WHERE id=? AND title=? AND text=?)",
                                      [(r["id"], cfg.name, m.shape[1], to_blob(v), r["id"], r["title"], r["text"])
                                       for r, v in zip(batch, m, strict=True)]).rowcount
                repo.llm_call(c, run_id=run_id, kind="embed", model=cfg.name, prompt_tokens=t.prompt_tokens,
                              prompt_ms=t.wall_ms, ok=1, items=len(batch),
                              file=served.get("file"), profile=served.get("profile"), ctx=served.get("ctx"))
            st.embedded += wrote
            if on_batch:
                on_batch(min(i + b, len(todo)), len(todo))
        if st.calls:
            with db.tx() as c:
                repo.record_memory(c, run_id, "embed", served.get("file"), self.memory())
        return st
