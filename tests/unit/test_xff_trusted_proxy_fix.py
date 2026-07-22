"""TDD: X-Forwarded-For only honored behind trusted proxies (rev #5)."""

from __future__ import annotations

from ai_tutor.app.config import Settings
from ai_tutor.app.main import _get_client_ip


class _Client:
    def __init__(self, host: str | None) -> None:
        self.host = host


class _Req:
    def __init__(self, host: str | None, forwarded: str | None = None) -> None:
        self.client = _Client(host) if host is not None else None
        self.headers: dict[str, str] = {}
        if forwarded is not None:
            self.headers["x-forwarded-for"] = forwarded


def test_xff_ignored_when_proxy_not_trusted() -> None:
    """Spoofed X-Forwarded-For from an untrusted client must be ignored."""
    settings = Settings(openai_api_key="x", trusted_proxies="")
    ip = _get_client_ip(_Req("1.2.3.4", "9.9.9.9"), settings)
    assert ip == "1.2.3.4"


def test_xff_honored_when_proxy_trusted() -> None:
    settings = Settings(openai_api_key="x", trusted_proxies="10.0.0.1,127.0.0.1")
    ip = _get_client_ip(_Req("10.0.0.1", "203.0.113.5, 10.0.0.1"), settings)
    assert ip == "203.0.113.5"


def test_xff_missing_falls_back_to_client_host() -> None:
    settings = Settings(openai_api_key="x", trusted_proxies="10.0.0.1")
    ip = _get_client_ip(_Req("10.0.0.1"), settings)
    assert ip == "10.0.0.1"
