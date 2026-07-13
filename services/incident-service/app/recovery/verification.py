import httpx
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.observability.metrics import VERIFICATION_CHECKS
from app.recovery.agent_client import RecoveryAgentUnavailable, get_booking_container_evidence


def _record(name: str, passed: bool, *, details: dict[str, object] | None = None) -> dict[str, object]:
    status = "passed" if passed else "failed"
    VERIFICATION_CHECKS.labels(check_name=name, status=status).inc()
    return {"check_name": name, "status": status, "details": details or {}}


def _http_check(settings: Settings, path: str, name: str) -> dict[str, object]:
    try:
        response = httpx.get(
            f"{settings.booking_service_url.rstrip('/')}{path}",
            timeout=settings.diagnostic_http_timeout_seconds,
            follow_redirects=False,
        )
        return _record(name, response.status_code == 200, details={"http_status": response.status_code})
    except httpx.HTTPError as exc:
        return _record(name, False, details={"error_type": type(exc).__name__})


def verify_profile(
    db: Session,
    settings: Settings,
    profile: str,
    request_id: str,
) -> dict[str, object]:
    checks: list[dict[str, object]] = []
    if profile == "database_dependency":
        checks.extend(
            (
                _http_check(settings, "/health/live", "booking_liveness"),
                _http_check(settings, "/health/ready", "booking_readiness"),
            )
        )
        try:
            db.execute(text("SELECT 1"))
            checks.append(_record("postgres_connectivity", True))
        except Exception as exc:
            checks.append(
                _record(
                    "postgres_connectivity",
                    False,
                    details={"error_type": type(exc).__name__},
                )
            )
    elif profile == "booking_service_standard":
        try:
            evidence = get_booking_container_evidence(settings, request_id)
            running = evidence.get("container_status") == "running"
            checks.append(
                _record(
                    "booking_container_running",
                    running,
                    details={
                        "container_status": evidence.get("container_status"),
                        "health_status": evidence.get("health_status"),
                    },
                )
            )
        except RecoveryAgentUnavailable as exc:
            checks.append(
                _record(
                    "booking_container_running",
                    False,
                    details={"error_type": type(exc).__name__},
                )
            )
        checks.extend(
            (
                _http_check(settings, "/health/live", "booking_liveness"),
                _http_check(settings, "/health/ready", "booking_readiness"),
                _http_check(settings, "/metrics", "booking_metrics"),
                _http_check(settings, "/api/bookings", "booking_business_read"),
            )
        )
        if settings.synthetic_booking_verification_enabled:
            try:
                response = httpx.post(
                    f"{settings.booking_service_url.rstrip('/')}/api/bookings",
                    json={
                        "passenger_name": "CloudOps Verification",
                        "flight_number": "CS404",
                        "origin": "DEL",
                        "destination": "LHR",
                        "booking_status": "confirmed",
                    },
                    timeout=settings.diagnostic_http_timeout_seconds,
                )
                checks.append(
                    _record(
                        "synthetic_booking_create",
                        response.status_code == 201,
                        details={"http_status": response.status_code},
                    )
                )
            except httpx.HTTPError as exc:
                checks.append(
                    _record(
                        "synthetic_booking_create",
                        False,
                        details={"error_type": type(exc).__name__},
                    )
                )
    else:
        checks.append(_record("verification_profile_supported", False))
    return {
        "profile": profile,
        "passed": bool(checks) and all(check["status"] == "passed" for check in checks),
        "checks": checks,
        "synthetic_booking_created": settings.synthetic_booking_verification_enabled,
    }
