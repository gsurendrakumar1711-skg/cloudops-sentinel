from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.serializers import (
    alert_event_dict,
    audit_log_dict,
    comment_dict,
    diagnostic_run_dict,
    incident_detail_dict,
    incident_dict,
    notification_dict,
    recovery_attempt_dict,
    recovery_orchestration_dict,
)
from app.core.request_context import get_request_id
from app.db.session import get_db
from app.models.entities import Incident, IncidentComment, ServiceRecord
from app.models.enums import ActorType, IncidentSeverity, IncidentStatus
from app.schemas.incidents import (
    ActorNoteRequest,
    CommentRequest,
    EscalateRequest,
    ResolveRequest,
)
from app.services.audit import record_audit
from app.services.lifecycle import InvalidTransitionError, transition_incident
from app.reliability.service import reliability_measurement_dict

router = APIRouter(prefix="/incidents", tags=["incidents"])
DatabaseSession = Annotated[Session, Depends(get_db)]


def _incident_or_404(db: Session, incident_id: int) -> Incident:
    incident = db.get(Incident, incident_id)
    if incident is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    return incident


@router.get("/statistics/summary")
def incident_statistics(db: DatabaseSession) -> dict[str, Any]:
    incidents = list(db.scalars(select(Incident)).all())
    by_severity = {severity.value: 0 for severity in IncidentSeverity}
    by_category: dict[str, int] = {}
    by_service: dict[str, int] = {}
    acknowledgement_seconds: list[float] = []
    resolution_seconds: list[float] = []
    for incident in incidents:
        by_severity[incident.severity.value] += 1
        by_category[incident.category] = by_category.get(incident.category, 0) + 1
        by_service[incident.service.name] = by_service.get(incident.service.name, 0) + 1
        if incident.acknowledged_at is not None:
            acknowledgement_seconds.append(
                (incident.acknowledged_at - incident.detected_at).total_seconds()
            )
        if incident.resolved_at is not None:
            resolution_seconds.append(
                (incident.resolved_at - incident.detected_at).total_seconds()
            )
    counts = {status.value: 0 for status in IncidentStatus}
    for incident in incidents:
        counts[incident.status.value] += 1
    return {
        "total_incidents": len(incidents),
        "open_incidents": counts["open"],
        "acknowledged_incidents": counts["acknowledged"],
        "investigating_incidents": counts["investigating"],
        "escalated_incidents": counts["escalated"],
        "resolved_incidents": counts["resolved"],
        "incidents_by_severity": by_severity,
        "incidents_by_category": by_category,
        "incidents_by_service": by_service,
        "average_acknowledgement_seconds": (
            sum(acknowledgement_seconds) / len(acknowledgement_seconds)
            if acknowledgement_seconds
            else None
        ),
        "average_resolution_seconds": (
            sum(resolution_seconds) / len(resolution_seconds) if resolution_seconds else None
        ),
    }


@router.get("/by-number/{incident_number}")
def get_incident_by_number(incident_number: str, db: DatabaseSession) -> dict[str, Any]:
    incident = db.scalar(
        select(Incident).where(Incident.incident_number == incident_number[:32])
    )
    if incident is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    return incident_detail_dict(incident)


@router.get("")
def list_incidents(
    db: DatabaseSession,
    status_filter: IncidentStatus | None = Query(default=None, alias="status"),
    severity: IncidentSeverity | None = None,
    service: str | None = Query(default=None, max_length=100),
    category: str | None = Query(default=None, max_length=50),
    environment: str | None = Query(default=None, max_length=50),
    created_from: datetime | None = None,
    created_to: datetime | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> dict[str, Any]:
    statement = select(Incident).join(Incident.service)
    count_statement = select(func.count(Incident.id)).join(Incident.service)
    conditions = []
    if status_filter is not None:
        conditions.append(Incident.status == status_filter)
    if severity is not None:
        conditions.append(Incident.severity == severity)
    if service is not None:
        conditions.append(ServiceRecord.name == service)
    if category is not None:
        conditions.append(Incident.category == category)
    if environment is not None:
        conditions.append(Incident.environment == environment)
    if created_from is not None:
        conditions.append(Incident.created_at >= created_from)
    if created_to is not None:
        conditions.append(Incident.created_at <= created_to)
    statement = statement.where(*conditions)
    count_statement = count_statement.where(*conditions)
    total = db.scalar(count_statement) or 0
    incidents = list(
        db.scalars(
            statement.order_by(Incident.created_at.desc(), Incident.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        ).all()
    )
    return {
        "items": [incident_dict(incident) for incident in incidents],
        "page": page,
        "page_size": page_size,
        "total": total,
    }


@router.get("/{incident_id}")
def get_incident(incident_id: int, db: DatabaseSession) -> dict[str, Any]:
    return incident_detail_dict(_incident_or_404(db, incident_id))


def _perform_transition(
    db: Session,
    incident_id: int,
    target: IncidentStatus,
    actor: str,
    *,
    details: dict[str, Any] | None = None,
    resolution_summary: str | None = None,
) -> dict[str, Any]:
    incident = _incident_or_404(db, incident_id)
    try:
        transition_incident(
            db,
            incident,
            target,
            actor=actor,
            details=details,
            resolution_summary=resolution_summary,
        )
        db.commit()
    except InvalidTransitionError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return incident_dict(incident)


@router.post("/{incident_id}/acknowledge")
def acknowledge(
    incident_id: int, payload: ActorNoteRequest, db: DatabaseSession
) -> dict[str, Any]:
    return _perform_transition(
        db, incident_id, IncidentStatus.acknowledged, payload.actor, details={"note": payload.note}
    )


@router.post("/{incident_id}/investigate")
def investigate(
    incident_id: int, payload: ActorNoteRequest, db: DatabaseSession
) -> dict[str, Any]:
    return _perform_transition(
        db, incident_id, IncidentStatus.investigating, payload.actor, details={"note": payload.note}
    )


@router.post("/{incident_id}/start-mitigation")
def start_mitigation(
    incident_id: int, payload: ActorNoteRequest, db: DatabaseSession
) -> dict[str, Any]:
    return _perform_transition(
        db,
        incident_id,
        IncidentStatus.mitigation_in_progress,
        payload.actor,
        details={"note": payload.note},
    )


@router.post("/{incident_id}/mark-recovered")
def mark_recovered(
    incident_id: int, payload: ActorNoteRequest, db: DatabaseSession
) -> dict[str, Any]:
    return _perform_transition(
        db, incident_id, IncidentStatus.recovered, payload.actor, details={"note": payload.note}
    )


@router.post("/{incident_id}/resolve")
def resolve(incident_id: int, payload: ResolveRequest, db: DatabaseSession) -> dict[str, Any]:
    return _perform_transition(
        db,
        incident_id,
        IncidentStatus.resolved,
        payload.actor,
        details={
            "request_id": get_request_id(),
            "resolution_summary": payload.resolution_summary,
        },
        resolution_summary=payload.resolution_summary,
    )


@router.post("/{incident_id}/escalate")
def escalate(
    incident_id: int, payload: EscalateRequest, db: DatabaseSession
) -> dict[str, Any]:
    return _perform_transition(
        db,
        incident_id,
        IncidentStatus.escalated,
        payload.actor,
        details={"reason": payload.reason},
    )


@router.post("/{incident_id}/comments", status_code=status.HTTP_201_CREATED)
def add_comment(
    incident_id: int, payload: CommentRequest, db: DatabaseSession
) -> dict[str, Any]:
    incident = _incident_or_404(db, incident_id)
    comment = IncidentComment(
        incident=incident, author=payload.author, comment=payload.comment
    )
    db.add(comment)
    db.flush()
    record_audit(
        db,
        incident=incident,
        actor_type=ActorType.user,
        actor=payload.author,
        action="incident_comment_added",
        resource_type="incident_comment",
        resource_id=str(comment.id),
        details={},
    )
    db.commit()
    return comment_dict(comment)


@router.get("/{incident_id}/timeline")
def timeline(incident_id: int, db: DatabaseSession) -> dict[str, Any]:
    incident = _incident_or_404(db, incident_id)
    entries: list[dict[str, Any]] = []
    entries.extend(
        {
            "type": "alert_event",
            "timestamp": event.received_at,
            "data": alert_event_dict(event),
        }
        for event in incident.alert_events
    )
    entries.extend(
        {"type": "audit_log", "timestamp": entry.created_at, "data": audit_log_dict(entry)}
        for entry in incident.audit_logs
    )
    entries.extend(
        {"type": "comment", "timestamp": comment.created_at, "data": comment_dict(comment)}
        for comment in incident.comments
    )
    entries.extend(
        {
            "type": "diagnostic_run",
            "timestamp": run.created_at,
            "data": diagnostic_run_dict(run),
        }
        for run in incident.diagnostic_runs
    )
    entries.extend(
        {
            "type": "recovery_attempt",
            "timestamp": attempt.created_at,
            "data": recovery_attempt_dict(attempt),
        }
        for attempt in incident.recovery_attempts
    )
    entries.extend(
        {
            "type": "recovery_orchestration",
            "timestamp": item.created_at,
            "data": recovery_orchestration_dict(item, include_attempts=False),
        }
        for item in incident.recovery_orchestrations
    )
    entries.extend(
        {
            "type": "notification",
            "timestamp": item.created_at,
            "data": notification_dict(item),
        }
        for item in incident.notifications
    )
    if incident.reliability_measurement is not None:
        entries.append(
            {
                "type": "reliability_measurement",
                "timestamp": incident.reliability_measurement.created_at,
                "data": reliability_measurement_dict(incident.reliability_measurement),
            }
        )
    entries.sort(key=lambda entry: entry["timestamp"])
    return {"incident_id": incident.id, "items": entries}
