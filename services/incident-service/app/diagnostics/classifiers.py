from app.diagnostics.models import CheckResult, Classification
from app.models.entities import Incident
from app.models.enums import DiagnosticCheckStatus, DiagnosticConfidence


def _result(results: dict[str, CheckResult], name: str) -> CheckResult | None:
    return results.get(name)


def _passed(results: dict[str, CheckResult], name: str) -> bool:
    result = _result(results, name)
    return result is not None and result.status == DiagnosticCheckStatus.passed


def _detail(results: dict[str, CheckResult], name: str, key: str, default: object = None) -> object:
    result = _result(results, name)
    return result.details.get(key, default) if result is not None else default


def classify_probable_cause(
    incident: Incident, results: dict[str, CheckResult]
) -> Classification:
    liveness = _passed(results, "booking_service_liveness")
    readiness = _passed(results, "booking_service_readiness")
    container_status = _detail(
        results, "booking_container_evidence", "container_status"
    )
    container_found = bool(
        _detail(results, "booking_container_evidence", "container_found", False)
    )
    restart_count = int(
        _detail(results, "booking_container_evidence", "restart_count", 0) or 0
    )
    tcp_targets = _detail(results, "internal_tcp_connectivity", "targets", {})
    booking_tcp = (
        bool(tcp_targets.get("booking-service:8000"))
        if isinstance(tcp_targets, dict)
        else False
    )
    dependency_healthy = _passed(results, "booking_database_dependency_signal")
    signals = _result(results, "prometheus_application_signals")
    recent_5xx = float(signals.details.get("recent_5xx_count", 0) or 0) if signals else 0
    request_rate = (
        float(signals.details.get("request_rate_per_second", 0) or 0)
        if signals
        else 0
    )
    cpu_percent = float(
        _detail(results, "booking_container_evidence", "cpu_percent", 0) or 0
    )
    memory_usage = float(
        _detail(results, "booking_container_evidence", "memory_usage_bytes", 0) or 0
    )
    memory_limit = float(
        _detail(results, "booking_container_evidence", "memory_limit_bytes", 0) or 0
    )
    resource_elevated = cpu_percent >= 80 or (
        memory_limit > 0 and memory_usage / memory_limit >= 0.85
    )

    if not liveness and not booking_tcp:
        confidence = (
            DiagnosticConfidence.high
            if container_found and container_status != "running"
            else DiagnosticConfidence.medium
        )
        return Classification(
            "booking_service_unavailable",
            confidence,
            "Evidence indicates the booking service is probably unavailable.",
            [
                {
                    "action": "restart_booking_service",
                    "reason": "Consider one manually approved allowlisted restart after evidence capture.",
                }
            ],
        )

    if liveness and not readiness and not dependency_healthy:
        return Classification(
            "database_dependency_failure",
            DiagnosticConfidence.high,
            "The live process probably cannot use its database dependency.",
            [
                {
                    "action": "no_action",
                    "reason": "Do not restart booking-service blindly; escalate the dependency failure.",
                }
            ],
        )

    if incident.occurrence_count >= 3 or restart_count >= 2:
        return Classification(
            "repeated_application_failure",
            DiagnosticConfidence.high,
            "Incident and restart evidence indicates a probable repeated failure pattern.",
            [
                {
                    "action": "escalate",
                    "reason": "Preserve evidence and escalate; Sprint 4 does not perform repeated restarts.",
                }
            ],
        )

    if (
        incident.alert_name == "BookingServiceHighErrorRate"
        and liveness
        and readiness
        and recent_5xx > 0
    ):
        return Classification(
            "application_error_pattern",
            DiagnosticConfidence.medium,
            "Healthy endpoints with recent 5xx evidence indicate a probable application error pattern.",
            [
                {
                    "action": "collect_evidence",
                    "reason": "Collect request-correlated evidence; do not restart automatically.",
                }
            ],
        )

    if cpu_percent >= 80 and liveness and readiness and request_rate > 0 and recent_5xx == 0:
        return Classification(
            "legitimate_high_load",
            DiagnosticConfidence.medium,
            "Healthy traffic with elevated CPU is probably legitimate load rather than a crash.",
            [
                {
                    "action": "collect_evidence",
                    "reason": "Recommend capacity investigation or scaling; do not restart.",
                }
            ],
        )

    if (
        incident.alert_name == "BookingServiceHighLatency"
        and liveness
        and readiness
        and dependency_healthy
        and resource_elevated
    ):
        return Classification(
            "resource_pressure_or_load",
            DiagnosticConfidence.medium,
            "Healthy dependencies with elevated resource evidence suggest probable pressure or load.",
            [
                {
                    "action": "collect_evidence",
                    "reason": "Collect bounded resource evidence and investigate scaling or latency sources.",
                }
            ],
        )

    return Classification(
        "undetermined",
        DiagnosticConfidence.low,
        "Current evidence is insufficient to identify a probable cause.",
        [
            {
                "action": "manual_investigation",
                "reason": "Continue manual investigation and gather targeted evidence.",
            }
        ],
    )
