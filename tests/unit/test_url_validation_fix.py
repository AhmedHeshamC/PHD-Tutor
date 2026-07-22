"""TDD for URL scheme validation on search results."""

from __future__ import annotations

from ai_tutor.app.schemas import SearchResult
from ai_tutor.app.search.base import _normalize_url


def test_normalize_url_rejects_javascript() -> None:
    """javascript: URLs must be sanitized to empty or safe fallback."""
    bad = SearchResult(
        title="Click me",
        url="javascript:alert('xss')",
        snippet="bad",
        source="google",
    )
    norm = _normalize_url(bad.url)
    assert not norm.startswith("javascript"), "javascript: URL was not sanitized"


def test_normalize_url_accepts_https() -> None:
    good = SearchResult(
        title="Good",
        url="https://example.com/path",
        snippet="ok",
        source="google",
    )
    norm = _normalize_url(good.url)
    assert norm == "https://example.com/path"


def test_search_result_url_validation_required() -> None:
    """SearchResult should reject non-http(s) URLs at the schema level or in code."""
    # If the schema gains a validator, this test documents the requirement.
    # For now we test that the utility function normalizes safely.
    assert _normalize_url("http://safe.com") == "http://safe.com"
    assert _normalize_url("https://safe.com") == "https://safe.com"
