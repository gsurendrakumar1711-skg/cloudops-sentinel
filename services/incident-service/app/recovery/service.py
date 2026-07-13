import logging
import time
from datetime import UTC, datetime
from time import perf_counter
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.request_context import get_request_id
from app.models.entities import (
    DiagnosticRun,
    Incident,
    RecoveryAttempt,
    RecoveryPolicy,
)
from app.models.enums import (
    ActorType,
    DiagnosticRunStatus,
    IncidentStatus,
    RecoveryActionType,
    RecoveryStatus,
)
from app.observability.metrics import RECOVERY_ATTEMPTS, RECOVERY_DURATION
from app.recovery.agent_client import (
    RecoveryAgentUnavailable,
    get_booking_container_evidence,
    restart_booking_service,
)
from app.recovery.verification import verify_profile
from app.services.audit import record_audit
from app.services.lifecycle import InvalidTransitionError, apply_verified_recovery

logger = logging.getLogger(__name__)


class RecoveryValidationError(Exception):
    pass


class RecoveryConflict(Exception):
    pass


class RecoveryApprovalRequired(Exception):
    pass


def latest_usable_diagnostic(db: Session, incident_id: int) -> DiagnosticRun | None:
    return db.scalar(
        select(DiagnosticRun)
        .where(
            DiagnosticRun.incident_id == incident_id,
            DiagnosticRun.status.in_(
                (DiagnosticRunStatus.completed, DiagnosticRunStatus.partial)
            ),
        )
        .order_by(DiagnosticRun.created_at.desc(), DiagnosticRun.id.desc())
        .limit(1)
    )


def _policy_matches(
    policy: RecoveryPolicy, incident: Incident, diagnostic_run: DiagnosticRun
) -> bool:
    return (
        policy.probable_cause == diagnostic_run.probable_cause
        and policy.incident_category in {incident.category, "any"}
    )


def _audit_attempt(
    db: Session,
    attempt: RecoveryAttempt,
    actor: str,
    action: str,
    *,
    details: dict[str, object],
) -> None:
    record_audit(
        db,
        incident=attempt.incident,
        actor_type=ActorType.user,
        actor=actor,
        action=action,
        resource_type="recovery_attempt",
        resource_id=str(attempt.id),
        details=details,
    )


def execute_manual_recovery(
    db: Session,
    *,
    incident: Incident,
    policy: RecoveryPolicy,
    actor: str,
    approval_confirmed: bool,
    idempotency_key: str,
    settings: Settings,
) -> RecoveryAttempt:
    if db.scalar(
        select(RecoveryAttempt.id).where(
            RecoveryAttempt.idempotency_key == idempotency_key
        )
    ) is not None:
        raise RecoveryConflict("The idempotency key has already been used")
    if incident.status in {
        IncidentStatus.resolved,
        IncidentStatus.recovered,
        IncidentStatus.suppressed,
        IncidentStatus.escalated,
    }:
        raise RecoveryConflict(
            f"Incident in {incident.status.value} cannot start a recovery attempt"
        )
    if not policy.enabled:
        raise RecoveryValidationError("Recovery policy is disabled")
    diagnostic_run = latest_usable_diagnostic(db, incident.id)
    if diagnostic_run is None:
        raise RecoveryConflict("A completed diagnostic run is required")
    if not _policy_matches(policy, incident, diagnostic_run):
        raise RecoveryValidationError(
            "Recovery policy does not match the incident probable cause and category"
        )
    if policy.requires_manual_approval and not approval_confirmed:
        raise RecoveryApprovalRequired("Manual approval is required for this policy")

    request_id = get_request_id() or str(uuid4())
    attempt_number = (
        db.scalar(
            select(func.max(RecoveryAttempt.attempt_number)).where(
                RecoveryAttempt.incident_id == incident.id
            )
        )
        or 0
    ) + 1
    attempt = RecoveryAttempt(
        incident=incident,
        policy=policy,
        diagnostic_run=diagnostic_run,
        action=policy.action_type.value,
        action_type=policy.action_type,
        attempt_number=attempt_number,
        status=RecoveryStatus.pending,
        requested_by=actor,
        approved_by=actor if approval_confirmed else None,
        request_id=request_id,
        idempotency_key=idempotency_key,
        precheck_result={"diagnostic_run_id": diagnostic_run.id},
        execution_result={},
        postcheck_result={},
    )
    db.add(attempt)
    db.flush()
    _audit_attempt(
        db,
        attempt,
        actor,
        "recovery_attempt_requested",
        details={
            "policy_id": policy.id,
            "action_type": policy.action_type.value,
            "approval_confirmed": approval_confirmed,
        },
    )

    if policy.action_type != RecoveryActionType.restart_booking_service:
        attempt.status = RecoveryStatus.skipped
        attempt.completed_at = datetime.now(UTC)
        attempt.execution_result = {
            "executed": False,
            "reason": "Policy action does not execute a restart.",
        }
        attempt.output_summary = (
            f"Policy selected {policy.action_type.value}; no container restart was executed."
        )
        _audit_attempt(
            db,
            attempt,
            actor,
            "recovery_attempt_skipped",
            details={"action_type": policy.action_type.value},
        )
        RECOVERY_ATTEMPTS.labels(
            action_type=policy.action_type.value, status=RecoveryStatus.skipped.value
        ).inc()
        db.commit()
        return attempt

    started = perf_counter()
    attempt.status = RecoveryStatus.running
    attempt.started_at = datetime.now(UTC)
    db.commit()
    try:
        attempt.precheck_result = {
            "diagnostic_run_id": diagnostic_run.id,
            "container": get_booking_container_evidence(settings, request_id),
        }
        attempt.execution_result = restart_booking_service(
            settings, request_id, idempotency_key
        )
        if settings.recovery_verification_delay_seconds:
            time.sleep(settings.recovery_verification_delay_seconds)
        attempt.postcheck_result = verify_profile(
            db, settings, policy.verification_profile, request_id
        )
        attempt.completed_at = datetime.now(UTC)
        if bool(attempt.postcheck_result.get("passed")):
            attempt.status = RecoveryStatus.succeeded
            attempt.output_summary = "Allowlisted restart and post-recovery verification succeeded."
            attempt.verification_result = "All mandatory verification checks passed."
            try:
                apply_verified_recovery(db, incident, actor=actor)
            except InvalidTransitionError as exc:
                raise RecoveryConflict(str(exc)) from exc
            audit_action = "recovery_attempt_succeeded"
        else:
            attempt.status = RecoveryStatus.failed
            attempt.failure_reason = "Post-recovery verification failed."
            attempt.output_summary = "Restart completed but verification failed; escalation recommended."
            attempt.verification_result = "One or more mandatory verification checks failed."
            audit_action = "recovery_attempt_failed"
        _audit_attempt(
            db,
            attempt,
            actor,
            audit_action,
            details={
                "action_type": policy.action_type.value,
                "status": attempt.status.value,
                "verification_passed": bool(
                    attempt.postcheck_result.get("passed")
                ),
            },
        )
        RECOVERY_ATTEMPTS.labels(
            action_type=policy.action_type.value, status=attempt.status.value
        ).inc()
        db.commit()
        logger.info(
            "Manual recovery attempt completed",
            extra={
                "incident_id": incident.id,
                "incident_number": incident.incident_number,
                "recovery_attempt_id": attempt.id,
                "action_type": policy.action_type.value,
                "status": attempt.status.value,
                "duration_ms": round((perf_counter() - started) * 1000),
            },
        )
        return attempt
    except RecoveryAgentUnavailable as exc:
        db.rollback()
        failed = db.get(RecoveryAttempt, attempt.id)
        if failed is not None:
            failed.status = RecoveryStatus.failed
            failed.completed_at = datetime.now(UTC)
            failed.failure_reason = "Recovery agent unavailable."
            failed.execution_result = {"error_type": type(exc).__name__}
            _audit_attempt(
                db,
                failed,
                actor,
                "recovery_attempt_failed",
                details={"reason": "recovery_agent_unavailable"},
            )
            RECOVERY_ATTEMPTS.labels(
                action_type=policy.action_type.value,
                status=RecoveryStatus.failed.value,
            ).inc()
            db.commit()
        raise
    finally:
        RECOVERY_DURATION.labels(action_type=policy.action_type.value).observe(
            perf_counter() - started
        )
