"""The app caps glibc's malloc arenas itself, so its memory doesn't grow with its threads (gz/memory.py)."""
from __future__ import annotations

import os
import platform
import subprocess
import sys

import pytest

from gz import memory

GLIBC = platform.libc_ver()[0] == "glibc"


@pytest.mark.skipif(not GLIBC, reason="glibc only")
def test_the_cap_is_set_and_trim_runs():
    assert memory.limit_arenas() is True
    assert memory.limit_arenas() is True  # again: nothing changes
    memory.trim()


def test_an_environment_setting_wins(monkeypatch):
    monkeypatch.setenv("MALLOC_ARENA_MAX", "4")
    assert memory.limit_arenas() is True


@pytest.mark.skipif(not GLIBC, reason="glibc only")
def test_loading_the_server_sets_the_cap():
    """uvicorn imports gz.server, whose `app` is made at import: the cap is in force before any thread starts."""
    code = "from gz import memory\nassert not memory._limited\nimport gz.server\nassert memory._limited\n"
    env = {k: v for k, v in os.environ.items() if k != "MALLOC_ARENA_MAX"}
    subprocess.run([sys.executable, "-c", code], check=True, env=env)
