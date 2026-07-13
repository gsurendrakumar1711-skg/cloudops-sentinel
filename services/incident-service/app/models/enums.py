from enum import StrEnum


class BusinessCriticality(StrEnum):
    low = "low"
    medium = "medium"
    high = "high"
    mission_critical = "mission_critical"


class IncidentStatus(StrEnum):
    open = "open"
    acknowledged = "acknowledged"
    investigating = "investigating"
    mitigation_in_progress = "mitigation_in_progress"
    recovered = "recovered"
    resolved = "resolved"
    escalated = "escalated"
    suppressed = "suppressed"


class IncidentSeverity(StrEnum):
    critical = "critical"
    high = "high"
    warning = "warning"
    low = "low"
    info = "info"


class AlertStatus(StrEnum):
    firing = "firing"
    resolved = "resolved"


class ActorType(StrEnum):
    system = "system"
    user = "user"
    alertmanager = "alertmanager"


class RecoveryStatus(StrEnum):
    pending = "pending"
    running = "running"
    succeeded = "succeeded"
    failed = "failed"
    skipped = "skipped"


class DiagnosticLevel(StrEnum):
    l1 = "l1"
    l2 = "l2"
    combined = "combined"


class DiagnosticTriggerType(StrEnum):
    manual = "manual"
    api = "api"
    system = "system"


class DiagnosticRunStatus(StrEnum):
    pending = "pending"
    running = "running"
    completed = "completed"
    failed = "failed"
    partial = "partial"


class DiagnosticConfidence(StrEnum):
    low = "low"
    medium = "medium"
    high = "high"


class DiagnosticCheckCategory(StrEnum):
    application = "application"
    container = "container"
    network = "network"
    database = "database"
    resource = "resource"
    dependency = "dependency"
    configuration = "configuration"
    business = "business"


class DiagnosticCheckStatus(StrEnum):
    passed = "passed"
    failed = "failed"
    warning = "warning"
    skipped = "skipped"
    error = "error"


class RecoveryActionType(StrEnum):
    restart_booking_service = "restart_booking_service"
    verify_only = "verify_only"
    no_action = "no_action"
    escalate = "escalate"
    collect_evidence = "collect_evidence"


class RiskLevel(StrEnum):
    low = "low"
    medium = "medium"
    high = "high"
