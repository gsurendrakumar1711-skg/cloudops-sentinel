import logging
import time
from time import perf_counter
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.request_context import get_request_id
from app.db.session import SessionLocal
from app.diagnostics.engine import run_diagnostics
from app.models.entities import (
    DiagnosticRun,
    Incident,
    Notification,
    RecoveryAttempt,
    RecoveryOrchestration,
    RecoveryPolicy,
)
from app.models.enums import (
    ActorType,
    DiagnosticLevel,
    DiagnosticTriggerType,
    IncidentSeverity,
    NotificationChannel,
    OrchestrationState,
    OrchestrationTriggerType,
    RecoveryActionType,
    RecoveryStatus,
)
from app.notifications.service import emit_notifications
from app.observability.metrics import (
    RECOVERY_ATTEMPTS,
    RECOVERY_EXECUTION_DURATION,
    RECOVERY_ORCHESTRATIONS,
    RECOVERY_RETRIES,
)
from app.orchestration.circuit_breaker import (
    record_recovery_failure,
    record_recovery_success,
    refresh_circuit,
)
from app.orchestration.cooldown import start_cooldown
from app.orchestration.eligibility import EligibilityResult, evaluate_eligibility
from app.orchestration.escalation import escalate_orchestration
from app.orchestration.locks import acquire_recovery_lock, release_recovery_lock
from app.orchestration.maintenance import refresh_maintenance
from app.orchestration.retries import retry_is_due, schedule_retry
from app.orchestration.state import get_service_state, lock_key, utc_now
from app.policies.alerts import is_recovery_system_alert
from app.recovery.agent_client import (
    RecoveryAgentUnavailable,
    get_booking_container_evidence,
    restart_booking_service,
)
from app.recovery.policies import recommend_policy
from app.recovery.service import latest_usable_diagnostic
from app.recovery.verification import verify_profile
from app.reliability.service import update_reliability_measurement
from app.services.audit import record_audit
from app.services.lifecycle import apply_recovery_mitigation, apply_verified_recovery

logger = logging.getLogger(__name__)

ACTIVE_ORCHESTRATION_STATES = frozenset(
    {
        OrchestrationState.pending,
        OrchestrationState.evaluating,
        OrchestrationState.eligible,
        OrchestrationState.waiting_for_lock,
        OrchestrationState.executing,
        OrchestrationState.verifying,
    }
)


class OrchestrationConflict(Exception):
    pass


class OrchestrationValidationError(Exception):
    pass


def _latest_policy(
    db: Session, incident: Incident, diagnostic_run: DiagnosticRun | None
) -> RecoveryPolicy | None:
    if diagnostic_run is None:
        return None
    return recommend_policy(db, incident, diagnostic_run)


def _existing_idempotent_orchestration(
    db: Session, incident_id: int
) -> RecoveryOrchestration | None:
    return db.scalar(
        select(RecoveryOrchestration)
        .where(
            RecoveryOrchestration.incident_id == incident_id,
            RecoveryOrchestration.current_state.in_(
                tuple(ACTIVE_ORCHESTRATION_STATES) + (OrchestrationState.succeeded,)
            ),
        )
        .order_by(RecoveryOrchestration.created_at.desc(), RecoveryOrchestration.id.desc())
        .limit(1)
    )


def start_orchestration(
    db: Session,
    *,
    incident: Incident,
    actor: str,
    trigger_type: OrchestrationTriggerType,
    settings: Settings,
) -> RecoveryOrchestration:
    existing = _existing_idempotent_orchestration(db, incident.id)
    if existing is not None:
        if not (
            trigger_type == OrchestrationTriggerType.alert
            and existing.trigger_type == OrchestrationTriggerType.alert
            and existing.current_state == OrchestrationState.pending
        ):
            raise OrchestrationConflict(
                f"Orchestration {existing.id} already covers this incident"
            )
        diagnostic_run = latest_usable_diagnostic(db, incident.id)
        existing.diagnostic_run = diagnostic_run
        existing.policy = _latest_policy(db, incident, diagnostic_run)
        existing.updated_at = utc_now()
        record_audit(
            db,
            incident=incident,
            actor_type=ActorType.system,
            actor=actor,
            action="recovery_orchestration_resumed",
            resource_type="recovery_orchestration",
            resource_id=str(existing.id),
            previous_state=OrchestrationState.pending.value,
            new_state=OrchestrationState.evaluating.value,
            details={"resumed_from_durable_alert_queue": True},
        )
        db.commit()
        return _evaluate_and_execute(
            db,
            orchestration=existing,
            actor=actor,
            settings=settings,
            is_retry=False,
        )
    diagnostic_run = latest_usable_diagnostic(db, incident.id)
    policy = _latest_policy(db, incident, diagnostic_run)
    orchestration = RecoveryOrchestration(
        incident=incident,
        diagnostic_run=diagnostic_run,
        policy=policy,
        current_state=OrchestrationState.pending,
        trigger_type=trigger_type,
        retry_count=0,
        max_retries=settings.recovery_max_retries,
        lock_key=lock_key(incident.service.name, incident.environment),
    )
    db.add(orchestration)
    db.flush()
    record_audit(
        db,
        incident=incident,
        actor_type=(
            ActorType.user
            if trigger_type == OrchestrationTriggerType.manual
            else ActorType.system
        ),
        actor=actor,
        action="recovery_orchestration_created",
        resource_type="recovery_orchestration",
        resource_id=str(orchestration.id),
        new_state=OrchestrationState.pending.value,
        details={"trigger_type": trigger_type.value},
    )
    db.commit()
    return _evaluate_and_execute(
        db,
        orchestration=orchestration,
        actor=actor,
        settings=settings,
        is_retry=False,
    )


def _escalation_reason(
    eligibility: EligibilityResult,
    incident: Incident,
    diagnostic_run: DiagnosticRun | None,
) -> str | None:
    blockers = set(eligibility.blocking_conditions)
    if "DATABASE_DEPENDENCY_FAILURE" in blockers:
        return "database_dependency_failure"
    if "REPEATED_FAILURE_PATTERN" in blockers:
        return "repeated_failure_pattern"
    if "RECOVERY_AGENT_UNAVAILABLE" in blockers:
        return "recovery_agent_unavailable"
    if "CIRCUIT_OPEN" in blockers:
        return "circuit_open"
    if "RETRIES_EXHAUSTED" in blockers:
        return "retries_exhausted"
    if "MAINTENANCE_MODE" in blockers and incident.severity == IncidentSeverity.critical:
        return "maintenance_blocks_critical"
    if (
        incident.severity == IncidentSeverity.critical
        and diagnostic_run is not None
        and diagnostic_run.probable_cause == "undetermined"
    ):
        return "critical_cause_undetermined"
    return None


def _agent_precheck(
    settings: Settings,
    request_id: str,
    policy: RecoveryPolicy | None,
) -> tuple[bool, dict[str, object]]:
    if policy is None or policy.action_type != RecoveryActionType.restart_booking_service:
        return True, {}
    try:
        return True, get_booking_container_evidence(settings, request_id)
    except RecoveryAgentUnavailable as exc:
        return False, {"error_type": type(exc).__name__}


def _evaluate_and_execute(
    db: Session,
    *,
    orchestration: RecoveryOrchestration,
    actor: str,
    settings: Settings,
    is_retry: bool,
) -> RecoveryOrchestration:
    incident = orchestration.incident
    service_name = incident.service.name
    environment = incident.environment
    request_id = get_request_id() or f"orchestration-{uuid4().hex}"
    owner = f"orchestration-{orchestration.id}"
    lock_acquired = False
    attempt: RecoveryAttempt | None = None
    started = perf_counter()

    orchestration.current_state = OrchestrationState.evaluating
    orchestration.completed_at = None
    orchestration.updated_at = utc_now()
    state = get_service_state(db, service_name, environment, for_update=True)
    refresh_maintenance(state)
    refresh_circuit(state)
    agent_ready, precheck = _agent_precheck(settings, request_id, orchestration.policy)
    eligibility = evaluate_eligibility(
        incident=incident,
        diagnostic_run=orchestration.diagnostic_run,
        policy=orchestration.policy,
        service_state=state,
        settings=settings,
        trigger_type=orchestration.trigger_type,
        orchestration=orchestration,
        recovery_agent_ready=agent_ready,
        idempotency_permitted=True,
    )
    orchestration.eligibility_result = eligibility.eligible
    orchestration.eligibility_reason = eligibility.reason_code
    orchestration.circuit_state = state.circuit_state
    orchestration.cooldown_until = state.cooldown_until
    record_audit(
        db,
        incident=incident,
        actor_type=ActorType.user if orchestration.trigger_type == OrchestrationTriggerType.manual else ActorType.system,
        actor=actor,
        action="recovery_eligibility_evaluated",
        resource_type="recovery_orchestration",
        resource_id=str(orchestration.id),
        previous_state=OrchestrationState.evaluating.value,
        new_state=(OrchestrationState.eligible.value if eligibility.eligible else OrchestrationState.blocked.value),
        details=eligibility.as_dict(),
    )
    if not eligibility.eligible:
        orchestration.current_state = (
            OrchestrationState.waiting_for_lock
            if eligibility.reason_code == "LOCK_HELD"
            else OrchestrationState.blocked
        )
        orchestration.completed_at = utc_now()
        reason = _escalation_reason(eligibility, incident, orchestration.diagnostic_run)
        if reason is not None:
            escalate_orchestration(
                db,
                incident=incident,
                orchestration=orchestration,
                reason_code=reason,
                settings=settings,
                actor=actor,
            )
        RECOVERY_ORCHESTRATIONS.labels(
            trigger_type=orchestration.trigger_type.value,
            result=orchestration.current_state.value,
        ).inc()
        db.commit()
        return orchestration

    orchestration.current_state = OrchestrationState.eligible
    lock_result = acquire_recovery_lock(
        db,
        service_name=service_name,
        environment=environment,
        owner=owner,
        ttl_seconds=settings.recovery_lock_ttl_seconds,
    )
    if not lock_result.acquired:
        orchestration.current_state = OrchestrationState.waiting_for_lock
        orchestration.eligibility_result = False
        orchestration.eligibility_reason = "LOCK_HELD"
        orchestration.completed_at = utc_now()
        db.commit()
        return orchestration
    lock_acquired = True
    db.commit()

    try:
        if is_retry:
            orchestration.retry_count += 1
            orchestration.next_retry_at = None
            RECOVERY_RETRIES.labels(result="processed").inc()
        now = utc_now()
        orchestration.current_state = OrchestrationState.executing
        orchestration.started_at = orchestration.started_at or now
        orchestration.last_attempt_at = now
        orchestration.updated_at = now
        apply_recovery_mitigation(
            db,
            incident,
            actor=actor,
            actor_type=(
                ActorType.user
                if orchestration.trigger_type == OrchestrationTriggerType.manual
                else ActorType.system
            ),
        )
        attempt_number = int(
            db.scalar(
                select(func.count(RecoveryAttempt.id)).where(
                    RecoveryAttempt.incident_id == incident.id
                )
            )
            or 0
        ) + 1
        attempt = RecoveryAttempt(
            incident=incident,
            policy=orchestration.policy,
            diagnostic_run=orchestration.diagnostic_run,
            orchestration=orchestration,
            action="Restart the allowlisted booking-service container once.",
            action_type=RecoveryActionType.restart_booking_service,
            attempt_number=attempt_number,
            status=RecoveryStatus.running,
            started_at=now,
            requested_by=actor,
            approved_by=(actor if orchestration.trigger_type == OrchestrationTriggerType.manual else "automatic-policy"),
            precheck_result={"container": precheck},
            execution_result={},
            postcheck_result={},
            request_id=request_id,
            idempotency_key=f"orch-{orchestration.id}-attempt-{orchestration.retry_count}",
        )
        db.add(attempt)
        db.flush()
        emit_notifications(
            db,
            incident=incident,
            orchestration=orchestration,
            event_type="recovery_started",
            settings=settings,
            details={
                "action": RecoveryActionType.restart_booking_service.value,
                "result": "started",
                "attempt_count": attempt_number,
                "probable_cause": orchestration.diagnostic_run.probable_cause if orchestration.diagnostic_run else "unknown",
                "next_action": "Wait for bounded post-recovery verification.",
            },
        )
        record_audit(
            db,
            incident=incident,
            actor_type=ActorType.system,
            actor=actor,
            action="recovery_orchestration_executing",
            resource_type="recovery_orchestration",
            resource_id=str(orchestration.id),
            new_state=OrchestrationState.executing.value,
            details={"attempt_id": attempt.id, "retry_count": orchestration.retry_count},
        )
        db.commit()

        try:
            execution = restart_booking_service(
                settings, request_id, attempt.idempotency_key or ""
            )
        except RecoveryAgentUnavailable as exc:
            return _finish_failure(
                db,
                orchestration=orchestration,
                attempt=attempt,
                settings=settings,
                actor=actor,
                failure_reason="Recovery agent unavailable during execution.",
                failure_code="recovery_agent_unavailable",
                error_type=type(exc).__name__,
                force_escalation=True,
            )

        attempt.execution_result = execution
        if settings.recovery_verification_delay_seconds:
            time.sleep(settings.recovery_verification_delay_seconds)
        orchestration.current_state = OrchestrationState.verifying
        orchestration.updated_at = utc_now()
        db.commit()
        verification = verify_profile(
            db,
            settings,
            orchestration.policy.verification_profile if orchestration.policy else "",
            request_id,
        )
        attempt.postcheck_result = verification
        if not verification.get("passed"):
            return _finish_failure(
                db,
                orchestration=orchestration,
                attempt=attempt,
                settings=settings,
                actor=actor,
                failure_reason="Post-recovery verification failed.",
                failure_code="verification_failed",
            )
        return _finish_success(
            db,
            orchestration=orchestration,
            attempt=attempt,
            settings=settings,
            actor=actor,
        )
    except Exception as exc:
        db.rollback()
        current_orchestration = db.get(RecoveryOrchestration, orchestration.id)
        current_attempt = db.get(RecoveryAttempt, attempt.id) if attempt is not None else None
        if current_orchestration is not None and current_attempt is not None:
            _finish_failure(
                db,
                orchestration=current_orchestration,
                attempt=current_attempt,
                settings=settings,
                actor=actor,
                failure_reason="Recovery execution failed safely.",
                failure_code="execution_exception",
                error_type=type(exc).__name__,
                force_escalation=True,
            )
            return current_orchestration
        raise
    finally:
        if lock_acquired:
            try:
                release_recovery_lock(
                    db,
                    service_name=service_name,
                    environment=environment,
                    owner=owner,
                )
                db.commit()
            except Exception:
                db.rollback()
                logger.exception(
                    "Failed to release recovery lock safely",
                    extra={"orchestration_id": orchestration.id, "service": service_name},
                )
        RECOVERY_EXECUTION_DURATION.labels(
            result=orchestration.current_state.value
        ).observe(perf_counter() - started)


def _finish_success(
    db: Session,
    *,
    orchestration: RecoveryOrchestration,
    attempt: RecoveryAttempt,
    settings: Settings,
    actor: str,
) -> RecoveryOrchestration:
    now = utc_now()
    state = get_service_state(
        db, orchestration.incident.service.name, orchestration.incident.environment, for_update=True
    )
    attempt.status = RecoveryStatus.succeeded
    attempt.completed_at = now
    attempt.output_summary = "Allowlisted restart and all mandatory verification checks succeeded."
    attempt.verification_result = "passed"
    orchestration.current_state = OrchestrationState.succeeded
    orchestration.completed_at = now
    orchestration.next_retry_at = None
    orchestration.updated_at = now
    orchestration.cooldown_until = start_cooldown(
        state, settings.recovery_cooldown_seconds, now=now
    )
    record_recovery_success(state, now=now)
    orchestration.circuit_state = state.circuit_state
    apply_verified_recovery(db, orchestration.incident, actor=actor)
    record_audit(
        db,
        incident=orchestration.incident,
        actor_type=ActorType.system,
        actor=actor,
        action="recovery_orchestration_succeeded",
        resource_type="recovery_orchestration",
        resource_id=str(orchestration.id),
        new_state=OrchestrationState.succeeded.value,
        details={"attempt_id": attempt.id, "cooldown_until": orchestration.cooldown_until.isoformat()},
    )
    db.flush()
    measurement = update_reliability_measurement(
        db,
        incident=orchestration.incident,
        orchestration=orchestration,
        recovered_at=now,
        recovery_success=True,
    )
    details = {
        "action": RecoveryActionType.restart_booking_service.value,
        "result": "succeeded",
        "attempt_count": attempt.attempt_number,
        "probable_cause": orchestration.diagnostic_run.probable_cause if orchestration.diagnostic_run else "unknown",
        "recovery_duration_seconds": measurement.total_recovery_duration_seconds,
        "next_action": "Observe stability, then resolve the incident explicitly.",
    }
    emit_notifications(
        db,
        incident=orchestration.incident,
        orchestration=orchestration,
        event_type="recovery_succeeded",
        settings=settings,
        details=details,
    )
    emit_notifications(
        db,
        incident=orchestration.incident,
        orchestration=orchestration,
        event_type="incident_recovered",
        settings=settings,
        details=details,
    )
    RECOVERY_ATTEMPTS.labels(
        action_type=RecoveryActionType.restart_booking_service.value,
        status=RecoveryStatus.succeeded.value,
    ).inc()
    RECOVERY_ORCHESTRATIONS.labels(
        trigger_type=orchestration.trigger_type.value, result="succeeded"
    ).inc()
    db.commit()
    return orchestration


def _finish_failure(
    db: Session,
    *,
    orchestration: RecoveryOrchestration,
    attempt: RecoveryAttempt,
    settings: Settings,
    actor: str,
    failure_reason: str,
    failure_code: str,
    error_type: str | None = None,
    force_escalation: bool = False,
) -> RecoveryOrchestration:
    now = utc_now()
    state = get_service_state(
        db, orchestration.incident.service.name, orchestration.incident.environment, for_update=True
    )
    attempt.status = RecoveryStatus.failed
    attempt.completed_at = now
    attempt.failure_reason = failure_reason[:1000]
    attempt.output_summary = "Recovery failed; bounded retry or escalation policy applied."
    attempt.verification_result = "failed"
    if error_type:
        attempt.execution_result = {"error_type": error_type[:100]}
    orchestration.current_state = OrchestrationState.failed
    orchestration.completed_at = now
    orchestration.updated_at = now
    orchestration.cooldown_until = start_cooldown(
        state, settings.recovery_cooldown_seconds, now=now
    )
    circuit_opened = record_recovery_failure(
        state,
        threshold=settings.recovery_circuit_failure_threshold,
        reset_seconds=settings.recovery_circuit_reset_seconds,
        now=now,
    )
    orchestration.circuit_state = state.circuit_state
    retry_at = None
    if not force_escalation and not circuit_opened:
        retry_at = schedule_retry(orchestration, state, settings, now=now)
    record_audit(
        db,
        incident=orchestration.incident,
        actor_type=ActorType.system,
        actor=actor,
        action="recovery_orchestration_failed",
        resource_type="recovery_orchestration",
        resource_id=str(orchestration.id),
        new_state=OrchestrationState.failed.value,
        details={
            "attempt_id": attempt.id,
            "failure_code": failure_code,
            "retry_count": orchestration.retry_count,
            "next_retry_at": retry_at.isoformat() if retry_at else None,
            "circuit_opened": circuit_opened,
        },
    )
    db.flush()
    update_reliability_measurement(
        db,
        incident=orchestration.incident,
        orchestration=orchestration,
        recovery_success=False,
    )
    base_details = {
        "action": RecoveryActionType.restart_booking_service.value,
        "result": failure_code,
        "attempt_count": attempt.attempt_number,
        "probable_cause": orchestration.diagnostic_run.probable_cause if orchestration.diagnostic_run else "unknown",
        "next_action": "Wait for the bounded retry or review escalation guidance.",
    }
    emit_notifications(
        db,
        incident=orchestration.incident,
        orchestration=orchestration,
        event_type="recovery_failed",
        settings=settings,
        details=base_details,
    )
    if retry_at is not None:
        emit_notifications(
            db,
            incident=orchestration.incident,
            orchestration=orchestration,
            event_type="retry_scheduled",
            settings=settings,
            details={**base_details, "result": "scheduled", "next_action": f"Process retry after {retry_at.isoformat()}."},
        )
    if circuit_opened:
        emit_notifications(
            db,
            incident=orchestration.incident,
            orchestration=orchestration,
            event_type="circuit_opened",
            settings=settings,
            details={**base_details, "result": "circuit_open", "next_action": "Investigate repeated recovery failures."},
        )
    if force_escalation:
        escalate_orchestration(
            db,
            incident=orchestration.incident,
            orchestration=orchestration,
            reason_code=failure_code,
            settings=settings,
            actor=actor,
            now=now,
        )
    elif circuit_opened:
        escalate_orchestration(
            db,
            incident=orchestration.incident,
            orchestration=orchestration,
            reason_code="circuit_open",
            settings=settings,
            actor=actor,
            now=now,
        )
    elif retry_at is None:
        escalate_orchestration(
            db,
            incident=orchestration.incident,
            orchestration=orchestration,
            reason_code="retries_exhausted",
            settings=settings,
            actor=actor,
            now=now,
        )
    RECOVERY_ATTEMPTS.labels(
        action_type=RecoveryActionType.restart_booking_service.value,
        status=RecoveryStatus.failed.value,
    ).inc()
    RECOVERY_ORCHESTRATIONS.labels(
        trigger_type=orchestration.trigger_type.value,
        result=orchestration.current_state.value,
    ).inc()
    db.commit()
    return orchestration


def process_retry(
    db: Session,
    *,
    orchestration: RecoveryOrchestration,
    settings: Settings,
    actor: str,
) -> RecoveryOrchestration:
    if orchestration.current_state not in {
        OrchestrationState.failed,
        OrchestrationState.blocked,
        OrchestrationState.waiting_for_lock,
    }:
        raise OrchestrationConflict("Only a failed or waiting orchestration can process a retry")
    if orchestration.retry_count >= orchestration.max_retries:
        raise OrchestrationConflict("Recovery retries are exhausted")
    if not retry_is_due(orchestration):
        raise OrchestrationConflict("The persisted retry is not due")
    return _evaluate_and_execute(
        db,
        orchestration=orchestration,
        actor=actor,
        settings=settings,
        is_retry=True,
    )


def process_automatic_incident(incident_id: int, settings: Settings) -> None:
    with SessionLocal() as db:
        incident = db.get(Incident, incident_id)
        if incident is None:
            return
        existing_notice = db.scalar(
            select(Notification.id).where(
                Notification.incident_id == incident_id,
                Notification.event_type == "incident_created",
                Notification.channel == NotificationChannel.log,
            )
        )
        if settings.notifications_enabled and existing_notice is None:
            emit_notifications(
                db,
                incident=incident,
                event_type="incident_created",
                settings=settings,
                details={
                    "action": "triage",
                    "result": "created",
                    "next_action": "Review severity and begin deterministic diagnostics.",
                },
            )
            db.commit()
        if is_recovery_system_alert(incident.alert_name):
            return
        if not (
            settings.auto_recovery_enabled
            and settings.booking_service_auto_recovery_enabled
        ):
            return
        if (
            incident.alert_name != "BookingServiceDown"
            or incident.severity != IncidentSeverity.critical
            or incident.service.name != "booking-service"
        ):
            return
        try:
            run_diagnostics(
                db,
                incident,
                level=DiagnosticLevel.combined,
                actor="automatic-recovery",
                settings=settings,
                trigger_type=DiagnosticTriggerType.system,
            )
            incident = db.get(Incident, incident_id)
            if incident is not None:
                start_orchestration(
                    db,
                    incident=incident,
                    actor="automatic-recovery",
                    trigger_type=OrchestrationTriggerType.alert,
                    settings=settings,
                )
        except OrchestrationConflict:
            db.rollback()
        except Exception:
            db.rollback()
            logger.exception(
                "Automatic recovery processing failed safely",
                extra={"incident_id": incident_id},
            )
