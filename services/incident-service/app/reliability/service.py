from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.entities import (
    Incident,
    RecoveryAttempt,
    RecoveryOrchestration,
    ReliabilityMeasurement,
)
from app.models.enums import OrchestrationTriggerType, RecoveryStatus
from app.observability.metrics import (
    INCIDENT_MTTA_SECONDS,
    INCIDENT_MTTD_SECONDS,
    INCIDENT_MTTR_SECONDS,
)


def _seconds(end: datetime | None, start: datetime | None) -> float | None:
    if end is None or start is None:
        return None
    if end.tzinfo is None:
        end = end.replace(tzinfo=UTC)
    if start.tzinfo is None:
        start = start.replace(tzinfo=UTC)
    return max(0.0, (end - start).total_seconds())


def update_reliability_measurement(
    db: Session,
    *,
    incident: Incident,
    orchestration: RecoveryOrchestration | None = None,
    recovered_at: datetime | None = None,
    recovery_success: bool | None = None,
) -> ReliabilityMeasurement:
    measurement = db.scalar(
        select(ReliabilityMeasurement).where(
            ReliabilityMeasurement.incident_id == incident.id
        )
    )
    if measurement is None:
        measurement = ReliabilityMeasurement(
            incident=incident,
            detected_at=incident.detected_at,
            recovery_attempt_count=0,
        )
        db.add(measurement)
    measurement.detected_at = incident.detected_at
    measurement.acknowledged_at = incident.acknowledged_at
    measurement.resolved_at = incident.resolved_at
    measurement.mttd_seconds = _seconds(incident.detected_at, incident.starts_at)
    measurement.mtta_seconds = _seconds(incident.acknowledged_at, incident.detected_at)
    if orchestration is not None and orchestration.started_at is not None:
        if measurement.recovery_started_at is None:
            measurement.recovery_started_at = orchestration.started_at
        elif orchestration.started_at < measurement.recovery_started_at:
            measurement.recovery_started_at = orchestration.started_at
    if recovered_at is not None:
        measurement.recovered_at = recovered_at
    measurement.mttr_seconds = _seconds(measurement.recovered_at, incident.detected_at)
    completion = orchestration.completed_at if orchestration is not None else None
    measurement.total_recovery_duration_seconds = _seconds(
        completion, measurement.recovery_started_at
    )
    measurement.recovery_attempt_count = int(
        db.scalar(
            select(func.count(RecoveryAttempt.id)).where(
                RecoveryAttempt.incident_id == incident.id
            )
        )
        or 0
    )
    if recovery_success is not None:
        measurement.recovery_success = recovery_success
    measurement.updated_at = datetime.now(UTC)
    db.flush()

    labels = {"service": incident.service.name, "severity": incident.severity.value}
    if measurement.mttd_seconds is not None:
        INCIDENT_MTTD_SECONDS.labels(**labels).set(measurement.mttd_seconds)
    if measurement.mtta_seconds is not None:
        INCIDENT_MTTA_SECONDS.labels(**labels).set(measurement.mtta_seconds)
    if measurement.mttr_seconds is not None:
        INCIDENT_MTTR_SECONDS.labels(**labels).set(measurement.mttr_seconds)
    return measurement


def reliability_measurement_dict(value: ReliabilityMeasurement) -> dict[str, object]:
    return {
        "id": value.id,
        "incident_id": value.incident_id,
        "detected_at": value.detected_at,
        "acknowledged_at": value.acknowledged_at,
        "recovery_started_at": value.recovery_started_at,
        "recovered_at": value.recovered_at,
        "resolved_at": value.resolved_at,
        "mttd_seconds": value.mttd_seconds,
        "mtta_seconds": value.mtta_seconds,
        "mttr_seconds": value.mttr_seconds,
        "resolution_time_seconds": _seconds(value.resolved_at, value.detected_at),
        "total_recovery_duration_seconds": value.total_recovery_duration_seconds,
        "recovery_attempt_count": value.recovery_attempt_count,
        "recovery_success": value.recovery_success,
        "created_at": value.created_at,
        "updated_at": value.updated_at,
    }


def reliability_summary(db: Session) -> dict[str, object]:
    incidents = list(db.scalars(select(Incident)).all())
    measurements = list(db.scalars(select(ReliabilityMeasurement)).all())
    attempts = list(db.scalars(select(RecoveryAttempt)).all())
    orchestrations = list(db.scalars(select(RecoveryOrchestration)).all())
    successful_attempts = sum(item.status == RecoveryStatus.succeeded for item in attempts)
    automatic = [
        item
        for item in orchestrations
        if item.trigger_type in {OrchestrationTriggerType.alert, OrchestrationTriggerType.system}
        and item.current_state.value in {"succeeded", "failed", "escalated"}
    ]
    automatic_successes = sum(item.current_state.value == "succeeded" for item in automatic)

    def average(field: str) -> float | None:
        values = [getattr(item, field) for item in measurements if getattr(item, field) is not None]
        return sum(values) / len(values) if values else None

    return {
        "total_incidents": len(incidents),
        "measured_incidents": len(measurements),
        "mttd_seconds": average("mttd_seconds"),
        "mtta_seconds": average("mtta_seconds"),
        "mttr_seconds": average("mttr_seconds"),
        "average_recovery_duration_seconds": average("total_recovery_duration_seconds"),
        "recovery_success_rate": successful_attempts / len(attempts) if attempts else None,
        "automatic_recovery_success_rate": automatic_successes / len(automatic) if automatic else None,
        "escalation_rate": (
            sum(incident.status.value == "escalated" for incident in incidents) / len(incidents)
            if incidents
            else None
        ),
    }

