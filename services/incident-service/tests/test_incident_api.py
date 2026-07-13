from collections.abc import Callable

from fastapi.testclient import TestClient


def create(
    client: TestClient,
    headers: dict[str, str],
    payload_factory: Callable[..., dict],
    *,
    alert_name: str = "BookingServiceDown",
    fingerprint: str,
    severity: str | None = None,
    service: str = "booking-service",
    environment: str = "development",
    category: str | None = None,
) -> dict:
    payload = payload_factory(
        alert_name=alert_name,
        fingerprint=fingerprint,
        severity=severity,
        service=service,
        environment=environment,
    )
    if category is not None:
        payload["alerts"][0]["labels"]["category"] = category
    response = client.post(
        "/api/v1/alerts/alertmanager", json=payload, headers=headers
    )
    incident_id = response.json()["results"][0]["incident_id"]
    return client.get(f"/api/v1/incidents/{incident_id}").json()


def test_list_pagination_and_maximum_page_size(
    client: TestClient,
    webhook_headers: dict[str, str],
    payload_factory: Callable[..., dict],
) -> None:
    for index in range(3):
        create(client, webhook_headers, payload_factory, fingerprint=f"page-{index}")
    first_page = client.get("/api/v1/incidents?page=1&page_size=2").json()
    second_page = client.get("/api/v1/incidents?page=2&page_size=2").json()
    assert first_page["total"] == 3
    assert len(first_page["items"]) == 2
    assert len(second_page["items"]) == 1
    assert client.get("/api/v1/incidents?page_size=101").status_code == 422


def test_incident_filters(
    client: TestClient,
    webhook_headers: dict[str, str],
    payload_factory: Callable[..., dict],
) -> None:
    first = create(
        client,
        webhook_headers,
        payload_factory,
        fingerprint="filter-critical",
        severity="critical",
        category="availability",
    )
    second = create(
        client,
        webhook_headers,
        payload_factory,
        alert_name="BookingServiceHighLatency",
        fingerprint="filter-warning",
        severity="warning",
        service="fare-service",
        environment="staging",
        category="latency",
    )
    client.post(
        f"/api/v1/incidents/{first['id']}/acknowledge", json={"actor": "filter-sre"}
    )

    assert client.get("/api/v1/incidents?status=acknowledged").json()["total"] == 1
    assert client.get("/api/v1/incidents?severity=warning").json()["items"][0]["id"] == second["id"]
    assert client.get("/api/v1/incidents?category=latency").json()["total"] == 1
    assert client.get("/api/v1/incidents?service=fare-service").json()["total"] == 1
    assert client.get("/api/v1/incidents?environment=staging").json()["total"] == 1
    assert client.get(
        "/api/v1/incidents?created_from=2026-01-01T00:00:00Z&created_to=2027-01-01T00:00:00Z"
    ).json()["total"] == 2


def test_get_by_id_number_and_404(
    client: TestClient,
    webhook_headers: dict[str, str],
    payload_factory: Callable[..., dict],
) -> None:
    incident = create(client, webhook_headers, payload_factory, fingerprint="lookup")
    assert client.get(f"/api/v1/incidents/{incident['id']}").status_code == 200
    by_number = client.get(
        f"/api/v1/incidents/by-number/{incident['incident_number']}"
    )
    assert by_number.status_code == 200
    assert by_number.json()["id"] == incident["id"]
    assert client.get("/api/v1/incidents/999").status_code == 404
    assert client.get("/api/v1/incidents/by-number/INC-2099-999999").status_code == 404


def test_comment_timeline_and_html_validation(
    client: TestClient,
    webhook_headers: dict[str, str],
    payload_factory: Callable[..., dict],
) -> None:
    incident = create(client, webhook_headers, payload_factory, fingerprint="comment")
    comment = client.post(
        f"/api/v1/incidents/{incident['id']}/comments",
        json={"author": "l1-sre", "comment": "Database team engaged"},
    )
    rejected = client.post(
        f"/api/v1/incidents/{incident['id']}/comments",
        json={"author": "attacker", "comment": "<script>alert(1)</script>"},
    )
    timeline = client.get(f"/api/v1/incidents/{incident['id']}/timeline").json()
    timestamps = [item["timestamp"] for item in timeline["items"]]
    assert comment.status_code == 201
    assert rejected.status_code == 422
    assert {item["type"] for item in timeline["items"]} == {
        "alert_event",
        "audit_log",
        "comment",
    }
    assert timestamps == sorted(timestamps)


def test_statistics_services_and_audit_log_pagination(
    client: TestClient,
    webhook_headers: dict[str, str],
    payload_factory: Callable[..., dict],
) -> None:
    incident = create(client, webhook_headers, payload_factory, fingerprint="stats")
    client.post(
        f"/api/v1/incidents/{incident['id']}/acknowledge", json={"actor": "stats-sre"}
    )
    stats = client.get("/api/v1/incidents/statistics/summary").json()
    services = client.get("/api/v1/services").json()
    service_id = services["items"][0]["id"]
    audit = client.get(
        f"/api/v1/audit-logs?incident_id={incident['id']}&page=1&page_size=1"
    ).json()

    assert stats["total_incidents"] == 1
    assert stats["acknowledged_incidents"] == 1
    assert stats["incidents_by_severity"]["critical"] == 1
    assert stats["incidents_by_category"]["availability"] == 1
    assert stats["incidents_by_service"]["booking-service"] == 1
    assert stats["average_acknowledgement_seconds"] is not None
    assert services["items"][0]["name"] == "booking-service"
    assert client.get(f"/api/v1/services/{service_id}").status_code == 200
    assert client.get("/api/v1/services/999").status_code == 404
    assert audit["total"] >= 2
    assert len(audit["items"]) == 1
    assert client.get("/api/v1/audit-logs?page_size=101").status_code == 422
