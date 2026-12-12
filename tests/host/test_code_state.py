"""tests/target/run.py code_state(): a git failure must never read as a clean tree."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "target"))

import run  # noqa: E402


def test_a_git_failure_is_not_clean(tmp_path, monkeypatch):
    assert run.code_state() in ("clean", "dirty")
    monkeypatch.setattr(run, "ROOT", tmp_path)  # not a git work tree: git status fails
    assert run.code_state().startswith("unknown")
