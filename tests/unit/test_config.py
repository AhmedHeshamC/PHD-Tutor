"""Unit tests for configuration."""

from __future__ import annotations

from ai_tutor.app.config import Settings


def test_defaults() -> None:
    s = Settings(openai_api_key="", google_api_key="", bing_api_key="")
    assert s.openai_model == "gpt-5.6"
    assert s.search_timeout_s == 5.0
    assert s.has_openai is False


def test_has_openai_true() -> None:
    s = Settings(openai_api_key="sk-x")
    assert s.has_openai is True


def test_enabled_providers_pubmed_always() -> None:
    s = Settings(openai_api_key="", google_api_key="", bing_api_key="")
    assert s.enabled_search_providers() == ["pubmed"]


def test_enabled_providers_with_keys() -> None:
    s = Settings(
        openai_api_key="sk-x",
        google_api_key="gk",
        google_cse_id="cse",
        bing_api_key="bk",
    )
    enabled = s.enabled_search_providers()
    assert enabled == ["google", "bing", "pubmed"]
