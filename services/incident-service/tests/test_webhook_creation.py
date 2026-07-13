from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient

from app.models.entities import pending_incident_number
from app.observability.metrics import REGISTRY


def post_alert(
    client: TestClient, payload: dict, headers: dict[str, str]
):
    return client.post("/api/v1/alerts/alertmanager", json=payload, headers=headers)


def metric_value(name: str, labels: dict[str, str]) -> float:
    for metric in REGISTRY.collect():
        for sample in metric.samples:
            if sample.name == name and sample.labels == labels:
                return sample.value
    return 0


def test_pending_incident_number_fits_database_column() -> None:
    pending_number = pending_incident_number()
    assert pending_number.startswith("PENDING-")
    assert len(pending_number) <= 32


def test_missing_and_invalid_tokens_are_rejected(
    client: TestClient, payload_factory: Callable[..., dict]
) -> None:
    payload = payload_factory()
    assert client.post("/api/v1/alerts/alertmanager", json=payload).status_code == 401
    assert post_alert(client, payload, {"Authorization": "Bearer wrong"}).status_code == 403


@pytest.mark.parametrize("malformed", [{}, {"version": "4"}, "not-an-object"])
def test_malformed_payload_rejected(
    client: TestClient, webhook_headers: dict[str, str], malformed: object
) -> None:
    assert post_alert(client, malformed, webhook_headers).status_code == 400


def test_valid_alert_creates_complete_incident_foundation(
    client: TestClient,
    webhook_headers: dict[str, str],
    payload_factory: Callable[..., dict],
) -> None:
    before = metric_value(
        "cloudops_incident_incidents_created_total",
        {"severity": "critical", "category": "availability"},
    )
    response = post_alert(client, payload_factory(), webhook_headers)
    incident_id = response.json()["results"][0]["incident_id"]
    detail = client.get(f"/api/v1/incidents/{incident_id}").json()

    assert response.status_code == 202
    assert response.json()["results"][0]["action"] == "created"
    assert detail["incident_number"].startswith("INC-2026-")
    assert detail["service"]["name"] == "booking-service"
    assert detail["severity"] == "critical"
    assert detail["category"] == "availability"
    assert detail["occurrence_count"] == 1
    assert len(detail["alert_events"]) == 1
    assert detail["alert_events"][0]["alert_status"] == "firing"
    assert detail["audit_timeline"][0]["action"] == "incident_created"
    assert detail["recovery_attempts"] == []
    assert metric_value(
        "cloudops_incident_incidents_created_total",
        {"severity": "critical", "category": "availability"},
    ) == before + 1


@pytest.mark.parametrize(
    ("alert_name", "expected_severity", "expected_category"),
    [
        ("BookingServiceDown", "critical", "availability"),
        ("BookingServiceReadinessFailed", "critical", "dependency"),
        ("BookingServiceDatabaseErrors", "high", "database"),
        ("BookingServiceHighErrorRate", "warning", "errors"),
        ("BookingServiceHighLatency", "warning", "latency"),
        ("UnknownTravelAlert", "warning", "unknown"),
    ],
)
def test_severity_and_category_policy(
    client: TestClient,
    webhook_headers: dict[str, str],
    payload_factory: Callable[..., dict],
    alert_name: str,
    expected_severity: str,
    expected_category: str,
) -> None:
    payload = payload_factory(alert_name=alert_name, fingerprint=f"fp-{alert_name}")
    payload["alerts"][0]["labels"].pop("category")
    response = post_alert(client, payload, webhook_headers)
    detail = client.get(
        f"/api/v1/incidents/{response.json()['results'][0]['incident_id']}"
    ).json()
    assert detail["severity"] == expected_severity
    assert detail["category"] == expected_category


def test_valid_severity_label_has_priority(
    client: TestClient,
    webhook_headers: dict[str, str],
    payload_factory: Callable[..., dict],
) -> None:
    response = post_alert(
        client, payload_factory(severity="low", fingerprint="severity-priority"), webhook_headers
    )
    detail = client.get(
        f"/api/v1/incidents/{response.json()['results'][0]['incident_id']}"
    ).json()
    assert detail["severity"] == "low"


def test_multiple_alerts_are_processed_and_timestamps_parsed(
    client: TestClient,
    webhook_headers: dict[str, str],
    payload_factory: Callable[..., dict],
) -> None:
    payload = payload_factory()
    second = payload_factory(alert_name="BookingServiceHighLatency", fingerprint="latency-2")
    payload["alerts"].append(second["alerts"][0])
    response = post_alert(client, payload, webhook_headers)
    assert response.status_code == 202
    assert response.json()["accepted"] == 2
    first_id = response.json()["results"][0]["incident_id"]
    event = client.get(f"/api/v1/incidents/{first_id}").json()["alert_events"][0]
    assert event["starts_at"].startswith("2026-07-13T10:00:00")


def test_alertmanager_notification_reason_extension_is_accepted(
    client: TestClient,
    webhook_headers: dict[str, str],
    payload_factory: Callable[..., dict],
) -> None:
    payload = payload_factory(fingerprint="notification-reason")
    payload["notification_reason"] = "new_alert"
    response = post_alert(client, payload, webhook_headers)
    detail = client.get(
        f"/api/v1/incidents/{response.json()['results'][0]['incident_id']}"
    ).json()

    assert response.status_code == 202
    assert (
        detail["alert_events"][0]["payload_json"]["notification_reason"]
        == "new_alert"
    )


def test_bounded_validation_and_secret_payload_redaction(
    client: TestClient,
    webhook_headers: dict[str, str],
    payload_factory: Callable[..., dict],
) -> None:
    too_long = payload_factory(fingerprint="bounded-1")
    too_long["alerts"][0]["annotations"]["summary"] = "x" * 4001
    assert post_alert(client, too_long, webhook_headers).status_code == 400

    payload = payload_factory(fingerprint="redacted-1")
    payload["alerts"][0]["labels"]["api_token"] = "must-not-persist"
    response = post_alert(client, payload, webhook_headers)
    detail = client.get(
        f"/api/v1/incidents/{response.json()['results'][0]['incident_id']}"
    ).json()
    stored = detail["alert_events"][0]["payload_json"]
    assert "api_token" not in stored["alert"]["labels"]
    assert "must-not-persist" not in str(stored)
