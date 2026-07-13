from collections.abc import Callable
from datetime import timedelta
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.session import SessionLocal
from app.models.entities import (
    DiagnosticRun,
    Incident,
    RecoveryOrchestration,
    ReliabilityMeasurement,
    ServiceRecoveryState,
)
from app.models.enums import (
    CircuitState,
    DiagnosticConfidence,
    DiagnosticLevel,
    DiagnosticRunStatus,
    DiagnosticTriggerType,
)
from app.orchestration.state import utc_now


def create_incident(
    client: TestClient,
    headers: dict[str, str],
    payload_factory: Callable[..., dict],
    fingerprint: str,
    *,
    alert_name: str = "BookingServiceDown",
    category: str = "availability",
) -> int:
    payload = payload_factory(alert_name=alert_name, fingerprint=fingerprint)
    payload["alerts"][0]["labels"]["category"] = category
    response = client.post("/api/v1/alerts/alertmanager", json=payload, headers=headers)
    return response.json()["results"][0]["incident_id"]


def add_diagnostic(
    incident_id: int,
    probable_cause: str = "booking_service_unavailable",
    confidence: DiagnosticConfidence = DiagnosticConfidence.high,
) -> int:
    with SessionLocal() as db:
        run = DiagnosticRun(
            incident_id=incident_id,
            diagnostic_level=DiagnosticLevel.combined,
            trigger_type=DiagnosticTriggerType.api,
            status=DiagnosticRunStatus.completed,
            probable_cause=probable_cause,
            confidence=confidence,
            summary="classified",
            evidence_json={},
            recommendations_json=[],
        )
        db.add(run)
        db.commit()
        return run.id


def success_patches():
    return (
        patch(
            "app.orchestration.engine.get_booking_container_evidence",
            return_value={"container_status": "exited"},
        ),
        patch(
            "app.orchestration.engine.restart_booking_service",
            return_value={"result": "completed", "target_service": "booking-service"},
        ),
        patch(
            "app.orchestration.engine.verify_profile",
            return_value={
                "profile": "booking_service_standard",
                "passed": True,
                "checks": [{"check_name": "booking_liveness", "status": "passed"}],
            },
        ),
    )


def test_orchestration_success_persists_full_flow(
    client: TestClient,
    webhook_headers: dict[str, str],
    payload_factory: Callable[..., dict],
) -> None:
    incident_id = create_incident(
        client, webhook_headers, payload_factory, "orchestration-success"
    )
    add_diagnostic(incident_id)
    with success_patches()[0], success_patches()[1] as restart, success_patches()[2]:
        response = client.post(
            f"/api/v1/incidents/{incident_id}/orchestrate",
            json={"actor": "orchestration-sre", "trigger_type": "manual"},
        )
    body = response.json()
    incident = client.get(f"/api/v1/incidents/{incident_id}").json()
    state = client.get("/api/v1/recovery-state/booking-service").json()
    reliability = client.get(f"/api/v1/reliability/incidents/{incident_id}").json()
    notices = client.get(f"/api/v1/notifications?incident_id={incident_id}&page_size=100").json()

    assert response.status_code == 201
    assert body["current_state"] == "succeeded"
    assert body["eligibility_reason"] == "ELIGIBLE"
    assert body["recovery_attempts"][0]["status"] == "succeeded"
    assert incident["status"] == "recovered"
    assert incident["resolved_at"] is None
    assert state["cooldown_active"] is True
    assert state["lock_owner"] is None
    assert reliability["recovery_success"] is True
    assert reliability["mttr_seconds"] is not None
    assert notices["total"] >= 9
    assert restart.call_count == 1
    assert any(item["type"] == "recovery_orchestration" for item in client.get(
        f"/api/v1/incidents/{incident_id}/timeline"
    ).json()["items"])


def test_failed_verification_schedules_bounded_retry_and_processes_it(
    client: TestClient,
    webhook_headers: dict[str, str],
    payload_factory: Callable[..., dict],
) -> None:
    incident_id = create_incident(
        client, webhook_headers, payload_factory, "orchestration-retry"
    )
    add_diagnostic(incident_id)
    with (
        patch("app.orchestration.engine.get_booking_container_evidence", return_value={"container_status": "exited"}),
        patch("app.orchestration.engine.restart_booking_service", return_value={"result": "completed"}),
        patch("app.orchestration.engine.verify_profile", return_value={"passed": False, "checks": []}),
    ):
        failed = client.post(
            f"/api/v1/incidents/{incident_id}/orchestrate",
            json={"actor": "retry-sre", "trigger_type": "manual"},
        )
    assert failed.status_code == 201
    assert failed.json()["current_state"] == "failed"
    assert failed.json()["retry_count"] == 0
    assert failed.json()["next_retry_at"] is not None

    orchestration_id = failed.json()["id"]
    with SessionLocal() as db:
        orchestration = db.get(RecoveryOrchestration, orchestration_id)
        orchestration.next_retry_at = utc_now() - timedelta(seconds=1)
        state = db.scalar(select(ServiceRecoveryState))
        state.cooldown_until = utc_now() - timedelta(seconds=1)
        db.commit()
    with success_patches()[0], success_patches()[1] as restart, success_patches()[2]:
        retried = client.post(
            f"/api/v1/recovery-orchestrations/{orchestration_id}/process-retry",
            json={"actor": "retry-sre"},
        )
    assert retried.status_code == 200
    assert retried.json()["current_state"] == "succeeded"
    assert retried.json()["retry_count"] == 1
    assert restart.call_count == 1


def test_retry_not_due_and_exhausted_return_409(
    client: TestClient,
    webhook_headers: dict[str, str],
    payload_factory: Callable[..., dict],
) -> None:
    incident_id = create_incident(
        client, webhook_headers, payload_factory, "retry-conflicts"
    )
    add_diagnostic(incident_id)
    with (
        patch("app.orchestration.engine.get_booking_container_evidence", return_value={}),
        patch("app.orchestration.engine.restart_booking_service", return_value={}),
        patch("app.orchestration.engine.verify_profile", return_value={"passed": False}),
    ):
        body = client.post(
            f"/api/v1/incidents/{incident_id}/orchestrate",
            json={"actor": "retry-sre"},
        ).json()
    assert client.post(
        f"/api/v1/recovery-orchestrations/{body['id']}/process-retry",
        json={"actor": "retry-sre"},
    ).status_code == 409
    with SessionLocal() as db:
        item = db.get(RecoveryOrchestration, body["id"])
        item.retry_count = item.max_retries
        item.next_retry_at = utc_now() - timedelta(seconds=1)
        db.commit()
    assert client.post(
        f"/api/v1/recovery-orchestrations/{body['id']}/process-retry",
        json={"actor": "retry-sre"},
    ).status_code == 409


def test_cooldown_blocks_second_service_restart_with_409(
    client: TestClient,
    webhook_headers: dict[str, str],
    payload_factory: Callable[..., dict],
) -> None:
    first = create_incident(client, webhook_headers, payload_factory, "cooldown-first")
    add_diagnostic(first)
    with success_patches()[0], success_patches()[1], success_patches()[2]:
        assert client.post(
            f"/api/v1/incidents/{first}/orchestrate", json={"actor": "cooldown-sre"}
        ).status_code == 201
    second = create_incident(client, webhook_headers, payload_factory, "cooldown-second")
    add_diagnostic(second)
    with patch("app.orchestration.engine.restart_booking_service") as restart:
        blocked = client.post(
            f"/api/v1/incidents/{second}/orchestrate", json={"actor": "cooldown-sre"}
        )
    assert blocked.status_code == 409
    assert blocked.json()["detail"]["reason"] == "COOLDOWN_ACTIVE"
    restart.assert_not_called()


def test_circuit_opens_escalates_and_blocks_further_recovery(
    client: TestClient,
    webhook_headers: dict[str, str],
    payload_factory: Callable[..., dict],
    monkeypatch,
) -> None:
    monkeypatch.setattr(client.app.state.settings, "recovery_circuit_failure_threshold", 1)
    incident_id = create_incident(client, webhook_headers, payload_factory, "circuit-open")
    add_diagnostic(incident_id)
    with (
        patch("app.orchestration.engine.get_booking_container_evidence", return_value={}),
        patch("app.orchestration.engine.restart_booking_service", return_value={}),
        patch("app.orchestration.engine.verify_profile", return_value={"passed": False}),
    ):
        opened = client.post(
            f"/api/v1/incidents/{incident_id}/orchestrate", json={"actor": "circuit-sre"}
        )
    assert opened.status_code == 201
    assert opened.json()["current_state"] == "escalated"
    assert opened.json()["escalation_reason"] == "circuit_open"
    assert client.get("/api/v1/recovery-state/booking-service").json()["circuit_state"] == "open"

    next_incident = create_incident(client, webhook_headers, payload_factory, "circuit-block")
    add_diagnostic(next_incident)
    with patch("app.orchestration.engine.restart_booking_service") as restart:
        blocked = client.post(
            f"/api/v1/incidents/{next_incident}/orchestrate", json={"actor": "circuit-sre"}
        )
    assert blocked.status_code == 409
    assert blocked.json()["detail"]["reason"] == "CIRCUIT_OPEN"
    restart.assert_not_called()


def test_maintenance_enable_disable_expiry_and_audit(
    client: TestClient,
) -> None:
    enabled = client.post(
        "/api/v1/recovery-state/booking-service/maintenance",
        json={"enabled": True, "actor": "maintenance-sre", "reason": "planned change"},
    )
    assert enabled.status_code == 200
    assert enabled.json()["maintenance_mode"] is True
    assert client.get("/api/v1/recovery-state/booking-service/maintenance").json()["maintenance_mode"] is True
    disabled = client.post(
        "/api/v1/recovery-state/booking-service/maintenance",
        json={"enabled": False, "actor": "maintenance-sre", "reason": "change complete"},
    )
    assert disabled.json()["maintenance_mode"] is False
    audit = client.get("/api/v1/audit-logs?page_size=100").json()
    assert sum(item["action"] == "recovery_maintenance_changed" for item in audit["items"]) == 2
    assert client.post(
        "/api/v1/recovery-state/postgres/maintenance",
        json={"enabled": True, "actor": "sre", "reason": "unsafe target"},
    ).status_code == 404


def test_maintenance_blocks_manual_orchestration(
    client: TestClient,
    webhook_headers: dict[str, str],
    payload_factory: Callable[..., dict],
) -> None:
    client.post(
        "/api/v1/recovery-state/booking-service/maintenance",
        json={"enabled": True, "actor": "maintenance-sre", "reason": "planned outage"},
    )
    incident_id = create_incident(client, webhook_headers, payload_factory, "maintenance-block")
    add_diagnostic(incident_id)
    with patch("app.orchestration.engine.restart_booking_service") as restart:
        blocked = client.post(
            f"/api/v1/incidents/{incident_id}/orchestrate", json={"actor": "maintenance-sre"}
        )
    assert blocked.status_code == 409
    assert blocked.json()["detail"]["reason"] == "MAINTENANCE_MODE"
    restart.assert_not_called()


def test_reset_circuit_is_audited_and_invalid_input_rejected(client: TestClient) -> None:
    with SessionLocal() as db:
        state = get_or_create = db.scalar(select(ServiceRecoveryState))
        assert get_or_create is not None
        state.circuit_state = CircuitState.open
        state.consecutive_failures = 3
        db.commit()
    reset = client.post(
        "/api/v1/recovery-state/booking-service/reset-circuit",
        json={"actor": "circuit-sre", "reason": "local test completed"},
    )
    assert reset.status_code == 200
    assert reset.json()["circuit_state"] == "closed"
    assert client.post(
        "/api/v1/recovery-state/booking-service/reset-circuit",
        json={"actor": "", "reason": "x"},
    ).status_code == 422
    assert any(
        item["action"] == "recovery_circuit_reset"
        for item in client.get("/api/v1/audit-logs?page_size=100").json()["items"]
    )


def test_orchestration_api_404_pagination_and_idempotency(
    client: TestClient,
    webhook_headers: dict[str, str],
    payload_factory: Callable[..., dict],
) -> None:
    assert client.post(
        "/api/v1/incidents/999/orchestrate", json={"actor": "sre"}
    ).status_code == 404
    assert client.get("/api/v1/recovery-orchestrations/999").status_code == 404
    incident_id = create_incident(client, webhook_headers, payload_factory, "orchestration-list")
    add_diagnostic(incident_id)
    with success_patches()[0], success_patches()[1], success_patches()[2]:
        created = client.post(
            f"/api/v1/incidents/{incident_id}/orchestrate", json={"actor": "list-sre"}
        )
    assert client.get(
        f"/api/v1/incidents/{incident_id}/orchestrations?page=1&page_size=1"
    ).json()["total"] == 1
    assert client.post(
        f"/api/v1/incidents/{incident_id}/orchestrate", json={"actor": "list-sre"}
    ).status_code == 409
    assert client.get(f"/api/v1/recovery-orchestrations/{created.json()['id']}").status_code == 200

