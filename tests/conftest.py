"""Shared pytest fixtures (TDD)."""

from __future__ import annotations

import contextlib
import os
import tempfile
from pathlib import Path

import pytest

from ai_tutor.app.config import Settings
from ai_tutor.app.db import connection
from ai_tutor.app.db.connection import init_db


@pytest.fixture
def temp_db(monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point settings at a temp DB and (re)initialize schema."""
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    os.remove(path)
    p = Path(path)
    settings = Settings(openai_api_key="test", db_path=str(p))
    monkeypatch.setattr("ai_tutor.app.config.get_settings", lambda: settings)
    connection._local.conn = None  # type: ignore[attr-defined]
    init_db(str(p))
    yield str(p)
    for suffix in ("", "-wal", "-shm"):
        with contextlib.suppress(FileNotFoundError):
            Path(str(p) + suffix).unlink()
