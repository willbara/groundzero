"""scripts/llama.sh `run` starts the build Settings → Model chose (data/run/llama.cpu|gpu); every other command, and a
choice that isn't an installed build for that side, keeps the config's."""
from __future__ import annotations

import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest

REAL = Path(__file__).resolve().parents[2]
FAKE = "#!/bin/sh\necho \"{who} $@\"\n"


@pytest.fixture
def tree(tmp_path):
    (tmp_path / "scripts").mkdir()
    (tmp_path / "config").mkdir()
    shutil.copy(REAL / "scripts" / "llama.sh", tmp_path / "scripts" / "llama.sh")
    cfg = (REAL / "config" / "models.toml").read_text()
    (tmp_path / "config" / "models.toml").write_text(cfg)
    def fake(path: Path, who: str):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(FAKE.format(who=who))
        path.chmod(0o755)
    runtime = tomllib.loads(cfg)["runtime"]   # wherever the config puts the two default builds
    fake(tmp_path / runtime["llama_server_cpu"], "config-cpu")
    fake(tmp_path / runtime["llama_server_gpu"], "config-gpu")
    fake(tmp_path / ".local/llama-builds/b100-cpu/llama-server", "page-cpu")
    fake(tmp_path / ".local/llama-builds/b100-gpu-vulkan/llama-server", "page-vulkan")
    return tmp_path


def run(tree: Path, *args: str, choice: str | None = None, side: str = "cpu") -> str:
    (tree / "data/run").mkdir(parents=True, exist_ok=True)
    if choice:
        (tree / f"data/run/llama.{side}").write_text(choice + "\n")
    out = subprocess.run(["bash", str(tree / "scripts/llama.sh"), *args], capture_output=True, text=True, timeout=30, check=False,
                         env={"PATH": "/usr/bin:/bin", "HOME": str(tree)})
    return out.stdout + out.stderr


def test_run_uses_the_chosen_build_and_ignores_it_otherwise(tree):
    assert run(tree, "run", "chat").startswith("config-cpu ")
    assert run(tree, "run", "chat", choice="b100-cpu").startswith("page-cpu ")
    # hand-started servers (tests, benchmarks) and `print` never follow the page
    assert "page-cpu" not in run(tree, "print")


def test_a_choice_for_the_other_side_or_a_missing_build_is_ignored(tree):
    assert run(tree, "run", "chat", choice="b100-gpu").startswith("config-cpu ")      # not this side's
    assert run(tree, "run", "chat", choice="b999-cpu").startswith("config-cpu ")      # not installed
    assert run(tree, "run", "chat", choice="../../x").startswith("config-cpu ")       # not a build name


def test_the_chosen_side_follows_the_servers_cpu_or_gpu_choice(tree):
    (tree / "data/run").mkdir(parents=True, exist_ok=True)
    (tree / "data/run/chat.profile").write_text("gpu\n")
    assert run(tree, "run", "chat").startswith("config-gpu ")
    assert run(tree, "run", "chat", choice="b100-gpu-vulkan", side="gpu").startswith("page-vulkan ")
    assert run(tree, "run", "embed", choice="b100-gpu-vulkan").startswith("config-cpu ")


def test_reasoning_off_also_sends_a_budget_of_zero(tree):
    # with --reasoning off alone, Nemotron 3.5 still thought in 4 of 29 group checks and gave no JSON
    assert "--reasoning off --reasoning-budget 0" in run(tree, "run", "chat")
    (tree / "data/run").mkdir(parents=True, exist_ok=True)
    (tree / "data/run/chat.reasoning").write_text("on\n")
    assert "--reasoning-budget" not in run(tree, "run", "chat")
