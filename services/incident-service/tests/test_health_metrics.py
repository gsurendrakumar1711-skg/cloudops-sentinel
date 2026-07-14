from collections.abc import Callable
from unittest.mock import patch
from uuid import UUID

from fastapi.testclient import TestClient
from prometheus_client import CONTENT_TYPE_LATEST

from app.main import create_app
from app.observability.metrics import REGISTRY, refresh_persistence_metrics


def metric_value(name: str, labels: dict[str, str]) -> float:
    for metric in REGISTRY.collect():
        for sample in metric.samples:
            if sample.name == name and sample.labels == labels:
                return sample.value
    return 0


def test_liveness_and_request_id(client: TestClient) -> None:
    response = client.get("/health/live")
    assert response.status_code == 200
    assert response.json() == {"status": "alive"}
    UUID(response.headers["X-Request-ID"])


def test_incoming_request_id_is_preserved(client: TestClient) -> None:
    response = client.get("/health/live", headers={"X-Request-ID": "incident-request-1"})
    assert response.headers["X-Request-ID"] == "incident-request-1"


def test_readiness_with_database(client: TestClient) -> None:
    response = client.get("/health/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready"}
    assert metric_value("cloudops_incident_readiness_status", {}) == 1


def test_readiness_failure_returns_503(client: TestClient) -> None:
    with patch("app.api.routes.health.database_is_ready", return_value=False):
        response = client.get("/health/ready")
    assert response.status_code == 503
    assert response.json() == {"status": "not_ready"}


def test_metrics_endpoint(client: TestClient) -> None:
    response = client.get("/metrics")
    assert response.status_code == 200
    assert response.headers["content-type"] == CONTENT_TYPE_LATEST
    assert "cloudops_incident_application_info" in response.text
    assert "cloudops_incident_processing_duration_seconds_bucket" in response.text


def test_repeated_application_creation_has_no_duplicate_registry_errors() -> None:
    first = create_app()
    second = create_app()
    assert first is not second
    assert list(REGISTRY.collect())


def test_recovery_meta_incident_is_excluded_from_active_critical_gauge(
    client: TestClient,
    webhook_headers: dict[str, str],
    payload_factory: Callable[..., dict],
) -> None:
    client.post(
        "/api/v1/alerts/alertmanager",
        json=payload_factory(
            alert_name="CriticalIncidentNotRecovered",
            fingerprint="meta-metric-excluded",
            severity="critical",
            service="booking-service",
        ),
        headers=webhook_headers,
    )
    refresh_persistence_metrics()
    assert metric_value(
        "cloudops_incident_active_incidents", {"severity": "critical"}
    ) == 0

    client.post(
        "/api/v1/alerts/alertmanager",
        json=payload_factory(
            alert_name="BookingServiceDown",
            fingerprint="booking-metric-included",
            severity="critical",
            service="booking-service",
        ),
        headers=webhook_headers,
    )
    refresh_persistence_metrics()
    assert metric_value(
        "cloudops_incident_active_incidents", {"severity": "critical"}
    ) == 1
