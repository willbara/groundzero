from __future__ import annotations

import os
import socket
import sys
import threading
import time
from pathlib import Path

import pytest
import uvicorn
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
os.environ["GZ_BENCH_FILE"] = str(ROOT / "tests" / "golden" / "bench" / "none.json")  # never exists: no bench data in tests
sys.path.insert(0, str(ROOT / "scripts"))

from gz.config import Config  # noqa: E402
from gz.db import Database  # noqa: E402
from gz.seed import seed_fixture  # noqa: E402


async def offline_resolver(host: str, port: int) -> list[str]:
    """Tests never reach the network: every name resolves to loopback, which the SSRF guard refuses."""
    return ["127.0.0.1"]


def make_cfg(tmp_path: Path, **over) -> Config:
    cfg = Config()
    cfg.server.db_path = str(tmp_path / "gz.db")
    cfg.server.scheduler = False
    cfg.ingest.fulltext_rate_per_host_s = 0  # no real site to be polite to; a test of the limit sets its own
    for k, v in over.items():
        setattr(cfg, k, v)
    return cfg


@pytest.fixture
def cfg(tmp_path):
    return make_cfg(tmp_path)


@pytest.fixture
def seeded_db(cfg):
    db = Database(cfg.db_path)
    seed_fixture(db)
    yield db
    db.close()


@pytest.fixture
def empty_db(cfg):
    db = Database(cfg.db_path)
    yield db
    db.close()


@pytest.fixture
def client(cfg, seeded_db):
    from gz.server import create_app
    app = create_app(cfg, seeded_db, resolver=offline_resolver)
    with TestClient(app) as c:
        yield c


def _free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def serve_app(app):
    port = _free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}/"
    server.should_exit = True
    t.join(5)


@pytest.fixture
def live_server(cfg, seeded_db):
    """The real app on a free port in a background thread. Yields the base URL."""
    from gz.server import create_app
    yield from serve_app(create_app(cfg, seeded_db, resolver=offline_resolver))
