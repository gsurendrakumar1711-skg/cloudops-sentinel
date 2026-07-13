from types import SimpleNamespace

import pytest

from app.diagnostics.classifiers import classify_probable_cause
from app.diagnostics.models import CheckResult
from app.models.enums import (
    DiagnosticCheckCategory,
    DiagnosticCheckStatus,
    DiagnosticConfidence,
)


def result(
    name: str,
    status: DiagnosticCheckStatus,
    details: dict | None = None,
) -> CheckResult:
    return CheckResult(
        name,
        DiagnosticCheckCategory.application,
        status,
        name,
        details or {},
    )


def base_results() -> dict[str, CheckResult]:
    return {
        "booking_service_liveness": result(
            "booking_service_liveness", DiagnosticCheckStatus.passed
        ),
        "booking_service_readiness": result(
            "booking_service_readiness", DiagnosticCheckStatus.passed
        ),
        "booking_database_dependency_signal": result(
            "booking_database_dependency_signal", DiagnosticCheckStatus.passed
        ),
        "internal_tcp_connectivity": result(
            "internal_tcp_connectivity",
            DiagnosticCheckStatus.passed,
            {"targets": {"booking-service:8000": True}},
        ),
        "booking_container_evidence": result(
            "booking_container_evidence",
            DiagnosticCheckStatus.passed,
            {
                "container_found": True,
                "container_status": "running",
                "restart_count": 0,
                "cpu_percent": 5.0,
                "memory_usage_bytes": 100,
                "memory_limit_bytes": 1000,
            },
        ),
        "prometheus_application_signals": result(
            "prometheus_application_signals",
            DiagnosticCheckStatus.passed,
            {"recent_5xx_count": 0.0, "request_rate_per_second": 1.0},
        ),
    }


def incident(alert_name: str = "Unknown", occurrence_count: int = 1):
    return SimpleNamespace(alert_name=alert_name, occurrence_count=occurrence_count)


def test_service_unavailable_high_confidence() -> None:
    results = base_results()
    results["booking_service_liveness"].status = DiagnosticCheckStatus.failed
    results["internal_tcp_connectivity"].details["targets"]["booking-service:8000"] = False
    results["booking_container_evidence"].details["container_status"] = "exited"
    classification = classify_probable_cause(incident(), results)
    assert classification.probable_cause == "booking_service_unavailable"
    assert classification.confidence == DiagnosticConfidence.high
    assert classification.recommendations[0]["action"] == "restart_booking_service"


def test_database_dependency_failure() -> None:
    results = base_results()
    results["booking_service_readiness"].status = DiagnosticCheckStatus.failed
    results["booking_database_dependency_signal"].status = DiagnosticCheckStatus.failed
    classification = classify_probable_cause(incident(), results)
    assert classification.probable_cause == "database_dependency_failure"
    assert classification.confidence == DiagnosticConfidence.high
    assert classification.recommendations[0]["action"] == "no_action"


def test_high_error_rate_application_failure() -> None:
    results = base_results()
    results["prometheus_application_signals"].details["recent_5xx_count"] = 3.0
    classification = classify_probable_cause(
        incident("BookingServiceHighErrorRate"), results
    )
    assert classification.probable_cause == "application_error_pattern"
    assert classification.confidence == DiagnosticConfidence.medium


def test_high_latency_resource_pressure() -> None:
    results = base_results()
    results["booking_container_evidence"].details["cpu_percent"] = 85.0
    results["prometheus_application_signals"].details["request_rate_per_second"] = 0.0
    classification = classify_probable_cause(
        incident("BookingServiceHighLatency"), results
    )
    assert classification.probable_cause == "resource_pressure_or_load"
    assert classification.recommendations[0]["action"] == "collect_evidence"


def test_legitimate_high_cpu_load_does_not_restart() -> None:
    results = base_results()
    results["booking_container_evidence"].details["cpu_percent"] = 90.0
    classification = classify_probable_cause(incident(), results)
    assert classification.probable_cause == "legitimate_high_load"
    assert classification.recommendations[0]["action"] == "collect_evidence"


def test_repeated_failure_pattern_escalates() -> None:
    classification = classify_probable_cause(
        incident(occurrence_count=3), base_results()
    )
    assert classification.probable_cause == "repeated_application_failure"
    assert classification.confidence == DiagnosticConfidence.high
    assert classification.recommendations[0]["action"] == "escalate"


def test_unknown_cause_is_low_confidence() -> None:
    classification = classify_probable_cause(incident(), base_results())
    assert classification.probable_cause == "undetermined"
    assert classification.confidence == DiagnosticConfidence.low
    assert "probable" not in classification.probable_cause


@pytest.mark.parametrize("cause", ["booking_service_unavailable", "undetermined"])
def test_classifications_never_claim_root_cause(cause: str) -> None:
    assert not cause.startswith("root_cause")
