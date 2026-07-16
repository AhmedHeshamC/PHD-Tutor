"""Regression tests for secure defaults (GPT-5.6 review round 3, Finding 5)."""

from __future__ import annotations

import pytest

from ai_tutor.app.config import Settings


def test_auth_without_allowed_origin_fails_fast() -> None:
    # Auth enabled but CORS left open (*) is unsafe -> must fail fast.
    with pytest.raises(ValueError):
        Settings(openai_api_key="x", api_key="SECRET", allowed_origin="")


def test_auth_with_allowed_origin_ok() -> None:
    s = Settings(openai_api_key="x", api_key="SECRET", allowed_origin="https://demo.example.com")
    assert s.auth_enabled is True


def test_no_auth_no_origin_ok() -> None:
    # Local/dev: no auth, no origin restriction (CORS *). Allowed.
    s = Settings(openai_api_key="x", api_key="", allowed_origin="")
    assert s.auth_enabled is False
