from collections.abc import Callable
from datetime import timedelta
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.db.session import SessionLocal
from app.models.entities import Incident, Notification
from app.models.enums import NotificationDeliveryStatus
from app.notifications.service import emit_notifications
from app.observability.metrics import RECOVERY_ELIGIBILITY
from app.orchestration.state import utc_now
from app.reliability.service import update_reliability_measurement


def create_incident(
    client: TestClient,
    headers: dict[str, str],
    payload_factory: Callable[..., dict],
    fingerprint: str,
) -> int:
    return client.post(
        "/api/v1/alerts/alertmanager",
        json=payload_factory(fingerprint=fingerprint),
        headers=headers,
    ).json()["results"][0]["incident_id"]


def test_log_webhook_skip_and_email_stub_persist(
    client: TestClient,
    webhook_headers: dict[str, str],
    payload_factory: Callable[..., dict],
) -> None:
    incident_id = create_incident(client, webhook_headers, payload_factory, "notice-local")
    with SessionLocal() as db:
        incident = db.get(Incident, incident_id)
        created = emit_notifications(
            db,
            incident=incident,
            event_type="recovery_failed",
            settings=Settings(notification_webhook_url=None),
            details={"result": "verification_failed", "next_action": "inspect"},
        )
        db.commit()
        statuses = {item.channel.value: item.delivery_status.value for item in created}
    assert statuses == {"log": "sent", "webhook": "skipped", "email_stub": "skipped"}
    listed = client.get(
        f"/api/v1/notifications?incident_id={incident_id}&event_type=recovery_failed&page_size=2"
    ).json()
    assert listed["total"] == 3
    assert len(listed["items"]) == 2


def test_webhook_success_and_timeout_are_bounded(
    client: TestClient,
    webhook_headers: dict[str, str],
    payload_factory: Callable[..., dict],
) -> None:
    incident_id = create_incident(client, webhook_headers, payload_factory, "notice-webhook")
    settings = Settings(
        notification_webhook_url="http://notification-sink.local/events",
        notification_webhook_max_attempts=1,
    )
    with SessionLocal() as db:
        incident = db.get(Incident, incident_id)
        with patch("app.notifications.service.httpx.post", return_value=httpx.Response(204)) as post:
            sent = emit_notifications(
                db, incident=incident, event_type="recovery_succeeded", settings=settings
            )
        db.commit()
        webhook = next(item for item in sent if item.channel.value == "webhook")
        assert webhook.delivery_status == NotificationDeliveryStatus.sent
        assert webhook.attempts == 1
        assert post.call_count == 1

    with SessionLocal() as db:
        incident = db.get(Incident, incident_id)
        with patch(
            "app.notifications.service.httpx.post",
            side_effect=httpx.ReadTimeout("bounded timeout"),
        ):
            failed = emit_notifications(
                db, incident=incident, event_type="recovery_failed", settings=settings
            )
        db.commit()
        webhook = next(item for item in failed if item.channel.value == "webhook")
        assert webhook.delivery_status == NotificationDeliveryStatus.failed
        assert webhook.attempts == 1
        assert webhook.failure_reason == "ReadTimeout"


def test_notification_message_does_not_persist_secrets(
    client: TestClient,
    webhook_headers: dict[str, str],
    payload_factory: Callable[..., dict],
) -> None:
    incident_id = create_incident(client, webhook_headers, payload_factory, "notice-redaction")
    with SessionLocal() as db:
        incident = db.get(Incident, incident_id)
        emit_notifications(
            db,
            incident=incident,
            event_type="incident_escalated",
            settings=Settings(),
            details={
                "database_url": "postgresql://secret",
                "token": "must-not-persist",
                "next_action": "review safe evidence",
            },
        )
        db.commit()
        rendered = " ".join(item.message for item in db.query(Notification).all())
    assert "must-not-persist" not in rendered
    assert "postgresql://secret" not in rendered


def test_reliability_calculations_are_null_safe_and_update(
    client: TestClient,
    webhook_headers: dict[str, str],
    payload_factory: Callable[..., dict],
) -> None:
    incident_id = create_incident(client, webhook_headers, payload_factory, "reliability")
    with SessionLocal() as db:
        incident = db.get(Incident, incident_id)
        incident.starts_at = incident.detected_at - timedelta(seconds=12)
        incident.acknowledged_at = incident.detected_at + timedelta(seconds=7)
        measurement = update_reliability_measurement(db, incident=incident)
        assert measurement.mttd_seconds == 12
        assert measurement.mtta_seconds == 7
        assert measurement.mttr_seconds is None
        recovered = incident.detected_at + timedelta(seconds=42)
        measurement = update_reliability_measurement(
            db, incident=incident, recovered_at=recovered, recovery_success=True
        )
        db.commit()
        assert measurement.mttr_seconds == 42
    summary = client.get("/api/v1/reliability/summary").json()
    detail = client.get(f"/api/v1/reliability/incidents/{incident_id}").json()
    assert summary["mttd_seconds"] == 12
    assert summary["mtta_seconds"] == 7
    assert detail["mttr_seconds"] == 42
    assert client.get("/api/v1/reliability/incidents/999").status_code == 404


def test_new_metrics_are_exposed_without_incident_id_labels(client: TestClient) -> None:
    text = client.get("/metrics").text
    expected = (
        "cloudops_incident_recovery_orchestrations_total",
        "cloudops_incident_recovery_eligibility_total",
        "cloudops_incident_recovery_retries_total",
        "cloudops_incident_recovery_lock_events_total",
        "cloudops_incident_recovery_circuit_state",
        "cloudops_incident_recovery_cooldown_active",
        "cloudops_incident_maintenance_mode",
        "cloudops_incident_recovery_success_rate",
        "cloudops_incident_mttr_seconds",
        "cloudops_incident_mttd_seconds",
        "cloudops_incident_notifications_total",
    )
    assert all(name in text for name in expected)
    assert RECOVERY_ELIGIBILITY._labelnames == ("eligible", "reason_code")
    assert 'incident_id="' not in text
