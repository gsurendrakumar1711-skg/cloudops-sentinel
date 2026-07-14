from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from app.db.session import SessionLocal
from app.models.entities import Incident
from app.models.enums import IncidentStatus
from app.observability.metrics import REGISTRY


def send(client: TestClient, payload: dict, headers: dict[str, str]):
    return client.post("/api/v1/alerts/alertmanager", json=payload, headers=headers)


def metric_value(name: str, labels: dict[str, str]) -> float:
    for metric in REGISTRY.collect():
        for sample in metric.samples:
            if sample.name == name and sample.labels == labels:
                return sample.value
    return 0


def test_duplicate_alert_updates_existing_incident_and_persists_event(
    client: TestClient,
    webhook_headers: dict[str, str],
    payload_factory: Callable[..., dict],
) -> None:
    payload = payload_factory()
    before = metric_value(
        "cloudops_incident_incidents_deduplicated_total",
        {"alert_name": "BookingServiceDown"},
    )
    first = send(client, payload, webhook_headers)
    second = send(client, payload, webhook_headers)
    incident_id = first.json()["results"][0]["incident_id"]
    detail = client.get(f"/api/v1/incidents/{incident_id}").json()

    assert second.status_code == 202
    assert second.json()["results"][0] == {"action": "deduplicated", "incident_id": incident_id}
    assert client.get("/api/v1/incidents").json()["total"] == 1
    assert detail["occurrence_count"] == 2
    assert len(detail["alert_events"]) == 2
    assert any(entry["action"] == "alert_deduplicated" for entry in detail["audit_timeline"])
    assert metric_value(
        "cloudops_incident_incidents_deduplicated_total",
        {"alert_name": "BookingServiceDown"},
    ) == before + 1


def test_different_fingerprint_creates_separate_incident(
    client: TestClient,
    webhook_headers: dict[str, str],
    payload_factory: Callable[..., dict],
) -> None:
    send(client, payload_factory(fingerprint="fingerprint-a"), webhook_headers)
    send(client, payload_factory(fingerprint="fingerprint-b"), webhook_headers)
    assert client.get("/api/v1/incidents").json()["total"] == 2


def test_same_fingerprint_different_environment_is_not_deduplicated(
    client: TestClient,
    webhook_headers: dict[str, str],
    payload_factory: Callable[..., dict],
) -> None:
    send(client, payload_factory(fingerprint="same-fp", environment="development"), webhook_headers)
    send(client, payload_factory(fingerprint="same-fp", environment="staging"), webhook_headers)
    assert client.get("/api/v1/incidents").json()["total"] == 2


def test_alert_outside_deduplication_window_still_deduplicates_active_incident(
    client: TestClient,
    webhook_headers: dict[str, str],
    payload_factory: Callable[..., dict],
) -> None:
    first = send(client, payload_factory(fingerprint="old-window"), webhook_headers)
    incident_id = first.json()["results"][0]["incident_id"]
    with SessionLocal() as db:
        incident = db.get(Incident, incident_id)
        old_last_alert_at = datetime.now(UTC) - timedelta(seconds=301)
        incident.last_alert_at = old_last_alert_at
        db.commit()

    second = send(client, payload_factory(fingerprint="old-window"), webhook_headers)
    detail = client.get(f"/api/v1/incidents/{incident_id}").json()
    assert second.json()["results"][0] == {
        "action": "deduplicated",
        "incident_id": incident_id,
    }
    assert client.get("/api/v1/incidents").json()["total"] == 1
    assert detail["occurrence_count"] == 2
    updated_last_alert_at = datetime.fromisoformat(detail["last_alert_at"])
    if updated_last_alert_at.tzinfo is None:
        updated_last_alert_at = updated_last_alert_at.replace(tzinfo=UTC)
    assert updated_last_alert_at > old_last_alert_at
    assert len(detail["alert_events"]) == 2


def test_same_fingerprint_different_alert_name_or_service_is_separate(
    client: TestClient,
    webhook_headers: dict[str, str],
    payload_factory: Callable[..., dict],
) -> None:
    send(client, payload_factory(fingerprint="shared-correlation"), webhook_headers)
    send(
        client,
        payload_factory(
            alert_name="BookingServiceReadinessFailed",
            fingerprint="shared-correlation",
        ),
        webhook_headers,
    )
    send(
        client,
        payload_factory(
            fingerprint="shared-correlation",
            service="payments-service",
        ),
        webhook_headers,
    )
    assert client.get("/api/v1/incidents").json()["total"] == 3


def test_resolved_alert_updates_active_incident_and_is_idempotent(
    client: TestClient,
    webhook_headers: dict[str, str],
    payload_factory: Callable[..., dict],
) -> None:
    firing = send(client, payload_factory(fingerprint="resolve-me"), webhook_headers)
    incident_id = firing.json()["results"][0]["incident_id"]
    resolved_payload = payload_factory(fingerprint="resolve-me", status="resolved")
    resolved = send(client, resolved_payload, webhook_headers)
    duplicate_resolved = send(client, resolved_payload, webhook_headers)
    detail = client.get(f"/api/v1/incidents/{incident_id}").json()

    assert resolved.json()["results"][0]["action"] == "resolved"
    assert detail["status"] == "resolved"
    assert detail["resolved_at"] is not None
    assert detail["resolution_summary"] == "Alertmanager reported this alert as resolved."
    assert len(detail["alert_events"]) == 2
    assert detail["alert_events"][-1]["alert_status"] == "resolved"
    resolved_audit = next(
        entry
        for entry in detail["audit_timeline"]
        if entry["action"] == "alert_resolved_incident"
    )
    assert resolved_audit["previous_state"] == "open"
    assert resolved_audit["new_state"] == "resolved"
    assert resolved_audit["actor"] == "alertmanager"
    assert resolved_audit["details_json"]["alert_status"] == "resolved"
    assert duplicate_resolved.json()["results"][0] == {"action": "no_op", "incident_id": None}


def test_resolved_without_active_incident_is_no_op(
    client: TestClient,
    webhook_headers: dict[str, str],
    payload_factory: Callable[..., dict],
) -> None:
    response = send(
        client, payload_factory(fingerprint="never-fired", status="resolved"), webhook_headers
    )
    assert response.status_code == 202
    assert response.json()["results"][0] == {"action": "no_op", "incident_id": None}
    assert client.get("/api/v1/incidents").json()["total"] == 0


def test_new_firing_after_resolution_creates_new_incident(
    client: TestClient,
    webhook_headers: dict[str, str],
    payload_factory: Callable[..., dict],
) -> None:
    firing = send(client, payload_factory(fingerprint="future-fire"), webhook_headers)
    first_id = firing.json()["results"][0]["incident_id"]
    send(client, payload_factory(fingerprint="future-fire", status="resolved"), webhook_headers)
    future = send(client, payload_factory(fingerprint="future-fire"), webhook_headers)
    assert future.json()["results"][0]["action"] == "created"
    assert future.json()["results"][0]["incident_id"] != first_id


def test_new_firing_after_recovery_creates_new_incident(
    client: TestClient,
    webhook_headers: dict[str, str],
    payload_factory: Callable[..., dict],
) -> None:
    firing = send(client, payload_factory(fingerprint="recovered-fire"), webhook_headers)
    first_id = firing.json()["results"][0]["incident_id"]
    with SessionLocal() as db:
        incident = db.get(Incident, first_id)
        incident.status = IncidentStatus.recovered
        db.commit()

    future = send(client, payload_factory(fingerprint="recovered-fire"), webhook_headers)
    assert future.json()["results"][0]["action"] == "created"
    assert future.json()["results"][0]["incident_id"] != first_id


def test_repeated_critical_recovery_alert_after_five_minutes_remains_one_incident(
    client: TestClient,
    webhook_headers: dict[str, str],
    payload_factory: Callable[..., dict],
) -> None:
    payload = payload_factory(
        alert_name="CriticalIncidentNotRecovered",
        fingerprint="critical-meta-repeat",
        severity="critical",
        service="incident-service",
    )
    first = send(client, payload, webhook_headers)
    incident_id = first.json()["results"][0]["incident_id"]
    with SessionLocal() as db:
        incident = db.get(Incident, incident_id)
        incident.last_alert_at = datetime.now(UTC) - timedelta(minutes=5, seconds=1)
        db.commit()

    repeated = send(client, payload, webhook_headers)
    detail = client.get(f"/api/v1/incidents/{incident_id}").json()
    assert repeated.json()["results"][0] == {
        "action": "deduplicated",
        "incident_id": incident_id,
    }
    assert client.get("/api/v1/incidents").json()["total"] == 1
    assert detail["status"] == "escalated"
    assert detail["occurrence_count"] == 2


def test_historical_duplicates_use_earliest_canonical_for_firing_and_resolution(
    client: TestClient,
    webhook_headers: dict[str, str],
    payload_factory: Callable[..., dict],
) -> None:
    payload = payload_factory(fingerprint="historical-canonical")
    first = send(client, payload, webhook_headers)
    canonical_id = first.json()["results"][0]["incident_id"]
    with SessionLocal() as db:
        canonical = db.get(Incident, canonical_id)
        duplicate = Incident(
            incident_number="PENDING-HISTORICAL-DUPLICATE",
            service_id=canonical.service_id,
            alert_name=canonical.alert_name,
            alert_fingerprint=canonical.alert_fingerprint,
            title=canonical.title,
            description=canonical.description,
            category=canonical.category,
            severity=canonical.severity,
            status=IncidentStatus.open,
            source=canonical.source,
            environment=canonical.environment,
            starts_at=canonical.starts_at,
            detected_at=canonical.detected_at + timedelta(seconds=1),
            last_alert_at=canonical.last_alert_at + timedelta(seconds=1),
            occurrence_count=1,
            created_at=canonical.created_at + timedelta(seconds=1),
        )
        db.add(duplicate)
        db.flush()
        duplicate.incident_number = f"INC-2026-{duplicate.id:06d}"
        duplicate_id = duplicate.id
        db.commit()

    repeated = send(client, payload, webhook_headers)
    assert repeated.json()["results"][0]["incident_id"] == canonical_id
    assert client.get(f"/api/v1/incidents/{canonical_id}").json()["occurrence_count"] == 2
    assert client.get(f"/api/v1/incidents/{duplicate_id}").json()["occurrence_count"] == 1

    resolved_payload = payload_factory(
        fingerprint="historical-canonical", status="resolved"
    )
    resolved = send(client, resolved_payload, webhook_headers)
    duplicate_resolved = send(client, resolved_payload, webhook_headers)
    assert resolved.json()["results"][0]["incident_id"] == canonical_id
    assert client.get(f"/api/v1/incidents/{canonical_id}").json()["status"] == "resolved"
    assert client.get(f"/api/v1/incidents/{duplicate_id}").json()["status"] == "open"
    assert duplicate_resolved.json()["results"][0] == {
        "action": "no_op",
        "incident_id": None,
    }
