"""Opening the app contacts no other host: fonts, icons and article images all come from the app."""
from __future__ import annotations

import re
from pathlib import Path

WEB = Path(__file__).resolve().parents[2] / "web"
FAMILIES = ("Inter", "JetBrains Mono", "Source Serif 4")


def test_every_font_rule_has_its_file_and_a_licence(any_client):
    css = (WEB / "fonts" / "fonts.css").read_text()
    named = set(re.findall(r"url\(([^)]+)\)", css))
    assert named == {p.name for p in (WEB / "fonts").glob("*.woff2")}
    assert set(re.findall(r"font-family: '([^']+)'", css)) == set(FAMILIES)
    for family in FAMILIES:  # the Open Font License travels with the files
        licence = WEB / "fonts" / f"{family.lower().replace(' ', '-')}-OFL.txt"
        assert "SIL Open Font License" in licence.read_text(), licence.name
    r = any_client.get(f"/fonts/{sorted(named)[0]}")
    assert r.status_code == 200 and r.content[:4] == b"wOF2" and r.headers["content-type"] == "font/woff2"
    for name in ("index.html", "styles.css", "fonts/fonts.css"):
        assert not re.search(r"""(href=|src=|url\()\s*["']?(https?:)?//""", (WEB / name).read_text()), name

