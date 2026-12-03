from __future__ import annotations

import os
import socket
import sys
import threading
import time
from functools import partialmethod
from pathlib import Path

import pytest
import uvicorn
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
os.environ["GZ_BENCH_FILE"] = str(ROOT / "tests" / "golden" / "bench" / "none.json")  # never exists: no bench data in tests
sys.path.insert(0, str(ROOT / "scripts"))

from gz import fixture  # noqa: E402
from gz.config import Config  # noqa: E402
from gz.db import Database  # noqa: E402
from gz.seed import seed_fixture  # noqa: E402

if os.environ.get("GZ_NO_DEMO"):  # run as a copy of the code without demo/ would, to check what such a copy runs
    fixture.DEMO_DATA = ROOT / "demo" / "absent"
# demo/ stays on this computer (gitignored), so another copy of the code lacks it. Whatever reads it is then
# skipped, saying so, instead of failing; everything else runs. The fetch and pipeline tests don't skip: they use the
# made-up data in standin.py.
NO_DEMO = "needs demo/data.js, which this copy of the code doesn't have"
if not fixture.DEMO_DATA.is_file():
    def _no_demo(*args, **kwargs):
        pytest.skip(NO_DEMO, allow_module_level=True)

    fixture.read_demo_json = _no_demo  # every read goes through this, and before any test module imports it


def pytest_terminal_summary(terminalreporter):
    if not fixture.DEMO_DATA.is_file():
        terminalreporter.write_line("demo/data.js is not here, so the tests that read it were skipped (pytest -rs lists them).")


# The test client calls the app "testserver", which an app without a token refuses; to the app it is on this machine.
TestClient.__init__ = partialmethod(TestClient.__init__, base_url="http://localhost")


async def offline_resolver(host: str, port: int) -> list[str]:
    """Tests never reach the network: every name resolves to loopback, which the SSRF guard refuses."""
    return ["127.0.0.1"]


def make_cfg(tmp_path: Path, **over) -> Config:
    cfg = Config()
    cfg.server.db_path = str(tmp_path / "gz.db")
    cfg.server.scheduler = False
    cfg.server.units = {}  # this computer's systemd units must not show up in, or be controlled by, a test
    # Settings → Model's model files: a folder of the test's own, so nothing repoints or deletes the real models/
    cfg.chat.model, cfg.embed.model = str(tmp_path / "models" / "chat.gguf"), str(tmp_path / "models" / "embed.gguf")
    cfg.ingest.fulltext_rate_per_host_s = 0  # no real site to be polite to; a test of the limit sets its own
    for k, v in over.items():
        setattr(cfg, k, v)
    return cfg


@pytest.fixture(autouse=True)
def no_real_model_servers(request, monkeypatch):
    """A model server running on this computer must not change what a test sees (extract-now would work, the
    Models panel would show it up), so every test but the opt-in `llm` ones is pointed at a closed port."""
    if not request.node.get_closest_marker("llm"):
        for var in ("GZ_CHAT__URL", "GZ_EMBED__URL"):
            monkeypatch.setenv(var, "http://127.0.0.1:1")


@pytest.fixture
def needs_demo():
    """For a test that reads demo/ in another process, where the skip above would only look like a crash."""
    if not fixture.DEMO_DATA.is_file():
        pytest.skip(NO_DEMO)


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
def pipeline_db(cfg):
    """The demo's articles where this copy has them, else the made-up stand-in: for tests that run on either."""
    from feedfix import FX
    db = Database(cfg.db_path)
    seed_fixture(db, fx=FX.loaded)
    yield db
    db.close()


@pytest.fixture
def any_db(cfg):
    """For a test of the app itself, which relies on no particular article: it gets the demo's where this copy
    has them, and an empty database where it doesn't."""
    db = Database(cfg.db_path)
    if fixture.DEMO_DATA.is_file():
        seed_fixture(db)
    yield db
    db.close()


@pytest.fixture
def any_client(cfg, any_db):
    from gz.server import create_app
    with TestClient(create_app(cfg, any_db, resolver=offline_resolver)) as c:
        yield c


@pytest.fixture
def any_server(cfg, any_db):
    from gz.server import create_app
    yield from serve_app(create_app(cfg, any_db, resolver=offline_resolver))


@pytest.fixture
def client(cfg, seeded_db):
    from gz.server import create_app
    app = create_app(cfg, seeded_db, resolver=offline_resolver)
    with TestClient(app) as c:
        yield c


@pytest.fixture
def pipeline_client(cfg, pipeline_db):
    """A test client over `pipeline_db`: the demo's articles where this copy has them, else the stand-in."""
    from gz.server import create_app
    with TestClient(create_app(cfg, pipeline_db, resolver=offline_resolver)) as c:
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


@pytest.fixture
def pipeline_server(cfg, pipeline_db):
    """`live_server` over `pipeline_db`: the demo's articles where this copy has them, else the stand-in."""
    from gz.server import create_app
    yield from serve_app(create_app(cfg, pipeline_db, resolver=offline_resolver))
