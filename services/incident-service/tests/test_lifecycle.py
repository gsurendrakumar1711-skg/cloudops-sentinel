from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient

from app.models.enums import IncidentStatus
from app.observability.metrics import REGISTRY
from app.policies.lifecycle import transition_is_allowed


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


def metric_value(name: str, labels: dict[str, str]) -> float:
    for metric in REGISTRY.collect():
        for sample in metric.samples:
            if sample.name == name and sample.labels == labels:
                return sample.value
    return 0


def test_complete_manual_lifecycle_and_audit_timestamps(
    client: TestClient,
    webhook_headers: dict[str, str],
    payload_factory: Callable[..., dict],
) -> None:
    incident_id = create_incident(client, webhook_headers, payload_factory, "lifecycle")
    transitions = [
        ("acknowledge", "acknowledged"),
        ("investigate", "investigating"),
        ("start-mitigation", "mitigation_in_progress"),
        ("mark-recovered", "recovered"),
    ]
    for endpoint, expected in transitions:
        response = client.post(
            f"/api/v1/incidents/{incident_id}/{endpoint}",
            json={"actor": "on-call-sre", "note": f"Moving to {expected}"},
        )
        assert response.status_code == 200
        assert response.json()["status"] == expected

    resolved = client.post(
        f"/api/v1/incidents/{incident_id}/resolve",
        json={"actor": "on-call-sre", "resolution_summary": "Dependency recovered"},
    )
    detail = client.get(f"/api/v1/incidents/{incident_id}").json()
    assert resolved.status_code == 200
    assert resolved.json()["status"] == "resolved"
    assert detail["acknowledged_at"] is not None
    assert detail["resolved_at"] is not None
    assert detail["resolution_summary"] == "Dependency recovered"
    transitions_audit = [
        entry for entry in detail["audit_timeline"] if entry["action"] == "incident_state_transition"
    ]
    assert len(transitions_audit) == 5


def test_transition_metric_increments(
    client: TestClient,
    webhook_headers: dict[str, str],
    payload_factory: Callable[..., dict],
) -> None:
    incident_id = create_incident(client, webhook_headers, payload_factory, "metric-transition")
    labels = {"from_state": "open", "to_state": "acknowledged"}
    before = metric_value("cloudops_incident_incident_state_transitions_total", labels)
    client.post(
        f"/api/v1/incidents/{incident_id}/acknowledge", json={"actor": "sre"}
    )
    assert metric_value("cloudops_incident_incident_state_transitions_total", labels) == before + 1


def test_escalation_from_open(
    client: TestClient,
    webhook_headers: dict[str, str],
    payload_factory: Callable[..., dict],
) -> None:
    incident_id = create_incident(client, webhook_headers, payload_factory, "escalate")
    response = client.post(
        f"/api/v1/incidents/{incident_id}/escalate",
        json={"actor": "l1-sre", "reason": "Database ownership required"},
    )
    assert response.status_code == 200
    assert response.json()["status"] == "escalated"

    resolved = client.post(
        f"/api/v1/incidents/{incident_id}/resolve",
        json={
            "actor": "incident-commander",
            "resolution_summary": "Service health revalidated after escalation",
        },
        headers={"X-Request-ID": "manual-escalated-resolution"},
    )
    detail = client.get(f"/api/v1/incidents/{incident_id}").json()
    assert resolved.status_code == 200
    assert resolved.json()["status"] == "resolved"
    assert detail["resolved_at"] is not None
    assert detail["resolution_summary"] == "Service health revalidated after escalation"
    audit = detail["audit_timeline"][-1]
    assert audit["previous_state"] == "escalated"
    assert audit["new_state"] == "resolved"
    assert audit["actor"] == "incident-commander"
    assert audit["details_json"] == {
        "request_id": "manual-escalated-resolution",
        "resolution_summary": "Service health revalidated after escalation",
    }


def test_invalid_transition_returns_409_and_resolved_is_terminal(
    client: TestClient,
    webhook_headers: dict[str, str],
    payload_factory: Callable[..., dict],
) -> None:
    incident_id = create_incident(client, webhook_headers, payload_factory, "invalid-transition")
    invalid = client.post(
        f"/api/v1/incidents/{incident_id}/start-mitigation", json={"actor": "sre"}
    )
    assert invalid.status_code == 409

    for endpoint in ("acknowledge", "investigate", "start-mitigation", "mark-recovered"):
        client.post(f"/api/v1/incidents/{incident_id}/{endpoint}", json={"actor": "sre"})
    client.post(
        f"/api/v1/incidents/{incident_id}/resolve",
        json={"actor": "sre", "resolution_summary": "Resolved safely"},
    )
    assert client.post(
        f"/api/v1/incidents/{incident_id}/acknowledge", json={"actor": "sre"}
    ).status_code == 409
    assert not transition_is_allowed(IncidentStatus.resolved, IncidentStatus.open)
    assert not transition_is_allowed(
        IncidentStatus.suppressed, IncidentStatus.mitigation_in_progress
    )


def test_resolve_requires_summary(
    client: TestClient,
    webhook_headers: dict[str, str],
    payload_factory: Callable[..., dict],
) -> None:
    incident_id = create_incident(client, webhook_headers, payload_factory, "summary-required")
    assert client.post(
        f"/api/v1/incidents/{incident_id}/resolve", json={"actor": "sre"}
    ).status_code == 422
    assert client.post(
        f"/api/v1/incidents/{incident_id}/resolve",
        json={"actor": "   ", "resolution_summary": "Service restored"},
    ).status_code == 422
    assert client.post(
        f"/api/v1/incidents/{incident_id}/resolve",
        json={"actor": "sre", "resolution_summary": "   "},
    ).status_code == 422


@pytest.mark.parametrize(
    "endpoint", ["acknowledge", "investigate", "start-mitigation", "resolve"]
)
def test_unknown_incident_returns_404(client: TestClient, endpoint: str) -> None:
    payload = {"actor": "sre"}
    if endpoint == "resolve":
        payload["resolution_summary"] = "Service restored"
    response = client.post(f"/api/v1/incidents/999/{endpoint}", json=payload)
    assert response.status_code == 404
