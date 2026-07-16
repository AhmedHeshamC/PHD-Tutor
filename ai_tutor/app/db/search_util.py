"""Safe FTS5 query construction (GPT-5.6 review Finding 4)."""

from __future__ import annotations

import re

# FTS5 boolean operators / structural tokens that are unsafe on their own.
_RESERVED = re.compile(r"^\s*(AND|OR|NOT|NEAR|\\b\d+\\b)\s*$", re.IGNORECASE)
_HAS_STRUCT = re.compile(r'["()*^\s]')


def is_safe_fts(query: str) -> bool:
    """Return True if the query can be safely passed to FTS5 MATCH.

    Rejects empty input, bare boolean operators, dangling operators, and
    unbalanced quotes/parens. A single term or space-joined terms are safe.
    """
    if not query or not query.strip():
        return False
    stripped = query.strip()
    # Reject if it is only a reserved operator.
    if _RESERVED.match(stripped):
        return False
    # Reject dangling operators (operator at start/end or doubled).
    if re.search(r"(^|\s)(AND|OR|NOT|NEAR)(\s|$)", stripped, re.IGNORECASE) and not re.search(
        r"\w+\s+(AND|OR|NOT|NEAR)\s+\w+", stripped, re.IGNORECASE
    ):
        return False
    # Balanced quotes.
    if stripped.count('"') % 2 != 0:
        return False
    # Balanced parens.
    if stripped.count("(") != stripped.count(")"):
        return False
    # Must contain at least one word token.
    return bool(re.search(r"\w", stripped))


def build_fts_query(query: str) -> str:
    """Build a safe FTS5 MATCH expression from free text.

    Each whitespace-separated token is quoted (doubling internal quotes and
    balancing any unterminated quote) and the tokens are AND-ed, so arbitrary
    punctuation cannot break the query syntax. Raises ValueError only if the
    input contains no usable token at all.
    """
    tokens = query.split()
    if not tokens:
        raise ValueError(f"Invalid FTS query: {query!r}")
    safe_tokens = []
    for t in tokens:
        # Balance quotes: if odd count, append one.
        if t.count(chr(34)) % 2 != 0:
            t = t + chr(34)
        safe_tokens.append(f'"{t.replace(chr(34), chr(34) * 2)}"')
    return " AND ".join(safe_tokens)
