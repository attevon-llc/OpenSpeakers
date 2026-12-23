"""A request that waits too long for a database connection answers 503 with Retry-After (DB8)."""

from __future__ import annotations

from collections.abc import Callable, Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import TimeoutError as PoolTimeoutError

from app.core.database import POOL_TIMEOUT_SECONDS, engine, get_db
from app.main import app


def _failing_db(error: Exception) -> Callable[[], Iterator[None]]:
    def dependency() -> Iterator[None]:
        raise error
        yield

    return dependency


@pytest.fixture
def client() -> TestClient:
    return TestClient(app, raise_server_exceptions=False)


def test_a_pool_timeout_is_a_503_with_retry_after(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(app.dependency_overrides, get_db, _failing_db(PoolTimeoutError("busy")))
    response = client.get("/api/voices")
    assert response.status_code == 503, response.text
    assert response.headers["Retry-After"] == str(POOL_TIMEOUT_SECONDS)
    assert response.json()["detail"] == "The server is busy; try again shortly"


def test_other_errors_keep_their_codes(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(app.dependency_overrides, get_db, _failing_db(ValueError("bug")))
    assert client.get("/api/voices").status_code == 500
    assert client.get("/api/no-such-route").status_code == 404


def test_the_pool_waits_five_seconds_not_thirty() -> None:
    assert engine.pool.timeout() == POOL_TIMEOUT_SECONDS == 5
