"""Headlines draws about 100 articles and adds the next 100 near the bottom. Search and filters cover them all."""
from __future__ import annotations

import pytest

sync_api = pytest.importorskip("playwright.sync_api")

IDS = "() => [...document.querySelectorAll('#hlResults [data-act=\"bookmark\"]')].map(b => b.dataset.a)"


def to_bottom(page) -> None:
    page.evaluate("() => { const v = document.querySelector('#view'); v.scrollTop = v.scrollHeight; }")

