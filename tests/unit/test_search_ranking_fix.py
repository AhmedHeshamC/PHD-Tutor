"""Regression tests for search ranking fixes (GPT-5.6 review findings)."""

from __future__ import annotations

from ai_tutor.app.schemas import SearchResult
from ai_tutor.app.search.base import top_k


def _r(title: str, score: float, source: str = "g") -> SearchResult:
    return SearchResult(
        title=title, url=f"https://e.com/{title}", snippet="", source=source, score=score
    )


def test_top_k_keeps_all_equal_scores() -> None:
    """Finding 2: equal scores must NOT collapse via dict-key collision."""
    res = [_r(f"u{i}", 1.0) for i in range(8)]
    out = top_k(res, 8)
    assert len(out) == 8


def test_top_k_mixed_sources_keeps_more_than_two() -> None:
    """Finding 2: mixed Google(1.0) + PubMed(1.2) should return > 2."""
    res = [_r(f"g{i}", 1.0, "google") for i in range(5)] + [
        _r(f"p{i}", 1.2, "pubmed") for i in range(5)
    ]
    out = top_k(res, 10)
    assert len(out) == 10


def test_top_k_limits_to_k() -> None:
    res = [_r(f"u{i}", float(i)) for i in range(10)]
    out = top_k(res, 3)
    assert len(out) == 3
    assert [r.score for r in out] == [9.0, 8.0, 7.0]


def test_top_k_zero() -> None:
    assert top_k([_r("a", 1.0)], 0) == []
