import socket
from collections.abc import Generator
from unittest.mock import MagicMock, patch

import httpx
import pytest

from app.core.config import Settings
from app.db.session import SessionLocal
from app.diagnostics.checks.application import (
    booking_liveness,
    booking_metrics,
    booking_readiness,
    business_read,
)
from app.diagnostics.checks.configuration import safe_configuration_presence
from app.diagnostics.checks.container import booking_container_evidence
from app.diagnostics.checks.database import (
    booking_database_dependency_signal,
    incident_database_connectivity,
)
from app.diagnostics.checks.network import dns_resolution, tcp_connectivity
from app.diagnostics.evidence import sanitize_evidence
from app.diagnostics.models import CheckContext
from app.models.enums import DiagnosticCheckStatus


@pytest.fixture
def context() -> Generator[CheckContext, None, None]:
    db = SessionLocal()
    yield CheckContext(db=db, incident=MagicMock(), settings=Settings())
    db.close()


@pytest.mark.parametrize(
    ("check", "path", "success_response", "failure_response"),
    (
        (
            booking_liveness,
            "/health/live",
            httpx.Response(200),
            httpx.Response(503),
        ),
        (
            booking_readiness,
            "/health/ready",
            httpx.Response(200),
            httpx.Response(503),
        ),
        (
            booking_metrics,
            "/metrics",
            httpx.Response(200, headers={"content-type": "text/plain; version=0.0.4"}),
            httpx.Response(404),
        ),
        (
            business_read,
            "/api/bookings",
            httpx.Response(200, json=[]),
            httpx.Response(503),
        ),
    ),
)
def test_http_l1_checks_have_deterministic_success_and_failure(
    context: CheckContext,
    check,
    path: str,
    success_response: httpx.Response,
    failure_response: httpx.Response,
) -> None:
    with patch("app.diagnostics.checks.application.httpx.get", return_value=success_response) as get:
        success = check(context)
    assert success.status == DiagnosticCheckStatus.passed
    assert get.call_args.args[0].endswith(path)

    with patch("app.diagnostics.checks.application.httpx.get", return_value=failure_response):
        failure = check(context)
    assert failure.status == DiagnosticCheckStatus.failed


def test_http_l1_network_failures_keep_stable_check_identity(
    context: CheckContext,
) -> None:
    with patch(
        "app.diagnostics.checks.application.httpx.get",
        side_effect=httpx.ConnectError("unavailable"),
    ):
        liveness = booking_liveness(context)
        readiness = booking_readiness(context)
        metrics = booking_metrics(context)
        booking_read = business_read(context)
    assert liveness.name == "booking_service_liveness"
    assert liveness.status == DiagnosticCheckStatus.failed
    assert readiness.name == "booking_service_readiness"
    assert readiness.status == DiagnosticCheckStatus.error
    assert metrics.name == "booking_service_metrics"
    assert metrics.status == DiagnosticCheckStatus.error
    assert booking_read.name == "booking_business_read"
    assert booking_read.status == DiagnosticCheckStatus.error


def test_dns_resolution_success_and_failure(context: CheckContext) -> None:
    with patch("app.diagnostics.checks.network.socket.getaddrinfo", return_value=[("ok",)]):
        success = dns_resolution(context)
    assert success.status == DiagnosticCheckStatus.passed
    assert all(success.details["hosts"].values())

    def resolve(host: str, *_args, **_kwargs):
        if host == "postgres":
            raise OSError("unavailable")
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 0))]

    with patch("app.diagnostics.checks.network.socket.getaddrinfo", side_effect=resolve):
        failure = dns_resolution(context)
    assert failure.status == DiagnosticCheckStatus.failed
    assert failure.details["hosts"]["postgres"] is False


def test_tcp_connectivity_success_and_failure(context: CheckContext) -> None:
    with patch(
        "app.diagnostics.checks.network.socket.create_connection",
        return_value=MagicMock(),
    ):
        success = tcp_connectivity(context)
    assert success.status == DiagnosticCheckStatus.passed

    def connect(target: tuple[str, int], **_kwargs):
        if target == ("booking-service", 8000):
            raise OSError("unavailable")
        return MagicMock()

    with patch(
        "app.diagnostics.checks.network.socket.create_connection", side_effect=connect
    ):
        failure = tcp_connectivity(context)
    assert failure.status == DiagnosticCheckStatus.failed
    assert failure.details["targets"]["booking-service:8000"] is False


def test_incident_database_select_one(context: CheckContext) -> None:
    result = incident_database_connectivity(context)
    assert result.status == DiagnosticCheckStatus.passed
    assert result.details == {"select_one": True}


def test_booking_database_dependency_signal_success_and_failure(
    context: CheckContext,
) -> None:
    healthy_prometheus = httpx.Response(
        200,
        json={"data": {"result": [{"value": [0, "1"]}]}},
    )
    with patch(
        "app.diagnostics.checks.database.httpx.get",
        side_effect=[httpx.Response(200), healthy_prometheus],
    ):
        success = booking_database_dependency_signal(context)
    assert success.status == DiagnosticCheckStatus.passed

    failed_prometheus = httpx.Response(
        200,
        json={"data": {"result": [{"value": [0, "0"]}]}},
    )
    with patch(
        "app.diagnostics.checks.database.httpx.get",
        side_effect=[httpx.Response(503), failed_prometheus],
    ):
        failure = booking_database_dependency_signal(context)
    assert failure.status == DiagnosticCheckStatus.failed


def test_configuration_check_returns_presence_without_secret_values(
    context: CheckContext,
) -> None:
    result = safe_configuration_presence(context)
    rendered = str(result.details)
    assert result.status == DiagnosticCheckStatus.passed
    assert result.details["database_url_configured"] is True
    assert result.details["webhook_token_configured"] is True
    assert "test-webhook-token" not in rendered
    assert "test-recovery-token" not in rendered
    assert sanitize_evidence(result.details) == result.details


def test_container_evidence_is_fixed_and_bounded(context: CheckContext) -> None:
    response = httpx.Response(
        200,
        json={
            "container_found": True,
            "container_status": "running",
            "health_status": "healthy",
            "restart_count": 0,
            "recent_logs": [f"line-{index}" for index in range(60)],
            "cpu_percent": 2.5,
            "memory_usage_bytes": 100,
            "memory_limit_bytes": 1000,
        },
    )
    with patch(
        "app.diagnostics.checks.container.httpx.get", return_value=response
    ) as get:
        result = booking_container_evidence(context)
    assert result.status == DiagnosticCheckStatus.passed
    assert len(result.details["recent_logs"]) == 50
    assert get.call_args.args[0].endswith("/api/v1/diagnostics/booking-service")
    assert get.call_args.kwargs["headers"]["Authorization"].startswith("Bearer ")


def test_container_evidence_reports_agent_failure(context: CheckContext) -> None:
    with patch(
        "app.diagnostics.checks.container.httpx.get",
        return_value=httpx.Response(503),
    ):
        result = booking_container_evidence(context)
    assert result.status == DiagnosticCheckStatus.error
    assert result.details == {"http_status": 503}
