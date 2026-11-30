"""The shipped systemd units and the installer must agree.

systemd ignores `After=` (and friends) that name a unit which is never installed, so a typo here
silently drops the ordering the app relies on when it starts on the homelab.
"""
from __future__ import annotations

import configparser
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
UNITS = ROOT / "deploy" / "systemd"
INSTALLER = ROOT / "scripts" / "install_units.sh"
DEPENDENCIES = ("After", "Before", "Wants", "Requires")
TARGETS = {"network.target", "network-online.target", "default.target", "graphical.target"}


def _unit_files() -> list[Path]:
    return sorted(UNITS.glob("*.service"))


def _parse(path: Path) -> configparser.ConfigParser:
    cp = configparser.ConfigParser(interpolation=None, strict=False)
    cp.optionxform = str.lower
    cp.read(path)
    return cp


def _enabled_instances() -> set[str]:
    """The units install_units.sh turns on, normalised to their .service names."""
    script = INSTALLER.read_text()
    names = {n for line in re.findall(r"systemctl --user enable --now ([^;\n]+)", script)
             for n in line.split()}
    return {n if n.endswith(".service") else f"{n}.service" for n in names}


def _known_units() -> set[str]:
    return {p.name for p in _unit_files()} | _enabled_instances() | TARGETS


def test_dependencies_name_units_that_are_actually_installed():
    known = _known_units()
    for path in _unit_files():
        unit = _parse(path)
        for key in DEPENDENCIES:
            for name in unit.get("Unit", key, fallback="").split():
                assert name in known, f"{path.name}: {key}={name} names no installed or enabled unit"


def test_app_starts_after_both_model_servers():
    after = _parse(UNITS / "groundzero.service").get("Unit", "After", fallback="").split()
    for instance in ("groundzero-llama@chat.service", "groundzero-llama@embed.service"):
        assert instance in after, f"app no longer waits for {instance}"


def test_app_does_not_require_the_model_servers():
    # The model can be Off; the app must still start when no llama-server is enabled.
    unit = _parse(UNITS / "groundzero.service")
    assert "groundzero-llama" not in unit.get("Unit", "Requires", fallback="")


def test_installer_substitutes_every_placeholder():
    script = INSTALLER.read_text()
    substituted = set(re.findall(r"s\|@([A-Z]+)@\|", script))
    used = {p for path in _unit_files() for p in re.findall(r"@([A-Z]+)@", path.read_text())}
    assert used <= substituted, f"installer leaves placeholders unresolved: {used - substituted}"
