"""The clustering eval harness runs offline (fake embedder), and with -m llm guards the recorded baseline."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
BASELINE = ROOT / "tests" / "golden" / "cluster_baseline.json"


def _run(*args) -> str:
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "eval_cluster.py"), *args], capture_output=True,
                       text=True, timeout=300)
    assert r.returncode == 0, r.stderr
    return r.stdout


def test_harness_offline_smoke(needs_demo):
    out = _run("--fake", "--sim", "0.3")
    assert "84 labelled into 20 stories" in out
    f1 = float(out.strip().splitlines()[-1].split()[3])
    assert 0.3 < f1 <= 1.0


def test_harness_refuses_fake_baseline(needs_demo):
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "eval_cluster.py"), "--fake", "--write-baseline"],
                       capture_output=True, text=True, timeout=300)
    assert r.returncode != 0 and "refusing" in (r.stderr + r.stdout)


@pytest.mark.llm
def test_no_regression_against_baseline(needs_demo):
    if not BASELINE.exists():
        pytest.skip("no baseline yet: run scripts/eval_cluster.py --write-baseline with the embed server up")
    base = json.loads(BASELINE.read_text())
    out = _run("--sim", str(base["sim"]), "--window", str(base["window_h"]))
    f1 = float(out.strip().splitlines()[-1].split()[3])
    assert f1 >= base["f1"] - 0.005, f"cluster F1 {f1} regressed below baseline {base['f1']}"
