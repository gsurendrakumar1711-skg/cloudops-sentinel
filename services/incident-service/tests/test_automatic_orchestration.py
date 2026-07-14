from collections.abc import Callable
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.models.entities import DiagnosticRun
from app.models.enums import (
    DiagnosticConfidence,
    DiagnosticLevel,
    DiagnosticRunStatus,
    DiagnosticTriggerType,
)


def fake_diagnostics(db, incident, **_kwargs):
    run = DiagnosticRun(
        incident=incident,
        diagnostic_level=DiagnosticLevel.combined,
        trigger_type=DiagnosticTriggerType.system,
        status=DiagnosticRunStatus.completed,
        probable_cause="booking_service_unavailable",
        confidence=DiagnosticConfidence.high,
        summary="Automatic deterministic diagnosis.",
        evidence_json={},
        recommendations_json=[],
    )
    db.add(run)
    db.commit()
    return run


def enable_auto(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(client.app.state.settings, "auto_recovery_enabled", True)
    monkeypatch.setattr(
        client.app.state.settings, "booking_service_auto_recovery_enabled", True
    )
    monkeypatch.setattr(client.app.state.settings, "notifications_enabled", True)


def test_booking_service_down_triggers_background_orchestration(
    client: TestClient,
    webhook_headers: dict[str, str],
    payload_factory: Callable[..., dict],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    enable_auto(client, monkeypatch)
    with (
        patch("app.orchestration.engine.run_diagnostics", side_effect=fake_diagnostics),
        patch("app.orchestration.engine.get_booking_container_evidence", return_value={"container_status": "exited"}),
        patch("app.orchestration.engine.restart_booking_service", return_value={"result": "completed"}) as restart,
        patch("app.orchestration.engine.verify_profile", return_value={"passed": True, "checks": []}),
    ):
        response = client.post(
            "/api/v1/alerts/alertmanager",
            json=payload_factory(fingerprint="automatic-success"),
            headers=webhook_headers,
        )
    incident_id = response.json()["results"][0]["incident_id"]
    orchestrations = client.get(
        f"/api/v1/incidents/{incident_id}/orchestrations"
    ).json()
    assert response.status_code == 202
    assert orchestrations["total"] == 1
    assert orchestrations["items"][0]["trigger_type"] == "alert"
    assert orchestrations["items"][0]["current_state"] == "succeeded"
    assert client.get(f"/api/v1/incidents/{incident_id}").json()["status"] == "recovered"
    assert restart.call_count == 1


@pytest.mark.parametrize(
    "alert_name",
    (
        "BookingServiceReadinessFailed",
        "BookingServiceDatabaseErrors",
        "BookingServiceHighErrorRate",
        "BookingServiceHighLatency",
        "BookingServiceHighCPU",
        "CriticalIncidentNotRecovered",
        "IncidentServiceHighRecoveryFailureRate",
        "RecoveryAgentUnavailable",
        "RecoveryCircuitOpen",
        "RecoveryOrchestrationFailure",
        "RecoveryRetriesExhausted",
    ),
)
def test_other_alerts_never_trigger_automatic_recovery(
    client: TestClient,
    webhook_headers: dict[str, str],
    payload_factory: Callable[..., dict],
    monkeypatch: pytest.MonkeyPatch,
    alert_name: str,
) -> None:
    enable_auto(client, monkeypatch)
    with (
        patch("app.orchestration.engine.run_diagnostics") as diagnostics,
        patch("app.orchestration.engine.restart_booking_service") as restart,
    ):
        response = client.post(
            "/api/v1/alerts/alertmanager",
            json=payload_factory(alert_name=alert_name, fingerprint=f"auto-block-{alert_name}"),
            headers=webhook_headers,
        )
    incident_id = response.json()["results"][0]["incident_id"]
    assert client.get(
        f"/api/v1/incidents/{incident_id}/orchestrations"
    ).json()["total"] == 0
    diagnostics.assert_not_called()
    restart.assert_not_called()


def test_maintenance_blocks_automatic_recovery(
    client: TestClient,
    webhook_headers: dict[str, str],
    payload_factory: Callable[..., dict],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    enable_auto(client, monkeypatch)
    client.post(
        "/api/v1/recovery-state/booking-service/maintenance",
        json={"enabled": True, "actor": "change-sre", "reason": "deployment"},
    )
    with (
        patch("app.orchestration.engine.run_diagnostics", side_effect=fake_diagnostics),
        patch("app.orchestration.engine.get_booking_container_evidence", return_value={}),
        patch("app.orchestration.engine.restart_booking_service") as restart,
    ):
        response = client.post(
            "/api/v1/alerts/alertmanager",
            json=payload_factory(fingerprint="auto-maintenance"),
            headers=webhook_headers,
        )
    incident_id = response.json()["results"][0]["incident_id"]
    item = client.get(f"/api/v1/incidents/{incident_id}/orchestrations").json()["items"][0]
    assert item["eligibility_reason"] == "MAINTENANCE_MODE"
    assert item["current_state"] == "escalated"
    restart.assert_not_called()
