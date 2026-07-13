from typing import Final

from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram
from sqlalchemy.exc import IntegrityError, OperationalError, TimeoutError

REGISTRY: Final = CollectorRegistry(auto_describe=True)

ALERTS_RECEIVED = Counter(
    "cloudops_incident_alerts_received_total",
    "Validated Alertmanager alerts received by bounded alert name, status, and severity.",
    ("alert_name", "status", "severity"),
    registry=REGISTRY,
)
INCIDENTS_CREATED = Counter(
    "cloudops_incident_incidents_created_total",
    "Incidents created by severity and bounded category.",
    ("severity", "category"),
    registry=REGISTRY,
)
INCIDENTS_DEDUPLICATED = Counter(
    "cloudops_incident_incidents_deduplicated_total",
    "Firing alerts correlated into active incidents by bounded alert name.",
    ("alert_name",),
    registry=REGISTRY,
)
STATE_TRANSITIONS = Counter(
    "cloudops_incident_incident_state_transitions_total",
    "Controlled incident lifecycle transitions by previous and new state.",
    ("from_state", "to_state"),
    registry=REGISTRY,
)
WEBHOOK_ERRORS = Counter(
    "cloudops_incident_webhook_errors_total",
    "Alertmanager webhook errors by bounded classification.",
    ("error_type",),
    registry=REGISTRY,
)
DATABASE_ERRORS = Counter(
    "cloudops_incident_database_errors_total",
    "Incident-service database errors by bounded operation and error classification.",
    ("operation", "error_type"),
    registry=REGISTRY,
)
PROCESSING_DURATION = Histogram(
    "cloudops_incident_processing_duration_seconds",
    "Incident processing duration in seconds by bounded operation.",
    ("operation",),
    buckets=(0.001, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5),
    registry=REGISTRY,
)
READINESS_STATUS = Gauge(
    "cloudops_incident_readiness_status",
    "Whether the latest incident-service database readiness check succeeded (1) or failed (0).",
    registry=REGISTRY,
)
APPLICATION_INFO = Gauge(
    "cloudops_incident_application_info",
    "Static incident-service build and environment information.",
    ("service", "version", "environment"),
    registry=REGISTRY,
)
DIAGNOSTIC_RUNS = Counter(
    "cloudops_incident_diagnostic_runs_total",
    "Diagnostic runs by controlled level and final status.",
    ("level", "status"),
    registry=REGISTRY,
)
DIAGNOSTIC_CHECKS = Counter(
    "cloudops_incident_diagnostic_checks_total",
    "Diagnostic checks by controlled category and result.",
    ("category", "status"),
    registry=REGISTRY,
)
PROBABLE_CAUSES = Counter(
    "cloudops_incident_probable_causes_total",
    "Deterministic probable-cause classifications by bounded cause and confidence.",
    ("probable_cause", "confidence"),
    registry=REGISTRY,
)
RECOVERY_POLICY_RECOMMENDATIONS = Counter(
    "cloudops_incident_recovery_policy_recommendations_total",
    "Recovery policy recommendations by controlled action and risk.",
    ("action_type", "risk_level"),
    registry=REGISTRY,
)
RECOVERY_ATTEMPTS = Counter(
    "cloudops_incident_recovery_attempts_total",
    "Manual recovery attempts by controlled action and final status.",
    ("action_type", "status"),
    registry=REGISTRY,
)
RECOVERY_DURATION = Histogram(
    "cloudops_incident_recovery_duration_seconds",
    "Manual recovery action duration by controlled action type.",
    ("action_type",),
    buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 20, 30),
    registry=REGISTRY,
)
VERIFICATION_CHECKS = Counter(
    "cloudops_incident_verification_checks_total",
    "Post-recovery verification checks by bounded check name and result.",
    ("check_name", "status"),
    registry=REGISTRY,
)

KNOWN_ALERT_NAMES: Final = frozenset(
    {
        "BookingServiceDown",
        "BookingServiceReadinessFailed",
        "BookingServiceDatabaseErrors",
        "BookingServiceHighErrorRate",
        "BookingServiceHighLatency",
    }
)


def metric_alert_name(alert_name: str) -> str:
    return alert_name if alert_name in KNOWN_ALERT_NAMES else "unknown"


def set_application_info(service: str, version: str, environment: str) -> None:
    APPLICATION_INFO.labels(service=service, version=version, environment=environment).set(1)


def classify_database_error(exc: BaseException) -> str:
    if isinstance(exc, TimeoutError):
        return "timeout"
    if isinstance(exc, IntegrityError):
        return "integrity_error"
    if isinstance(exc, OperationalError):
        return "connection_error"
    return "unknown_database_error"


def observe_database_error(operation: str, exc: BaseException) -> None:
    DATABASE_ERRORS.labels(operation=operation, error_type=classify_database_error(exc)).inc()
