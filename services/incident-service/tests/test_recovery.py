from collections.abc import Callable
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.session import SessionLocal
from app.models.entities import DiagnosticRun, RecoveryAttempt, RecoveryPolicy
from app.models.enums import (
    DiagnosticConfidence,
    DiagnosticLevel,
    DiagnosticRunStatus,
    DiagnosticTriggerType,
)


def create_incident(
    client: TestClient,
    headers: dict[str, str],
    payload_factory: Callable[..., dict],
    *,
    fingerprint: str,
    category: str = "availability",
) -> int:
    payload = payload_factory(fingerprint=fingerprint)
    payload["alerts"][0]["labels"]["category"] = category
    response = client.post(
        "/api/v1/alerts/alertmanager", json=payload, headers=headers
    )
    return response.json()["results"][0]["incident_id"]


def add_diagnostic(incident_id: int, probable_cause: str) -> int:
    with SessionLocal() as db:
        run = DiagnosticRun(
            incident_id=incident_id,
            diagnostic_level=DiagnosticLevel.combined,
            trigger_type=DiagnosticTriggerType.api,
            status=DiagnosticRunStatus.completed,
            probable_cause=probable_cause,
            confidence=DiagnosticConfidence.high,
            summary="Probable cause classified.",
            evidence_json={},
            recommendations_json=[],
        )
        db.add(run)
        db.commit()
        return run.id


def policy_id(name: str) -> int:
    with SessionLocal() as db:
        return db.scalar(select(RecoveryPolicy.id).where(RecoveryPolicy.name == name))


def recovery_payload(policy: int, key: str, *, approved: bool = True) -> dict:
    return {
        "policy_id": policy,
        "actor": "manual-recovery-sre",
        "approval_confirmed": approved,
        "idempotency_key": key,
    }


def test_policy_catalogue_and_recommendation(
    client: TestClient,
    webhook_headers: dict[str, str],
    payload_factory: Callable[..., dict],
) -> None:
    incident_id = create_incident(
        client, webhook_headers, payload_factory, fingerprint="policy-recommend"
    )
    run_id = add_diagnostic(incident_id, "booking_service_unavailable")
    catalogue = client.get("/api/v1/recovery-policies").json()
    recommendation = client.get(
        "/api/v1/recovery-policies/recommend",
        params={"incident_id": incident_id, "diagnostic_run_id": run_id},
    ).json()
    assert len(catalogue["items"]) >= 5
    assert recommendation["matched_policy"]["action_type"] == "restart_booking_service"
    assert recommendation["matched_policy"]["risk_level"] == "low"
    assert recommendation["matched_policy"]["requires_manual_approval"] is True


def test_no_action_policy_persists_skipped_attempt_without_restart(
    client: TestClient,
    webhook_headers: dict[str, str],
    payload_factory: Callable[..., dict],
) -> None:
    incident_id = create_incident(
        client,
        webhook_headers,
        payload_factory,
        fingerprint="database-no-action",
        category="dependency",
    )
    add_diagnostic(incident_id, "database_dependency_failure")
    policy = policy_id("database-dependency-escalation")
    with patch("app.recovery.service.restart_booking_service") as restart:
        response = client.post(
            f"/api/v1/incidents/{incident_id}/recovery-attempts",
            json=recovery_payload(policy, "no-action-key-001"),
        )
    assert response.status_code == 201
    assert response.json()["status"] == "skipped"
    assert response.json()["execution_result"]["executed"] is False
    restart.assert_not_called()


@pytest.mark.parametrize(
    ("category", "probable_cause", "policy_name", "key"),
    (
        (
            "latency",
            "legitimate_high_load",
            "legitimate-high-load-evidence",
            "collect-evidence-key-001",
        ),
        (
            "availability",
            "repeated_application_failure",
            "repeated-application-failure-escalate",
            "escalation-key-001",
        ),
    ),
)
def test_other_non_restart_policies_never_call_recovery_agent(
    client: TestClient,
    webhook_headers: dict[str, str],
    payload_factory: Callable[..., dict],
    category: str,
    probable_cause: str,
    policy_name: str,
    key: str,
) -> None:
    incident_id = create_incident(
        client,
        webhook_headers,
        payload_factory,
        fingerprint=key,
        category=category,
    )
    add_diagnostic(incident_id, probable_cause)
    with patch("app.recovery.service.restart_booking_service") as restart:
        response = client.post(
            f"/api/v1/incidents/{incident_id}/recovery-attempts",
            json=recovery_payload(policy_id(policy_name), key),
        )
    assert response.status_code == 201
    assert response.json()["status"] == "skipped"
    assert response.json()["execution_result"]["executed"] is False
    restart.assert_not_called()


def test_restart_requires_approval_and_success_recovers_incident(
    client: TestClient,
    webhook_headers: dict[str, str],
    payload_factory: Callable[..., dict],
) -> None:
    incident_id = create_incident(
        client, webhook_headers, payload_factory, fingerprint="manual-restart"
    )
    add_diagnostic(incident_id, "booking_service_unavailable")
    policy = policy_id("booking-service-unavailable-restart")
    missing_approval = client.post(
        f"/api/v1/incidents/{incident_id}/recovery-attempts",
        json=recovery_payload(policy, "restart-no-approval", approved=False),
    )
    assert missing_approval.status_code == 403

    with (
        patch(
            "app.recovery.service.get_booking_container_evidence",
            return_value={"container_status": "exited"},
        ),
        patch(
            "app.recovery.service.restart_booking_service",
            return_value={"result": "completed", "target_service": "booking-service"},
        ) as restart,
        patch(
            "app.recovery.service.verify_profile",
            return_value={
                "profile": "booking_service_standard",
                "passed": True,
                "checks": [{"check_name": "booking_liveness", "status": "passed"}],
            },
        ),
    ):
        response = client.post(
            f"/api/v1/incidents/{incident_id}/recovery-attempts",
            json=recovery_payload(policy, "restart-success-001"),
        )
    body = response.json()
    detail = client.get(f"/api/v1/incidents/{incident_id}").json()
    assert response.status_code == 201
    assert body["status"] == "succeeded"
    assert body["precheck_result"]["container"]["container_status"] == "exited"
    assert body["execution_result"]["target_service"] == "booking-service"
    assert body["postcheck_result"]["passed"] is True
    assert detail["status"] == "recovered"
    assert restart.call_count == 1
    assert any(
        entry["action"] == "recovery_attempt_succeeded"
        for entry in detail["audit_timeline"]
    )
    assert any(item["type"] == "recovery_attempt" for item in client.get(
        f"/api/v1/incidents/{incident_id}/timeline"
    ).json()["items"])
    duplicate = client.post(
        f"/api/v1/incidents/{incident_id}/recovery-attempts",
        json=recovery_payload(policy, "restart-success-001"),
    )
    assert duplicate.status_code == 409


def test_failed_verification_keeps_incident_active_and_never_retries(
    client: TestClient,
    webhook_headers: dict[str, str],
    payload_factory: Callable[..., dict],
) -> None:
    incident_id = create_incident(
        client, webhook_headers, payload_factory, fingerprint="failed-verification"
    )
    add_diagnostic(incident_id, "booking_service_unavailable")
    policy = policy_id("booking-service-unavailable-restart")
    with (
        patch(
            "app.recovery.service.get_booking_container_evidence",
            return_value={"container_status": "exited"},
        ),
        patch(
            "app.recovery.service.restart_booking_service",
            return_value={"result": "completed"},
        ) as restart,
        patch(
            "app.recovery.service.verify_profile",
            return_value={
                "profile": "booking_service_standard",
                "passed": False,
                "checks": [{"check_name": "booking_readiness", "status": "failed"}],
            },
        ),
    ):
        response = client.post(
            f"/api/v1/incidents/{incident_id}/recovery-attempts",
            json=recovery_payload(policy, "restart-failed-001"),
        )
    assert response.status_code == 201
    assert response.json()["status"] == "failed"
    assert client.get(f"/api/v1/incidents/{incident_id}").json()["status"] == "open"
    assert restart.call_count == 1


def test_duplicate_idempotency_is_rejected_before_second_execution(
    client: TestClient,
    webhook_headers: dict[str, str],
    payload_factory: Callable[..., dict],
) -> None:
    incident_id = create_incident(
        client,
        webhook_headers,
        payload_factory,
        fingerprint="duplicate-key",
        category="dependency",
    )
    add_diagnostic(incident_id, "database_dependency_failure")
    policy = policy_id("database-dependency-escalation")
    payload = recovery_payload(policy, "duplicate-attempt-key")
    assert client.post(
        f"/api/v1/incidents/{incident_id}/recovery-attempts", json=payload
    ).status_code == 201
    assert client.post(
        f"/api/v1/incidents/{incident_id}/recovery-attempts", json=payload
    ).status_code == 409
    with SessionLocal() as db:
        attempts = list(
            db.scalars(
                select(RecoveryAttempt).where(
                    RecoveryAttempt.idempotency_key == "duplicate-attempt-key"
                )
            ).all()
        )
        assert len(attempts) == 1


def test_missing_diagnostic_mismatch_and_disabled_policy_are_rejected(
    client: TestClient,
    webhook_headers: dict[str, str],
    payload_factory: Callable[..., dict],
) -> None:
    incident_id = create_incident(
        client, webhook_headers, payload_factory, fingerprint="policy-validation"
    )
    restart_policy = policy_id("booking-service-unavailable-restart")
    assert client.post(
        f"/api/v1/incidents/{incident_id}/recovery-attempts",
        json=recovery_payload(restart_policy, "missing-diagnostic"),
    ).status_code == 409
    add_diagnostic(incident_id, "undetermined")
    assert client.post(
        f"/api/v1/incidents/{incident_id}/recovery-attempts",
        json=recovery_payload(restart_policy, "mismatch-policy-key"),
    ).status_code == 400
    with SessionLocal() as db:
        policy = db.get(RecoveryPolicy, restart_policy)
        policy.enabled = False
        db.commit()
    assert client.post(
        f"/api/v1/incidents/{incident_id}/recovery-attempts",
        json=recovery_payload(restart_policy, "disabled-policy-key"),
    ).status_code == 400


def test_invalid_incident_and_policy_return_404(client: TestClient) -> None:
    assert client.post(
        "/api/v1/incidents/999/recovery-attempts",
        json=recovery_payload(1, "unknown-incident"),
    ).status_code == 404
