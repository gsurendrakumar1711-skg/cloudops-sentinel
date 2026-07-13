from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.simulation.cpu import cpu_controller


@pytest.mark.parametrize(
    ("method", "path", "payload"),
    [
        ("post", "/simulation/latency", {"delay_ms": 100}),
        ("post", "/simulation/http-error", {"status_code": 500}),
        ("post", "/simulation/database-check", None),
        ("post", "/simulation/cpu", {"duration_seconds": 1, "intensity_percent": 10}),
        ("get", "/simulation/status", None),
    ],
)
def test_disabled_simulations_return_404(method: str, path: str, payload: dict | None) -> None:
    settings = Settings(database_url="sqlite+pysqlite:///:memory:", simulation_enabled=False)
    with TestClient(create_app(settings)) as disabled_client:
        response = disabled_client.request(method, path, json=payload)

    assert response.status_code == 404


@pytest.mark.parametrize("delay_ms", [99, 10_001])
def test_latency_validation(client: TestClient, delay_ms: int) -> None:
    assert client.post("/simulation/latency", json={"delay_ms": delay_ms}).status_code == 422


def test_valid_latency_simulation(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_sleep = AsyncMock()
    monkeypatch.setattr("app.simulation.router.asyncio.sleep", fake_sleep)

    response = client.post("/simulation/latency", json={"delay_ms": 100})

    assert response.status_code == 200
    assert response.json()["status"] == "completed"
    fake_sleep.assert_awaited_once_with(0.1)


@pytest.mark.parametrize("status_code", [500, 502, 503, 504])
def test_allowed_http_error_simulations(client: TestClient, status_code: int) -> None:
    response = client.post("/simulation/http-error", json={"status_code": status_code})

    assert response.status_code == status_code
    assert response.json()["simulation_type"] == "http_error"
    assert response.headers["X-Request-ID"]


@pytest.mark.parametrize("status_code", [400, 501, 505])
def test_unsupported_http_error_is_rejected(client: TestClient, status_code: int) -> None:
    assert (
        client.post("/simulation/http-error", json={"status_code": status_code}).status_code
        == 422
    )


def test_database_check_succeeds(client: TestClient) -> None:
    response = client.post("/simulation/database-check")

    assert response.status_code == 200
    assert response.json() == {"simulation_type": "database_check", "status": "reachable"}


@pytest.mark.parametrize("duration", [0, 16])
def test_cpu_duration_validation(client: TestClient, duration: int) -> None:
    response = client.post(
        "/simulation/cpu", json={"duration_seconds": duration, "intensity_percent": 10}
    )
    assert response.status_code == 422


@pytest.mark.parametrize("intensity", [9, 81])
def test_cpu_intensity_validation(client: TestClient, intensity: int) -> None:
    response = client.post(
        "/simulation/cpu", json={"duration_seconds": 1, "intensity_percent": intensity}
    )
    assert response.status_code == 422


def test_valid_cpu_simulation_and_active_status(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cpu_controller, "_launch", lambda *_: None)

    response = client.post(
        "/simulation/cpu", json={"duration_seconds": 1, "intensity_percent": 10}
    )
    status_response = client.get("/simulation/status")

    assert response.status_code == 202
    assert response.json()["status"] == "accepted"
    assert status_response.json()["active"] is True
    assert status_response.json()["simulation_type"] == "cpu"


def test_conflicting_cpu_simulation_returns_409(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cpu_controller, "_launch", lambda *_: None)
    payload = {"duration_seconds": 1, "intensity_percent": 10}

    assert client.post("/simulation/cpu", json=payload).status_code == 202
    assert client.post("/simulation/cpu", json=payload).status_code == 409


def test_status_endpoint_reports_inactive_state(client: TestClient) -> None:
    response = client.get("/simulation/status")

    assert response.status_code == 200
    assert response.json() == {
        "active": False,
        "simulation_type": None,
        "started_at": None,
        "expected_end_at": None,
        "status": "inactive",
    }
