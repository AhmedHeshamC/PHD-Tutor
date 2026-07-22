"""TDD for rate-limiter memory-leak and trusted-proxy fixes."""

from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from ai_tutor.app.config import Settings
from ai_tutor.app.db import connection
from ai_tutor.app.db.connection import init_db
from ai_tutor.app.main import _rate_limit, create_app


@pytest.fixture
def rate_client(monkeypatch: pytest.MonkeyPatch, tmp_path) -> TestClient:
    db = str(tmp_path / "rate.db")
    settings = Settings(
        openai_api_key="x",
        db_path=db,
        rate_limit_per_minute=2,
    )
    monkeypatch.setattr("ai_tutor.app.config.get_settings", lambda: settings)
    connection._local.conn = None  # type: ignore[attr-defined]
    init_db(db)
    # Isolate rate limiter state so other tests cannot pollute this fixture.
    import ai_tutor.app.main as main_mod

    main_mod._RATE_BUCKETS.clear()
    app = create_app(settings)
    with TestClient(app) as c:
        yield c


def test_rate_limit_enforced(rate_client: TestClient) -> None:
    """After N rate-limited requests, further ones are 429."""
    # With rate_limit_per_minute=2, the third mutating request is blocked.
    r1 = rate_client.post("/api/topics", json={"name": "Rate1"})
    assert r1.status_code == 201
    tid1 = r1.json()["id"]
    r2 = rate_client.delete(f"/api/topics/{tid1}")
    assert r2.status_code == 204
    # Third mutating request -> 429
    r3 = rate_client.post("/api/topics", json={"name": "Rate3"})
    assert r3.status_code == 429


def test_rate_limit_memory_leak_eviction(monkeypatch: pytest.MonkeyPatch) -> None:
    """Buckets are swept under memory pressure to prevent unbounded growth."""
    import ai_tutor.app.main as main_mod

    # Reset state
    main_mod._RATE_BUCKETS.clear()

    class _FakeRequest:
        def __init__(self, host: str) -> None:
            self.client = type("Client", (), {"host": host})()
            self.headers: dict[str, str] = {}

    settings = Settings(openai_api_key="x", rate_limit_per_minute=10)
    # Well beyond the sweep threshold so the next request triggers a global sweep.
    for i in range(2000):
        _rate_limit(_FakeRequest(f"1.2.3.{i}"), settings)

    assert len(main_mod._RATE_BUCKETS) == 2000

    # Advance time past the window so every entry becomes stale
    base = time.monotonic()
    monkeypatch.setattr("ai_tutor.app.main.time.monotonic", lambda: base + 120)

    # A new request triggers the bounded sweep
    _rate_limit(_FakeRequest("9.9.9.9"), settings)

    # All stale buckets must have been evicted; only the trigger IP remains.
    assert (
        len(main_mod._RATE_BUCKETS) <= 1
    ), f"Rate limiter leaked {len(main_mod._RATE_BUCKETS)} entries"


def test_rate_limit_lazy_eviction_per_ip(monkeypatch: pytest.MonkeyPatch) -> None:
    """A returning IP with a stale bucket is evicted and refreshed lazily."""
    import ai_tutor.app.main as main_mod

    main_mod._RATE_BUCKETS.clear()

    class _FakeRequest:
        def __init__(self, host: str) -> None:
            self.client = type("Client", (), {"host": host})()
            self.headers: dict[str, str] = {}

    settings = Settings(openai_api_key="x", rate_limit_per_minute=5)
    _rate_limit(_FakeRequest("1.1.1.1"), settings)
    assert "1.1.1.1" in main_mod._RATE_BUCKETS

    base = time.monotonic()
    monkeypatch.setattr("ai_tutor.app.main.time.monotonic", lambda: base + 120)
    _rate_limit(_FakeRequest("1.1.1.1"), settings)
    assert main_mod._RATE_BUCKETS["1.1.1.1"] == [base + 120]


def test_rate_limit_respects_x_forwarded_for(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    """When behind a trusted proxy, X-Forwarded-For should identify the real client."""
    db = str(tmp_path / "xff.db")
    settings = Settings(
        openai_api_key="x",
        db_path=db,
        rate_limit_per_minute=2,
        trusted_proxies="testclient",  # Starlette TestClient peer host
    )
    monkeypatch.setattr("ai_tutor.app.config.get_settings", lambda: settings)
    connection._local.conn = None  # type: ignore[attr-defined]
    init_db(db)
    import ai_tutor.app.main as main_mod

    main_mod._RATE_BUCKETS.clear()
    app = create_app(settings)
    with TestClient(app) as client:
        # Exhaust the limit for the forwarded client IP.
        h = {"X-Forwarded-For": "10.0.0.1"}
        assert client.post("/api/topics", json={"name": "XFF1"}, headers=h).status_code == 201
        tid = client.post("/api/topics", json={"name": "XFF2"}, headers=h).json()["id"]
        client.delete(f"/api/topics/{tid}", headers=h)
        # Third request from same forwarded IP is limited.
        r = client.post("/api/topics", json={"name": "XFF3"}, headers=h)
        assert r.status_code == 429
