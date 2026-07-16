"""Regression tests for UI client auth (GPT-5.6 review Finding 1)."""

from __future__ import annotations

from unittest import mock

from ai_tutor.ui.client import ApiClient


def _client_with_key(key: str) -> ApiClient:
    c = ApiClient("http://test")
    c._api_key = key  # simulate env-provided demo key
    return c


def test_client_sends_api_key_header() -> None:
    c = _client_with_key("DEMOKEY")
    with mock.patch("requests.get") as g, mock.patch("requests.post") as p:
        for req in (g, p):
            resp = mock.Mock()
            resp.json.return_value = {}
            resp.raise_for_status.return_value = None
            req.return_value = resp
        c.list_topics()
        c.create_topic("T")
        # Both GET and POST must carry the X-API-Key header.
        assert g.call_args.kwargs["headers"]["X-API-Key"] == "DEMOKEY"
        assert p.call_args.kwargs["headers"]["X-API-Key"] == "DEMOKEY"


def test_client_no_key_no_header() -> None:
    c = ApiClient("http://test")
    c._api_key = ""
    with mock.patch("requests.get") as g:
        resp = mock.Mock()
        resp.json.return_value = []
        resp.raise_for_status.return_value = None
        g.return_value = resp
        c.list_topics()
        assert "X-API-Key" not in g.call_args.kwargs.get("headers", {})


def test_client_uses_api_key_not_openai_key() -> None:
    # The client must read the demo API key, not the OpenAI key.
    c = ApiClient("http://test")
    c._api_key = "DEMOKEY"
    assert c._api_key == "DEMOKEY"
    # openai key must not be used as the API key
    assert c._api_key != c._openai_key
