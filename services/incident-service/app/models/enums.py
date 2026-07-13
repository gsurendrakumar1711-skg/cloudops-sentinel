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
