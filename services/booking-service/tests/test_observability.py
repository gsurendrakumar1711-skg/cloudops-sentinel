import logging
from concurrent.futures import ThreadPoolExecutor
from uuid import UUID

from fastapi.testclient import TestClient
from prometheus_client import CONTENT_TYPE_LATEST
from sqlalchemy.exc import OperationalError

from app.main import create_app
from app.observability.metrics import (
    BOOKING_OPERATIONS,
    HTTP_REQUESTS,
    REGISTRY,
    observe_database_error,
)

VALID_BOOKING = {
    "passenger_name": "Grace Hopper",
    "flight_number": "AI202",
    "origin": "DEL",
    "destination": "JFK",
    "booking_status": "confirmed",
}


def metric_value(name: str, labels: dict[str, str]) -> float:
    for metric in REGISTRY.collect():
        for sample in metric.samples:
            if sample.name == name and sample.labels == labels:
                return sample.value
    return 0


def test_metrics_endpoint_and_application_metrics(client: TestClient) -> None:
    response = client.get("/metrics")

    assert response.status_code == 200
    assert response.headers["content-type"] == CONTENT_TYPE_LATEST
    assert "cloudops_booking_application_info" in response.text
    assert "cloudops_booking_http_request_duration_seconds_bucket" in response.text


def test_http_counter_increases_and_in_progress_returns_to_zero(client: TestClient) -> None:
    labels = {"method": "GET", "route": "/health/live", "status_code": "200"}
    before = metric_value("cloudops_booking_http_requests_total", labels)

    client.get("/health/live")

    assert metric_value("cloudops_booking_http_requests_total", labels) == before + 1
    assert metric_value(
        "cloudops_booking_http_requests_in_progress",
        {"method": "GET", "route": "/health/live"},
    ) == 0


def test_booking_operation_and_readiness_metrics(client: TestClient) -> None:
    create_before = metric_value(
        "cloudops_booking_operations_total", {"operation": "create", "result": "success"}
    )

    assert client.post("/api/bookings", json=VALID_BOOKING).status_code == 201
    assert client.get("/health/ready").status_code == 200

    assert metric_value(
        "cloudops_booking_operations_total", {"operation": "create", "result": "success"}
    ) == create_before + 1
    assert metric_value("cloudops_booking_readiness_status", {}) == 1


def test_database_errors_have_bounded_labels_and_no_exception_text(client: TestClient) -> None:
    error = OperationalError("SELECT 1", {}, Exception("credential-like-sensitive-value"))
    observe_database_error("simulation_check", error)

    metrics_text = client.get("/metrics").text

    assert 'operation="simulation_check"' in metrics_text
    assert 'error_type="connection_error"' in metrics_text
    assert "credential-like-sensitive-value" not in metrics_text


def test_raw_dynamic_path_is_never_a_route_label(client: TestClient) -> None:
    assert client.get("/api/bookings/987654321").status_code == 404

    metrics_text = client.get("/metrics").text

    assert 'route="unmatched"' in metrics_text
    assert 'route="/api/bookings/987654321"' not in metrics_text


def test_repeated_application_creation_does_not_register_duplicate_metrics() -> None:
    first = create_app()
    second = create_app()

    assert first is not second
    assert list(REGISTRY.collect())


def test_valid_incoming_request_id_is_preserved(client: TestClient) -> None:
    response = client.get("/health/live", headers={"X-Request-ID": "travel-request-123"})

    assert response.headers["X-Request-ID"] == "travel-request-123"


def test_missing_request_id_generates_valid_uuid(client: TestClient) -> None:
    response = client.get("/health/live")

    generated = response.headers["X-Request-ID"]
    assert generated
    assert str(UUID(generated)) == generated


def test_invalid_request_ids_are_replaced(client: TestClient) -> None:
    for invalid in ("x" * 129, "contains spaces", "bad\nvalue"):
        response = client.get("/health/live", headers={"X-Request-ID": invalid})
        assert response.headers["X-Request-ID"] != invalid
        UUID(response.headers["X-Request-ID"])


def test_access_log_contains_request_id(client: TestClient, caplog: object) -> None:
    caplog.set_level(logging.INFO, logger="cloudops.access")

    client.get("/health/live", headers={"X-Request-ID": "logged-request-42"})

    matching = [
        record
        for record in caplog.records
        if record.name == "cloudops.access" and record.getMessage() == "HTTP request completed"
    ]
    assert matching
    assert matching[-1].request_id == "logged-request-42"
    assert matching[-1].route == "/health/live"


def test_concurrent_request_ids_do_not_leak(client: TestClient) -> None:
    request_ids = [f"parallel-{index}" for index in range(8)]

    def make_request(request_id: str) -> str:
        return client.get("/health/live", headers={"X-Request-ID": request_id}).headers[
            "X-Request-ID"
        ]

    with ThreadPoolExecutor(max_workers=4) as executor:
        response_ids = list(executor.map(make_request, request_ids))

    assert response_ids == request_ids
