"""The page keeps its own copy of the default settings, and "Reset settings" saves that copy to the server.
So the two must match."""
from __future__ import annotations

import ast
import re
from pathlib import Path

from gz.settings import DEFAULTS

STATE_JS = Path(__file__).resolve().parents[2] / "web" / "js" / "state.js"


def page_defaults() -> dict:
    """The page's DEFAULTS object: a plain literal with bare keys, read as Python."""
    js = STATE_JS.read_text()
    start = js.index("export const DEFAULTS = {") + len("export const DEFAULTS = ")
    literal = js[start:js.index("\n};", start) + 2]
    literal = re.sub(r"([{,]\s*)([A-Za-z_]\w*):", r'\1"\2":', literal)
    return ast.literal_eval(re.sub(r"\btrue\b", "True", re.sub(r"\bfalse\b", "False", literal)))


def test_page_and_server_defaults_match():
    assert page_defaults() == DEFAULTS


def test_summary_style_is_written_or_lines():
    import pytest

    from gz.settings import SettingsError, validate
    assert DEFAULTS["summaryStyle"] == "written" and validate({"summaryStyle": "lines"}) == {"summaryStyle": "lines"}
    with pytest.raises(SettingsError):
        validate({"summaryStyle": "headlines"})


def test_digest_sort_choices():
    import pytest

    from gz.settings import SettingsError, validate
    assert DEFAULTS["digestSort"] == "outlets"
    for v in ("outlets", "fewest", "newest", "oldest", "updated"):
        assert validate({"digestSort": v}) == {"digestSort": v}
    with pytest.raises(SettingsError):
        validate({"digestSort": "random"})
