import httpx

from app.diagnostics.models import CheckContext, CheckResult
from app.models.enums import DiagnosticCheckCategory, DiagnosticCheckStatus


def booking_container_evidence(context: CheckContext) -> CheckResult:
    response = httpx.get(
        f"{context.settings.recovery_agent_url.rstrip('/')}/api/v1/diagnostics/booking-service",
        headers={
            "Authorization": (
                "Bearer " + context.settings.recovery_agent_token.get_secret_value()
            )
        },
        timeout=context.settings.diagnostic_http_timeout_seconds,
    )
    if response.status_code != 200:
        return CheckResult(
            "booking_container_evidence",
            DiagnosticCheckCategory.container,
            DiagnosticCheckStatus.error,
            "Recovery-agent container evidence was unavailable.",
            {"http_status": response.status_code},
        )
    payload = response.json()
    running = payload.get("container_status") == "running"
    health = payload.get("health_status")
    healthy = health in {None, "none", "healthy"}
    status = (
        DiagnosticCheckStatus.passed
        if running and healthy
        else DiagnosticCheckStatus.failed
    )
    return CheckResult(
        "booking_container_evidence",
        DiagnosticCheckCategory.container,
        status,
        "Booking container is running." if running else "Booking container is not running.",
        {
            "container_found": payload.get("container_found", False),
            "container_status": payload.get("container_status"),
            "health_status": health,
            "restart_count": payload.get("restart_count", 0),
            "started_at": payload.get("started_at"),
            "image_name": payload.get("image_name"),
            "recent_logs": payload.get("recent_logs", [])[:50],
            "cpu_percent": payload.get("cpu_percent"),
            "memory_usage_bytes": payload.get("memory_usage_bytes"),
            "memory_limit_bytes": payload.get("memory_limit_bytes"),
            "network_receive_bytes": payload.get("network_receive_bytes"),
            "network_transmit_bytes": payload.get("network_transmit_bytes"),
        },
    )
