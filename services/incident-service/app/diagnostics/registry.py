from app.diagnostics.checks.application import (
    booking_liveness,
    booking_metrics,
    booking_readiness,
    business_read,
    prometheus_application_signals,
)
from app.diagnostics.checks.business import recent_incident_context
from app.diagnostics.checks.configuration import safe_configuration_presence
from app.diagnostics.checks.container import booking_container_evidence
from app.diagnostics.checks.database import (
    booking_database_dependency_signal,
    incident_database_connectivity,
)
from app.diagnostics.checks.network import dns_resolution, tcp_connectivity
from app.diagnostics.models import DiagnosticCheckFunction


def diagnostic_checks() -> tuple[DiagnosticCheckFunction, ...]:
    return (
        booking_liveness,
        booking_readiness,
        booking_metrics,
        incident_database_connectivity,
        booking_database_dependency_signal,
        dns_resolution,
        tcp_connectivity,
        booking_container_evidence,
        recent_incident_context,
        safe_configuration_presence,
        business_read,
        prometheus_application_signals,
    )
