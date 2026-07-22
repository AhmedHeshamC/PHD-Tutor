"""TDD: UI least-privilege API key + safe URL rendering (rev #7/#21)."""

from __future__ import annotations

import pytest

from ai_tutor.ui.client import ApiClient


def test_api_client_does_not_fallback_to_backend_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """UI must not pull backend API_KEY from settings when unset."""
    from ai_tutor.app.config import Settings

    monkeypatch.setattr(
        "ai_tutor.ui.client.get_settings",
        lambda: Settings(openai_api_key="sk-openai", api_key="backend-secret", allowed_origin="x"),
    )
    client = ApiClient("http://localhost:8000", api_key="")
    assert client._api_key == ""
    assert "X-API-Key" not in client._headers()


def test_safe_markdown_link_rejects_javascript() -> None:
    from ai_tutor.ui.client import safe_markdown_link

    link = safe_markdown_link("Evil", "javascript:alert(1)", source="google")
    assert "javascript:" not in link
    assert "Evil" in link


def test_safe_markdown_link_allows_https() -> None:
    from ai_tutor.ui.client import safe_markdown_link

    link = safe_markdown_link("Good", "https://example.com/a", source="google")
    assert "https://example.com/a" in link
    assert "Good" in link
