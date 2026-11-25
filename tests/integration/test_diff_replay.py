"""The figure cards on saved real model output (tests/golden/diff/rows-*.json), with the real embed server.

Needs data/corpus.db, the local-only frozen snapshot the saved rows came from. No chat model.
    uv run pytest -m llm -k replay
"""
from __future__ import annotations

import copy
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
# The one real difference these rows should be able to show: Orvane's one-day share price rise. It appears
# only in the seeds where both outlets worded the label the same way.
REAL_DIFFERENCE = ("t10", frozenset({"29%", "32%"}))
# Figures several outlets agree on, in every seed: (story, value, outlets)
AGREEMENTS = [("t01", "8,000", {"techcrunch", "epoch"}), ("t04", "16,000", {"malwarebytes", "techspot"}),
              ("t09", "68", {"epoch", "pbs", "guardianworld"}), ("t09", "9,700", {"epoch", "ars"})]


@pytest.fixture
async def llm():
    if not CORPUS.exists():
        pytest.skip("data/corpus.db is local-only and not present")
    built = services.build(get_config())
    st = await built.embed_client.status()
    if not st.ok:
        pytest.fail(f"embed server is {st.state}: start it with scripts/llama.sh start embed")
    yield built
    await built.aclose()


def spec() -> dict:
    return json.loads((DIFF / "stories.json").read_text())


async def test_replay_shows_no_false_cards_and_keeps_agreements(llm):
    files = sorted(DIFF.glob("rows-v4-s*.json"))
    assert len(files) == 5
    for path in files:
        out = await diff_probe.replay(CORPUS, spec(), json.loads(path.read_text())["stories"], llm.embedder)
        cards = {(sid, frozenset(v["v"] for v in g["vals"])) for sid, sf in out.items() for g in sf["numbers"]}
        assert cards <= {REAL_DIFFERENCE}, f"{path.name}: {cards}"
        for sid, value, outlets in AGREEMENTS:
            assert any(r["t"].endswith(f": {value}") and set(r["o"]) == outlets for r in out[sid]["shared"]), \
                f"{path.name}: {sid} lost the agreement on {value}"


async def test_replay_shows_a_planted_disagreement(llm):
    """One outlet's barrel count changed, in its article and in the model's row (in memory only). This is
    the easy case: the other outlet's label is identical. Reworded labels are mostly missed."""
    rows = json.loads((DIFF / "rows-v4-s42.json").read_text())["stories"]["t09"]
    planted = copy.deepcopy(rows)
    for r in planted:
        if r["q"]["o"] == "pbs" and r["kind"] == "figure" and r["t"] == "68":
            r["t"] = "86"
            r["q"]["t"] = r["q"]["t"].replace("68 barrels", "86 barrels")
    real_get = diff_probe.repo.get_article

    def get_article(db, article_id):
        a = real_get(db, article_id)
        return a.model_copy(update={"text": a.text.replace("68 barrels", "86 barrels")}) if a.feed == "pbs" else a

    one = {"stories": [s for s in spec()["stories"] if s["id"] == "t09"]}
    diff_probe.repo.get_article = get_article
    try:
        out = await diff_probe.replay(CORPUS, one, {"t09": planted}, llm.embedder)
    finally:
        diff_probe.repo.get_article = real_get
    assert [sorted(v["v"] for v in g["vals"]) for g in out["t09"]["numbers"]] == [["68", "86"]]
