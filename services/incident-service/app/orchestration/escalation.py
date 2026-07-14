from contextlib import suppress
from datetime import datetime

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models.entities import Incident, RecoveryOrchestration
from app.models.enums import ActorType, IncidentStatus, OrchestrationState
from app.notifications.service import emit_notifications
from app.observability.metrics import RECOVERY_ESCALATIONS
from app.orchestration.state import utc_now
from app.services.audit import record_audit
from app.services.lifecycle import InvalidTransitionError, transition_incident

CONTROLLED_ESCALATION_REASONS = frozenset(
    {
        "retries_exhausted",
        "circuit_open",
        "verification_failed",
        "recovery_agent_unavailable",
        "repeated_failure_pattern",
        "database_dependency_failure",
        "critical_cause_undetermined",
        "maintenance_blocks_critical",
        "orchestration_timeout",
        "execution_exception",
    }
)


def escalate_orchestration(
    db: Session,
    *,
    incident: Incident,
    orchestration: RecoveryOrchestration,
    reason_code: str,
    settings: Settings,
    actor: str = "recovery-orchestrator",
    now: datetime | None = None,
) -> RecoveryOrchestration:
    current = now or utc_now()
    reason = (
        reason_code
        if reason_code in CONTROLLED_ESCALATION_REASONS
        else "execution_exception"
    )
    orchestration.escalation_required = True
    orchestration.escalation_reason = reason
    orchestration.current_state = OrchestrationState.escalated
    orchestration.completed_at = current
    orchestration.next_retry_at = None
    orchestration.updated_at = current
    if incident.status not in {
        IncidentStatus.escalated,
        IncidentStatus.recovered,
        IncidentStatus.resolved,
        IncidentStatus.suppressed,
    }:
        with suppress(InvalidTransitionError):
            transition_incident(
                db,
                incident,
                IncidentStatus.escalated,
                actor=actor,
                actor_type=ActorType.system,
                details={"recovery_escalation_reason": reason},
            )
    record_audit(
        db,
        incident=incident,
        actor_type=ActorType.system,
        actor=actor,
        action="recovery_orchestration_escalated",
        resource_type="recovery_orchestration",
        resource_id=str(orchestration.id),
        new_state=OrchestrationState.escalated.value,
        details={
            "reason": reason,
            "recommended_human_action": "Review the incident timeline and matching recovery runbook.",
        },
    )
    RECOVERY_ESCALATIONS.labels(reason=reason).inc()
    emit_notifications(
        db,
        incident=incident,
        orchestration=orchestration,
        event_type="incident_escalated",
        settings=settings,
        details={
            "action": "escalate",
            "result": reason,
            "attempt_count": orchestration.retry_count + 1,
            "probable_cause": orchestration.diagnostic_run.probable_cause if orchestration.diagnostic_run else "unknown",
            "next_action": "Review the incident timeline and matching recovery runbook.",
        },
    )
    db.flush()
    return orchestration
