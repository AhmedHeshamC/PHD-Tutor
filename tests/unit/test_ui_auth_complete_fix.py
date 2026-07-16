"""Regression tests for complete UI auth coverage (GPT-5.6 review round 3, Finding 1)."""

from __future__ import annotations

from unittest import mock

from ai_tutor.ui.client import ApiClient


def _client() -> ApiClient:
    c = ApiClient("http://test", api_key="DEMOKEY")
    return c


def test_list_notes_sends_key() -> None:
    c = _client()
    with mock.patch("requests.get") as m:
        resp = mock.Mock()
        resp.json.return_value = []
        resp.raise_for_status.return_value = None
        m.return_value = resp
        c.list_notes("tid", q="x")
        assert m.call_args.kwargs["headers"]["X-API-Key"] == "DEMOKEY"


def test_update_note_sends_key() -> None:
    c = _client()
    with mock.patch("requests.put") as m:
        resp = mock.Mock()
        resp.json.return_value = {}
        resp.raise_for_status.return_value = None
        m.return_value = resp
        c.update_note("nid", body="b")
        assert m.call_args.kwargs["headers"]["X-API-Key"] == "DEMOKEY"


def test_delete_note_sends_key() -> None:
    c = _client()
    with mock.patch("requests.delete") as m:
        resp = mock.Mock()
        resp.raise_for_status.return_value = None
        m.return_value = resp
        c.delete_note("nid")
        assert m.call_args.kwargs["headers"]["X-API-Key"] == "DEMOKEY"


def test_revision_sends_key() -> None:
    c = _client()
    with mock.patch("requests.get") as m:
        resp = mock.Mock()
        resp.json.return_value = {}
        resp.raise_for_status.return_value = None
        m.return_value = resp
        c.revision("tid")
        assert m.call_args.kwargs["headers"]["X-API-Key"] == "DEMOKEY"
