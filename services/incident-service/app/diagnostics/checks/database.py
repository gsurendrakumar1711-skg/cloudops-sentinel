import httpx
from sqlalchemy import text

from app.diagnostics.models import CheckContext, CheckResult
from app.models.enums import DiagnosticCheckCategory, DiagnosticCheckStatus


def incident_database_connectivity(context: CheckContext) -> CheckResult:
    context.db.execute(text("SELECT 1"))
    return CheckResult(
        "incident_database_connectivity",
        DiagnosticCheckCategory.database,
        DiagnosticCheckStatus.passed,
        "Incident-service database connectivity passed.",
        {"select_one": True},
    )


def booking_database_dependency_signal(context: CheckContext) -> CheckResult:
    try:
        response = httpx.get(
            f"{context.settings.booking_service_url.rstrip('/')}/health/ready",
            timeout=context.settings.diagnostic_http_timeout_seconds,
            follow_redirects=False,
        )
    except httpx.HTTPError as exc:
        return CheckResult(
            "booking_database_dependency_signal",
            DiagnosticCheckCategory.dependency,
            DiagnosticCheckStatus.failed,
            "Booking database dependency signal is unavailable.",
            {"error_type": type(exc).__name__},
        )
    prometheus_value: float | None = None
    try:
        prom = httpx.get(
            f"{context.settings.prometheus_url.rstrip('/')}/api/v1/query",
            params={"query": 'cloudops_booking_readiness_status{job="booking-service"}'},
            timeout=context.settings.diagnostic_http_timeout_seconds,
        )
        result = prom.json().get("data", {}).get("result", []) if prom.status_code == 200 else []
        if result:
            prometheus_value = float(result[0]["value"][1])
    except (httpx.HTTPError, ValueError, TypeError, KeyError, IndexError):
        prometheus_value = None
    passed = response.status_code == 200 and prometheus_value != 0.0
    return CheckResult(
        "booking_database_dependency_signal",
        DiagnosticCheckCategory.dependency,
        DiagnosticCheckStatus.passed if passed else DiagnosticCheckStatus.failed,
        "Booking database dependency signal is healthy."
        if passed
        else "Booking database dependency signal indicates failure.",
        {
            "readiness_http_status": response.status_code,
            "prometheus_readiness": prometheus_value,
        },
    )
