"""Thin synchronous HTTP client for the AI-Tutor API."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, cast
from urllib.parse import urlparse

import requests

from ai_tutor.app.config import get_settings


def safe_markdown_link(title: str, url: str, source: str = "") -> str:
    """Render a source line; non-http(s) URLs are shown as plain text (no XSS)."""
    scheme = urlparse(url).scheme.lower() if url else ""
    prefix = f"[{source}] " if source else ""
    if scheme in {"http", "https"}:
        return f"{prefix}[{title}]({url})"
    return f"{prefix}{title}"


class ApiClient:
    """Wraps the FastAPI backend for the Streamlit frontend."""

    def __init__(self, base_url: str = "http://localhost:8000", api_key: str = "") -> None:
        self._base = base_url.rstrip("/")
        # Explicit UI credential only — never fall back to backend Settings.api_key.
        self._api_key = api_key
        self._openai_key = get_settings().openai_api_key

    def _headers(self) -> dict[str, str]:
        if self._api_key:
            return {"X-API-Key": self._api_key}
        return {}

    def health(self) -> Dict[str, Any]:
        r = requests.get(f"{self._base}/health", timeout=5, headers=self._headers())
        r.raise_for_status()
        return cast(Dict[str, Any], r.json())

    def list_topics(self) -> List[Dict[str, Any]]:
        r = requests.get(f"{self._base}/api/topics", timeout=5, headers=self._headers())
        r.raise_for_status()
        return cast(List[Dict[str, Any]], r.json())

    def create_topic(self, name: str, description: Optional[str] = None) -> Dict[str, Any]:
        r = requests.post(
            f"{self._base}/api/topics",
            json={"name": name, "description": description},
            timeout=5,
            headers=self._headers(),
        )
        if r.status_code == 409:
            # Return existing topic by name.
            for t in self.list_topics():
                if t["name"] == name:
                    return t
        r.raise_for_status()
        return cast(Dict[str, Any], r.json())

    def ask(
        self, topic_id: str, question: str, max_sources: Optional[int] = None
    ) -> Dict[str, Any]:
        r = requests.post(
            f"{self._base}/api/topics/{topic_id}/ask",
            json={"question": question, "max_sources": max_sources},
            timeout=30,
            headers=self._headers(),
        )
        r.raise_for_status()
        return cast(Dict[str, Any], r.json())

    def create_note(self, topic_id: str, title: str, body: str, tags: List[str]) -> Dict[str, Any]:
        r = requests.post(
            f"{self._base}/api/topics/{topic_id}/notes",
            json={"title": title, "body": body, "tags": tags},
            timeout=10,
            headers=self._headers(),
        )
        r.raise_for_status()
        return cast(Dict[str, Any], r.json())

    def list_notes(self, topic_id: str, q: Optional[str] = None) -> List[Dict[str, Any]]:
        params = {"q": q} if q else {}
        r = requests.get(
            f"{self._base}/api/topics/{topic_id}/notes",
            params=params,
            timeout=10,
            headers=self._headers(),
        )
        r.raise_for_status()
        return cast(List[Dict[str, Any]], r.json())

    def update_note(self, note_id: str, **fields: Any) -> Dict[str, Any]:
        r = requests.put(
            f"{self._base}/api/notes/{note_id}", json=fields, timeout=10, headers=self._headers()
        )
        r.raise_for_status()
        return cast(Dict[str, Any], r.json())

    def delete_note(self, note_id: str) -> None:
        r = requests.delete(
            f"{self._base}/api/notes/{note_id}", timeout=10, headers=self._headers()
        )
        r.raise_for_status()

    def revision(self, topic_id: str) -> Dict[str, Any]:
        r = requests.get(
            f"{self._base}/api/topics/{topic_id}/revision", timeout=30, headers=self._headers()
        )
        r.raise_for_status()
        return cast(Dict[str, Any], r.json())
