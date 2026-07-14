import logging
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.models.entities import Incident
from app.models.enums import ActorType, IncidentStatus
from app.observability.metrics import STATE_TRANSITIONS
from app.policies.lifecycle import alert_resolution_is_allowed, transition_is_allowed
from app.services.audit import record_audit

logger = logging.getLogger(__name__)
ALERTMANAGER_RESOLUTION_SUMMARY = "Alertmanager reported this alert as resolved."


class InvalidTransitionError(Exception):
    pass


def transition_incident(
    db: Session,
    incident: Incident,
    target: IncidentStatus,
    *,
    actor: str,
    actor_type: ActorType = ActorType.user,
    details: dict[str, Any] | None = None,
    resolution_summary: str | None = None,
) -> Incident:
    previous = incident.status
    if not transition_is_allowed(previous, target):
        raise InvalidTransitionError(f"Transition from {previous.value} to {target.value} is not allowed")

    _apply_transition(incident, target, resolution_summary=resolution_summary)
    record_audit(
        db,
        incident=incident,
        actor_type=actor_type,
        actor=actor,
        action="incident_state_transition",
        resource_type="incident",
        resource_id=str(incident.id),
        previous_state=previous.value,
        new_state=target.value,
        details=details,
    )
    STATE_TRANSITIONS.labels(from_state=previous.value, to_state=target.value).inc()
    logger.info(
        "Incident state transitioned",
        extra={
            "incident_id": incident.id,
            "incident_number": incident.incident_number,
            "action": "incident_state_transition",
            "previous_state": previous.value,
            "new_state": target.value,
            "actor": actor,
        },
    )
    db.flush()
    return incident


def apply_alert_resolution(db: Session, incident: Incident) -> Incident:
    previous = incident.status
    if not alert_resolution_is_allowed(previous):
        return incident
    target = IncidentStatus.resolved
    if previous == target:
        return incident

    _apply_transition(
        incident,
        target,
        resolution_summary=ALERTMANAGER_RESOLUTION_SUMMARY,
    )
    record_audit(
        db,
        incident=incident,
        actor_type=ActorType.alertmanager,
        actor="alertmanager",
        action="alert_resolved_incident",
        resource_type="incident",
        resource_id=str(incident.id),
        previous_state=previous.value,
        new_state=target.value,
        details={
            "alert_status": "resolved",
            "resolution_summary": ALERTMANAGER_RESOLUTION_SUMMARY,
        },
    )
    STATE_TRANSITIONS.labels(from_state=previous.value, to_state=target.value).inc()
    return incident


def apply_verified_recovery(db: Session, incident: Incident, *, actor: str) -> Incident:
    allowed = {
        IncidentStatus.open,
        IncidentStatus.acknowledged,
        IncidentStatus.investigating,
        IncidentStatus.mitigation_in_progress,
    }
    previous = incident.status
    if previous not in allowed:
        raise InvalidTransitionError(
            f"Verified recovery from {previous.value} is not allowed"
        )
    _apply_transition(incident, IncidentStatus.recovered)
    record_audit(
        db,
        incident=incident,
        actor_type=ActorType.user,
        actor=actor,
        action="verified_recovery_applied",
        resource_type="incident",
        resource_id=str(incident.id),
        previous_state=previous.value,
        new_state=IncidentStatus.recovered.value,
        details={"verification_required": True},
    )
    STATE_TRANSITIONS.labels(
        from_state=previous.value, to_state=IncidentStatus.recovered.value
    ).inc()
    return incident


def apply_recovery_mitigation(
    db: Session,
    incident: Incident,
    *,
    actor: str,
    actor_type: ActorType,
) -> Incident:
    allowed = {
        IncidentStatus.open,
        IncidentStatus.acknowledged,
        IncidentStatus.investigating,
        IncidentStatus.mitigation_in_progress,
    }
    previous = incident.status
    if previous not in allowed:
        raise InvalidTransitionError(
            f"Recovery mitigation from {previous.value} is not allowed"
        )
    if previous == IncidentStatus.mitigation_in_progress:
        return incident
    now = datetime.now(UTC)
    incident.status = IncidentStatus.mitigation_in_progress
    incident.updated_at = now
    if incident.acknowledged_at is None:
        incident.acknowledged_at = now
    record_audit(
        db,
        incident=incident,
        actor_type=actor_type,
        actor=actor,
        action="recovery_mitigation_started",
        resource_type="incident",
        resource_id=str(incident.id),
        previous_state=previous.value,
        new_state=IncidentStatus.mitigation_in_progress.value,
        details={"orchestrated": True},
    )
    STATE_TRANSITIONS.labels(
        from_state=previous.value,
        to_state=IncidentStatus.mitigation_in_progress.value,
    ).inc()
    db.flush()
    return incident


def _apply_transition(
    incident: Incident, target: IncidentStatus, *, resolution_summary: str | None = None
) -> None:
    now = datetime.now(UTC)
    incident.status = target
    incident.updated_at = now
    if target == IncidentStatus.acknowledged and incident.acknowledged_at is None:
        incident.acknowledged_at = now
    if target == IncidentStatus.resolved:
        incident.resolved_at = now
        if resolution_summary is not None:
            incident.resolution_summary = resolution_summary
