"""The figure cards on saved real model output (tests/golden/diff/rows-*.json), with the real embed server.

Needs data/corpus.db, the local-only frozen snapshot the saved rows came from, and the rows files, which quote its
articles and are not tracked either. No chat model.
    uv run pytest -m llm -k replay
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import diff_probe  # noqa: E402

from gz.config import get_config  # noqa: E402
from gz.llm import services  # noqa: E402

pytestmark = pytest.mark.llm

CORPUS = ROOT / "data" / "corpus.db"
DIFF = ROOT / "tests" / "golden" / "diff"
# Figures several outlets agree on, in every seed: (story, value, outlets)
AGREEMENTS = [("t01", "8,000", {"techcrunch", "epoch"}), ("t04", "16,000", {"malwarebytes", "techspot"}),
              ("t09", "68", {"epoch", "pbs", "guardianworld"}), ("t09", "9,700", {"epoch", "ars"})]


@pytest.fixture
async def llm():
    if not CORPUS.exists() or not list(DIFF.glob("rows-v4-s*.json")):
        pytest.skip("data/corpus.db and the saved rows are local-only and not present")
    built = services.build(get_config())
    st = await built.embed_client.status()
    if not st.ok:
        pytest.fail(f"embed server is {st.state}: start it with scripts/llama.sh start embed")
    yield built
    await built.aclose()


def spec() -> dict:
    return json.loads((DIFF / "stories.json").read_text())


async def test_replay_keeps_agreements(llm):
    files = sorted(DIFF.glob("rows-v4-s*.json"))
    assert len(files) == 5
    for path in files:
        out = await diff_probe.replay(CORPUS, spec(), json.loads(path.read_text())["stories"], llm.embedder)
        for sid, value, outlets in AGREEMENTS:
            assert any(r["t"].endswith(f": {value}") and set(r["o"]) == outlets for r in out[sid]["shared"]), \
                f"{path.name}: {sid} lost the agreement on {value}"
