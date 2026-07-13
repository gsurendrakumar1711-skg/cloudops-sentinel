from collections.abc import Callable
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.diagnostics.models import CheckResult
from app.models.entities import DiagnosticCheck
from app.models.enums import DiagnosticCheckCategory, DiagnosticCheckStatus
from app.observability.metrics import REGISTRY


def create_incident(
    client: TestClient,
    headers: dict[str, str],
    payload_factory: Callable[..., dict],
    fingerprint: str,
) -> int:
    response = client.post(
        "/api/v1/alerts/alertmanager",
        json=payload_factory(fingerprint=fingerprint),
        headers=headers,
    )
    return response.json()["results"][0]["incident_id"]


def unavailable_checks():
    def liveness(_):
        return CheckResult(
            "booking_service_liveness",
            DiagnosticCheckCategory.application,
            DiagnosticCheckStatus.failed,
            "Liveness failed.",
            {"http_status": 503},
        )

    def tcp(_):
        return CheckResult(
            "internal_tcp_connectivity",
            DiagnosticCheckCategory.network,
            DiagnosticCheckStatus.failed,
            "TCP failed.",
            {"targets": {"booking-service:8000": False}},
        )

    def container(_):
        return CheckResult(
            "booking_container_evidence",
            DiagnosticCheckCategory.container,
            DiagnosticCheckStatus.failed,
            "Container exited.",
            {
                "container_found": True,
                "container_status": "exited",
                "restart_count": 0,
            },
        )

    return (liveness, tcp, container)


def metric_value(name: str, labels: dict[str, str]) -> float:
    for metric in REGISTRY.collect():
        for sample in metric.samples:
            if sample.name == name and sample.labels == labels:
                return sample.value
    return 0


def test_combined_diagnostics_persist_checks_audit_and_metrics(
    client: TestClient,
    webhook_headers: dict[str, str],
    payload_factory: Callable[..., dict],
) -> None:
    incident_id = create_incident(
        client, webhook_headers, payload_factory, "diagnostic-api"
    )
    before = metric_value(
        "cloudops_incident_diagnostic_runs_total",
        {"level": "combined", "status": "completed"},
    )
    with patch(
        "app.diagnostics.engine.diagnostic_checks", return_value=unavailable_checks()
    ):
        response = client.post(
            f"/api/v1/incidents/{incident_id}/diagnostics",
            json={"level": "combined", "actor": "diagnostic-sre"},
        )
    body = response.json()
    assert response.status_code == 201
    assert body["status"] == "completed"
    assert body["probable_cause"] == "booking_service_unavailable"
    assert body["confidence"] == "high"
    assert len(body["checks"]) == 3
    assert body["completed_at"]
    assert body["duration_ms"] >= 0
    assert body["evidence_json"]["booking_container_evidence"]["details"][
        "container_status"
    ] == "exited"
    assert metric_value(
        "cloudops_incident_diagnostic_runs_total",
        {"level": "combined", "status": "completed"},
    ) == before + 1

    listed = client.get(f"/api/v1/incidents/{incident_id}/diagnostics").json()
    fetched = client.get(
        f"/api/v1/incidents/{incident_id}/diagnostics/{body['id']}"
    ).json()
    check = client.get(f"/api/v1/diagnostic-checks/{body['checks'][0]['id']}")
    incident = client.get(f"/api/v1/incidents/{incident_id}").json()
    timeline = client.get(f"/api/v1/incidents/{incident_id}/timeline").json()
    assert listed["items"][0]["id"] == body["id"]
    assert fetched["checks"][0]["diagnostic_run_id"] == body["id"]
    assert check.status_code == 200
    assert incident["diagnostic_runs"][0]["id"] == body["id"]
    assert any(item["type"] == "diagnostic_run" for item in timeline["items"])
    assert any(
        entry["action"] == "diagnostic_run_completed"
        for entry in incident["audit_timeline"]
    )


def test_diagnostic_api_404s(client: TestClient) -> None:
    assert client.post(
        "/api/v1/incidents/999/diagnostics",
        json={"level": "l1", "actor": "sre"},
    ).status_code == 404
    assert client.get("/api/v1/diagnostic-checks/999").status_code == 404


def test_diagnostic_level_enum_is_validated(client: TestClient) -> None:
    response = client.post(
        "/api/v1/incidents/1/diagnostics",
        json={"level": "root-cause-ai", "actor": "sre"},
    )
    assert response.status_code == 422


def test_diagnostic_foreign_keys_are_declared() -> None:
    foreign_keys = {str(key.column) for key in DiagnosticCheck.__table__.foreign_keys}
    assert any(value.endswith("diagnostic_runs.id") for value in foreign_keys)
