"""UI regression: screenshots of every view of the served app (fixture DB, frozen clock).

tests/golden/screens_live/  the server-driven UI since phase 7, where simulated values (runs, clock,
                            benchmark, workers, model settings) were replaced by real ones. This test
                            compares against it. After an intended visual change, re-baseline with
                            GZ_UPDATE_SCREENS=1 uv run pytest tests/integration/test_ui_screens.py
Fonts and remote images are blocked, so only real rendering changes show up. The latest shots are
written to tests/golden/screens_current/ for inspection.
"""
from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("playwright")

GOLDEN = Path(__file__).resolve().parents[1] / "golden" / "screens_live"
CURRENT = Path(__file__).resolve().parents[1] / "golden" / "screens_current"
MAX_DIFF = 0.002  # fraction of pixels allowed to differ

