from typing import Any

from app.models.entities import (
    AlertEvent,
    AuditLog,
    DiagnosticCheck,
    DiagnosticRun,
    Incident,
    IncidentComment,
    Notification,
    RecoveryOrchestration,
    RecoveryAttempt,
    RecoveryPolicy,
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
        "policy_id": attempt.policy_id,
        "diagnostic_run_id": attempt.diagnostic_run_id,
        "orchestration_id": attempt.orchestration_id,
        "action": attempt.action,
        "action_type": attempt.action_type.value if attempt.action_type else None,
        "attempt_number": attempt.attempt_number,
        "status": attempt.status.value,
        "started_at": attempt.started_at,
        "completed_at": attempt.completed_at,
        "requested_by": attempt.requested_by,
        "approved_by": attempt.approved_by,
        "precheck_result": attempt.precheck_result,
        "execution_result": attempt.execution_result,
        "postcheck_result": attempt.postcheck_result,
        "failure_reason": attempt.failure_reason,
        "request_id": attempt.request_id,
        "idempotency_key": attempt.idempotency_key,
        "output_summary": attempt.output_summary,
        "verification_result": attempt.verification_result,
        "created_at": attempt.created_at,
    }


def recovery_orchestration_dict(
    orchestration: RecoveryOrchestration, *, include_attempts: bool = True
) -> dict[str, Any]:
    result = {
        "id": orchestration.id,
        "incident_id": orchestration.incident_id,
        "diagnostic_run_id": orchestration.diagnostic_run_id,
        "policy_id": orchestration.policy_id,
        "current_state": orchestration.current_state.value,
        "trigger_type": orchestration.trigger_type.value,
        "eligibility_result": orchestration.eligibility_result,
        "eligibility_reason": orchestration.eligibility_reason,
        "retry_count": orchestration.retry_count,
        "max_retries": orchestration.max_retries,
        "next_retry_at": orchestration.next_retry_at,
        "cooldown_until": orchestration.cooldown_until,
        "lock_key": orchestration.lock_key,
        "circuit_state": orchestration.circuit_state.value,
        "started_at": orchestration.started_at,
        "completed_at": orchestration.completed_at,
        "last_attempt_at": orchestration.last_attempt_at,
        "escalation_required": orchestration.escalation_required,
        "escalation_reason": orchestration.escalation_reason,
        "created_at": orchestration.created_at,
        "updated_at": orchestration.updated_at,
    }
    if include_attempts:
        result["recovery_attempts"] = [
            recovery_attempt_dict(attempt) for attempt in orchestration.recovery_attempts
        ]
    return result


def notification_dict(notification: Notification) -> dict[str, Any]:
    return {
        "id": notification.id,
        "incident_id": notification.incident_id,
        "recovery_orchestration_id": notification.recovery_orchestration_id,
        "channel": notification.channel.value,
        "event_type": notification.event_type,
        "recipient": notification.recipient,
        "subject": notification.subject,
        "message": notification.message,
        "delivery_status": notification.delivery_status.value,
        "attempts": notification.attempts,
        "sent_at": notification.sent_at,
        "failure_reason": notification.failure_reason,
        "created_at": notification.created_at,
    }


def diagnostic_check_dict(check: DiagnosticCheck) -> dict[str, Any]:
    return {
        "id": check.id,
        "diagnostic_run_id": check.diagnostic_run_id,
        "check_name": check.check_name,
        "check_category": check.check_category.value,
        "status": check.status.value,
        "started_at": check.started_at,
        "completed_at": check.completed_at,
        "duration_ms": check.duration_ms,
        "summary": check.summary,
        "details_json": check.details_json,
        "created_at": check.created_at,
    }


def diagnostic_run_dict(
    run: DiagnosticRun, *, include_checks: bool = True
) -> dict[str, Any]:
    result = {
        "id": run.id,
        "incident_id": run.incident_id,
        "diagnostic_level": run.diagnostic_level.value,
        "trigger_type": run.trigger_type.value,
        "status": run.status.value,
        "started_at": run.started_at,
        "completed_at": run.completed_at,
        "duration_ms": run.duration_ms,
        "probable_cause": run.probable_cause,
        "confidence": run.confidence.value if run.confidence else None,
        "summary": run.summary,
        "evidence_json": run.evidence_json,
        "recommendations_json": run.recommendations_json,
        "created_at": run.created_at,
    }
    if include_checks:
        result["checks"] = [diagnostic_check_dict(check) for check in run.checks]
    return result


def recovery_policy_dict(policy: RecoveryPolicy) -> dict[str, Any]:
    return {
        "id": policy.id,
        "name": policy.name,
        "description": policy.description,
        "incident_category": policy.incident_category,
        "probable_cause": policy.probable_cause,
        "action_type": policy.action_type.value,
        "enabled": policy.enabled,
        "risk_level": policy.risk_level.value,
        "requires_manual_approval": policy.requires_manual_approval,
        "verification_profile": policy.verification_profile,
        "created_at": policy.created_at,
        "updated_at": policy.updated_at,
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
            "recovery_orchestrations": [
                recovery_orchestration_dict(item, include_attempts=False)
                for item in incident.recovery_orchestrations
            ],
            "notifications": [notification_dict(item) for item in incident.notifications],
            "diagnostic_runs": [
                diagnostic_run_dict(run) for run in incident.diagnostic_runs
            ],
        }
    )
    return result
