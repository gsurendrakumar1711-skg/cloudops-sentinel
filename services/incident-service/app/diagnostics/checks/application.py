from typing import Any

import httpx

from app.diagnostics.models import CheckContext, CheckResult
from app.models.enums import DiagnosticCheckCategory, DiagnosticCheckStatus


def _get(context: CheckContext, path: str) -> httpx.Response:
    return httpx.get(
        f"{context.settings.booking_service_url.rstrip('/')}{path}",
        timeout=context.settings.diagnostic_http_timeout_seconds,
        follow_redirects=False,
    )


def booking_liveness(context: CheckContext) -> CheckResult:
    try:
        response = _get(context, "/health/live")
    except httpx.HTTPError as exc:
        return CheckResult(
            "booking_service_liveness",
            DiagnosticCheckCategory.application,
            DiagnosticCheckStatus.failed,
            "Booking-service liveness is unavailable.",
            {"error_type": type(exc).__name__},
        )
    passed = response.status_code == 200
    return CheckResult(
        "booking_service_liveness",
        DiagnosticCheckCategory.application,
        DiagnosticCheckStatus.passed if passed else DiagnosticCheckStatus.failed,
        "Booking-service liveness passed." if passed else "Booking-service liveness failed.",
        {"http_status": response.status_code},
    )


def booking_readiness(context: CheckContext) -> CheckResult:
    try:
        response = _get(context, "/health/ready")
    except httpx.HTTPError as exc:
        return CheckResult(
            "booking_service_readiness",
            DiagnosticCheckCategory.dependency,
            DiagnosticCheckStatus.error,
            "Booking-service readiness request failed.",
            {"error_type": type(exc).__name__},
        )
    passed = response.status_code == 200
    return CheckResult(
        "booking_service_readiness",
        DiagnosticCheckCategory.dependency,
        DiagnosticCheckStatus.passed if passed else DiagnosticCheckStatus.failed,
        "Booking-service readiness passed." if passed else "Booking-service readiness failed.",
        {"http_status": response.status_code},
    )


def booking_metrics(context: CheckContext) -> CheckResult:
    try:
        response = _get(context, "/metrics")
    except httpx.HTTPError as exc:
        return CheckResult(
            "booking_service_metrics",
            DiagnosticCheckCategory.application,
            DiagnosticCheckStatus.error,
            "Booking metrics endpoint is unavailable.",
            {"error_type": type(exc).__name__},
        )
    passed = response.status_code == 200 and "text/plain" in response.headers.get(
        "content-type", ""
    )
    return CheckResult(
        "booking_service_metrics",
        DiagnosticCheckCategory.application,
        DiagnosticCheckStatus.passed if passed else DiagnosticCheckStatus.failed,
        "Booking metrics endpoint is reachable." if passed else "Booking metrics endpoint failed.",
        {"http_status": response.status_code},
    )


def business_read(context: CheckContext) -> CheckResult:
    try:
        response = _get(context, "/api/bookings")
    except httpx.HTTPError as exc:
        return CheckResult(
            "booking_business_read",
            DiagnosticCheckCategory.business,
            DiagnosticCheckStatus.error,
            "Read-only booking verification request failed.",
            {"error_type": type(exc).__name__},
        )
    passed = response.status_code == 200
    booking_count: int | None = None
    if passed:
        try:
            body = response.json()
            booking_count = len(body) if isinstance(body, list) else None
        except ValueError:
            passed = False
    return CheckResult(
        "booking_business_read",
        DiagnosticCheckCategory.business,
        DiagnosticCheckStatus.passed if passed else DiagnosticCheckStatus.failed,
        "Read-only booking verification passed." if passed else "Read-only booking verification failed.",
        {"http_status": response.status_code, "booking_count": booking_count},
    )


def _prometheus_scalar(context: CheckContext, expression: str) -> float | None:
    response = httpx.get(
        f"{context.settings.prometheus_url.rstrip('/')}/api/v1/query",
        params={"query": expression},
        timeout=context.settings.diagnostic_http_timeout_seconds,
    )
    if response.status_code != 200:
        return None
    payload: Any = response.json()
    result = payload.get("data", {}).get("result", [])
    if not result:
        return 0.0
    try:
        return float(result[0]["value"][1])
    except (KeyError, IndexError, TypeError, ValueError):
        return None


def prometheus_application_signals(context: CheckContext) -> CheckResult:
    errors = _prometheus_scalar(
        context,
        'sum(increase(cloudops_booking_http_requests_total{status_code=~"5.."}[5m]))',
    )
    traffic = _prometheus_scalar(
        context,
        "sum(rate(cloudops_booking_http_requests_total[5m]))",
    )
    if errors is None or traffic is None:
        status = DiagnosticCheckStatus.warning
        summary = "Prometheus application signals were unavailable."
    else:
        status = DiagnosticCheckStatus.passed
        summary = "Bounded Prometheus application signals collected."
    return CheckResult(
        "prometheus_application_signals",
        DiagnosticCheckCategory.application,
        status,
        summary,
        {"recent_5xx_count": errors, "request_rate_per_second": traffic},
    )
