"""Regression test for reproducible/offline install (GPT-5.6 review round 3, Finding 4)."""

from __future__ import annotations

from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def test_lockfile_exists_and_pins_tooling() -> None:
    lock = REPO / "requirements.lock.txt"
    assert lock.exists(), "requirements.lock.txt must be committed for reproducible installs"
    text = lock.read_text()
    # Core runtime deps must be pinned (==) so installs are reproducible.
    for pkg in ("fastapi", "streamlit", "openai", "pydantic"):
        assert f"{pkg}==" in text, f"{pkg} not pinned in lockfile"


def test_dev_lockfile_pins_quality_tools() -> None:
    dev = REPO / "requirements-dev.lock.txt"
    assert dev.exists(), "requirements-dev.lock.txt must pin dev/quality tools"
    text = dev.read_text()
    for pkg in ("pytest", "ruff", "mypy", "pre-commit"):
        assert f"{pkg}==" in text, f"{pkg} not pinned in dev lockfile"
