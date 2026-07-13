from fastapi.testclient import TestClient

from conftest import FakeDockerClient


def test_health_and_metrics(client: TestClient) -> None:
    assert client.get("/health/live").json() == {"status": "alive"}
    assert client.get("/health/ready").json() == {"status": "ready"}
    metrics = client.get("/metrics")
    assert metrics.status_code == 200
    assert "cloudops_recovery_agent_application_info" in metrics.text


def test_diagnostics_requires_valid_token(client: TestClient) -> None:
    path = "/api/v1/diagnostics/booking-service"
    assert client.get(path).status_code == 401
    assert client.get(path, headers={"Authorization": "Bearer wrong"}).status_code == 403


def test_booking_diagnostics_is_allowlisted_bounded_and_redacted(
    client: TestClient,
    auth_headers: dict[str, str],
    fake_docker: FakeDockerClient,
) -> None:
    response = client.get("/api/v1/diagnostics/booking-service", headers=auth_headers)
    body = response.json()
    assert response.status_code == 200
    assert body["container_found"] is True
    assert body["container_status"] == "running"
    assert len(body["recent_logs"]) <= 50
    assert "must-not-leak" not in str(body)
    labels = fake_docker.containers.last_filters["label"]
    assert "com.docker.compose.service=booking-service" in labels
    assert all("postgres" not in label for label in labels)
    assert "environment" not in body
    assert "mounts" not in body


def test_restart_requires_auth_request_id_and_idempotency_key(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    path = "/api/v1/actions/restart-booking-service"
    assert client.post(path).status_code == 401
    assert client.post(path, headers=auth_headers).status_code == 400
    assert (
        client.post(path, headers={**auth_headers, "X-Request-ID": "request-1"}).status_code
        == 400
    )


def test_allowlisted_restart_and_idempotent_replay(
    client: TestClient,
    auth_headers: dict[str, str],
    fake_docker: FakeDockerClient,
) -> None:
    headers = {
        **auth_headers,
        "X-Request-ID": "restart-request-1",
        "Idempotency-Key": "restart-key-0001",
    }
    first = client.post("/api/v1/actions/restart-booking-service", headers=headers)
    second = client.post("/api/v1/actions/restart-booking-service", headers=headers)
    assert first.status_code == 200
    assert first.json()["target_service"] == "booking-service"
    assert first.json()["idempotent_replay"] is False
    assert second.json()["idempotent_replay"] is True
    assert fake_docker.container.restart_calls == 1


def test_no_arbitrary_exec_delete_or_target_endpoints(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    assert client.get("/api/v1/diagnostics/postgres", headers=auth_headers).status_code == 404
    assert client.post("/api/v1/actions/exec", headers=auth_headers).status_code == 404
    assert client.delete("/api/v1/containers/booking-service", headers=auth_headers).status_code == 404
    assert client.post("/api/v1/actions/restart/postgres", headers=auth_headers).status_code == 404
