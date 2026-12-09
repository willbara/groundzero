"""The page keeps its own copy of the default settings, and "Reset settings" saves that copy to the server.
So the two must match."""
from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

from gz.settings import DEFAULTS, SettingsError, validate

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
    assert DEFAULTS["summaryStyle"] == "written" and validate({"summaryStyle": "lines"}) == {"summaryStyle": "lines"}
    with pytest.raises(SettingsError):
        validate({"summaryStyle": "headlines"})


def test_digest_sort_choices():
    assert DEFAULTS["digestSort"] == "outlets"
    for v in ("outlets", "fewest", "newest", "oldest", "updated"):
        assert validate({"digestSort": v}) == {"digestSort": v}
    with pytest.raises(SettingsError):
        validate({"digestSort": "random"})


@pytest.mark.parametrize(("key", "valid", "invalid"), [
    ("uiScale", range(90, 121, 5), (89, 121, 92, 100.5, "100", True)),
    ("readFont", ("sans", "serif", "mono"), ("cursive", 3)),
    ("readLeading", ("tight", "standard", "airy"), ("loose", 1.6)),
    ("readWidth", ("narrow", "standard", "wide"), ("full", 940)),
    ("paraGap", ("compact", "standard", "roomy"), ("tight", 14)),
    ("listDensity", ("comfortable", "compact"), ("roomy", False)),
    ("uiFont", ("sans", "system", "mono"), ("cursive", 3)),
    ("headFont", ("serif", "sans", "mono"), ("system", 3)),
])
def test_appearance_setting_validation(key, valid, invalid):
    for value in valid:
        assert validate({key: value}) == {key: value}
    for value in invalid:
        with pytest.raises(SettingsError, match=f"^{key}:"):
            validate({key: value})
