"""Smoke tests for the UI API client (mocked requests)."""

from __future__ import annotations

from unittest import mock

from ai_tutor.ui.client import ApiClient


def _client() -> ApiClient:
    c = ApiClient("http://test")
    return c


def test_health() -> None:
    c = _client()
    with mock.patch("requests.get") as g:
        g.return_value.json.return_value = {"status": "ok", "providers": ["pubmed"]}
        g.return_value.raise_for_status.return_value = None
        assert c.health()["status"] == "ok"


def test_create_topic_existing_returns_existing() -> None:
    c = _client()
    with mock.patch("requests.post") as p, mock.patch.object(ApiClient, "list_topics") as lt:
        resp = mock.Mock()
        resp.status_code = 409
        p.return_value = resp
        lt.return_value = [{"id": "abc", "name": "T"}]
        topic = c.create_topic("T")
        assert topic["id"] == "abc"


def test_ask() -> None:
    c = _client()
    with mock.patch("requests.post") as p:
        resp = mock.Mock()
        resp.json.return_value = {"answer": "A", "sources": [], "used_web": False}
        resp.raise_for_status.return_value = None
        p.return_value = resp
        out = c.ask("tid", "q")
        assert out["answer"] == "A"


def test_revision() -> None:
    c = _client()
    with mock.patch("requests.get") as g:
        resp = mock.Mock()
        resp.json.return_value = {"summary": "s", "key_points": ["p"], "note_count": 1}
        resp.raise_for_status.return_value = None
        g.return_value = resp
        assert c.revision("tid")["note_count"] == 1
