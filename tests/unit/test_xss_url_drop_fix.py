"""TDD: drop non-http(s) search URLs before they reach the UI (rev #7/#34)."""

from __future__ import annotations

from ai_tutor.app.schemas import SearchResult
from ai_tutor.app.search.base import dedupe, is_safe_url


def test_is_safe_url_accepts_http_https() -> None:
    assert is_safe_url("https://example.com/path") is True
    assert is_safe_url("http://example.com") is True


def test_is_safe_url_rejects_javascript_and_data() -> None:
    assert is_safe_url("javascript:alert(1)") is False
    assert is_safe_url("data:text/html,<script>") is False
    assert is_safe_url("file:///etc/passwd") is False
    assert is_safe_url("") is False


def test_dedupe_drops_unsafe_urls() -> None:
    results = [
        SearchResult(
            title="XSS",
            url="javascript:alert(1)",
            snippet="x",
            source="google",
            score=2.0,
        ),
        SearchResult(
            title="OK",
            url="https://safe.example/a",
            snippet="y",
            source="google",
            score=1.0,
        ),
        SearchResult(
            title="Data",
            url="data:text/html,hi",
            snippet="z",
            source="bing",
            score=1.5,
        ),
    ]
    out = dedupe(results)
    assert len(out) == 1
    assert out[0].url == "https://safe.example/a"
