from typing import Any

from app.models.entities import (
    AlertEvent,
    AuditLog,
    Incident,
    IncidentComment,
    RecoveryAttempt,
    ServiceRecord,
)


def service_dict(service: ServiceRecord) -> dict[str, Any]:
    return {
        "id": service.id,
        "name": service.name,
        "environment": service.environment,
        "owner_team": service.owner_team,
        "business_criticality": service.business_criticality.value,
        "enabled": service.enabled,
        "created_at": service.created_at,
        "updated_at": service.updated_at,
    }


def incident_dict(incident: Incident) -> dict[str, Any]:
    return {
        "id": incident.id,
        "incident_number": incident.incident_number,
        "service_id": incident.service_id,
        "service_name": incident.service.name,
        "alert_name": incident.alert_name,
        "alert_fingerprint": incident.alert_fingerprint,
        "title": incident.title,
        "description": incident.description,
        "category": incident.category,
        "severity": incident.severity.value,
        "status": incident.status.value,
        "source": incident.source,
        "environment": incident.environment,
        "starts_at": incident.starts_at,
        "detected_at": incident.detected_at,
        "acknowledged_at": incident.acknowledged_at,
        "resolved_at": incident.resolved_at,
        "last_alert_at": incident.last_alert_at,
        "occurrence_count": incident.occurrence_count,
        "assigned_to": incident.assigned_to,
        "resolution_summary": incident.resolution_summary,
        "created_at": incident.created_at,
        "updated_at": incident.updated_at,
    }


def alert_event_dict(event: AlertEvent) -> dict[str, Any]:
    return {
        "id": event.id,
        "incident_id": event.incident_id,
        "alert_name": event.alert_name,
        "fingerprint": event.fingerprint,
        "alert_status": event.alert_status.value,
        "severity": event.severity.value,
        "category": event.category,
        "source": event.source,
        "service_name": event.service_name,
        "summary": event.summary,
        "description": event.description,
        "starts_at": event.starts_at,
        "ends_at": event.ends_at,
        "received_at": event.received_at,
        "payload_json": event.payload_json,
    }


def audit_log_dict(entry: AuditLog) -> dict[str, Any]:
    return {
        "id": entry.id,
        "incident_id": entry.incident_id,
        "actor_type": entry.actor_type.value,
        "actor": entry.actor,
        "action": entry.action,
        "resource_type": entry.resource_type,
        "resource_id": entry.resource_id,
        "previous_state": entry.previous_state,
        "new_state": entry.new_state,
        "details_json": entry.details_json,
        "created_at": entry.created_at,
    }


def comment_dict(comment: IncidentComment) -> dict[str, Any]:
    return {
        "id": comment.id,
        "incident_id": comment.incident_id,
        "author": comment.author,
        "comment": comment.comment,
        "created_at": comment.created_at,
    }


def recovery_attempt_dict(attempt: RecoveryAttempt) -> dict[str, Any]:
    return {
        "id": attempt.id,
        "incident_id": attempt.incident_id,
        "action": attempt.action,
        "attempt_number": attempt.attempt_number,
        "status": attempt.status.value,
        "started_at": attempt.started_at,
        "completed_at": attempt.completed_at,
        "output_summary": attempt.output_summary,
        "verification_result": attempt.verification_result,
        "created_at": attempt.created_at,
    }


def incident_detail_dict(incident: Incident) -> dict[str, Any]:
    result = incident_dict(incident)
    result.update(
        {
            "service": service_dict(incident.service),
            "alert_events": [alert_event_dict(event) for event in incident.alert_events],
            "audit_timeline": [audit_log_dict(entry) for entry in incident.audit_logs],
            "comments": [comment_dict(comment) for comment in incident.comments],
            "recovery_attempts": [
                recovery_attempt_dict(attempt) for attempt in incident.recovery_attempts
            ],
        }
    )
    return result
