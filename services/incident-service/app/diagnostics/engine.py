import logging
from datetime import UTC, datetime
from time import perf_counter

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.diagnostics.classifiers import classify_probable_cause
from app.diagnostics.evidence import sanitize_evidence
from app.diagnostics.models import CheckContext, CheckResult
from app.diagnostics.registry import diagnostic_checks
from app.models.entities import DiagnosticCheck, DiagnosticRun, Incident
from app.models.enums import (
    ActorType,
    DiagnosticCheckCategory,
    DiagnosticCheckStatus,
    DiagnosticLevel,
    DiagnosticRunStatus,
    DiagnosticTriggerType,
)
from app.observability.metrics import (
    DIAGNOSTIC_CHECKS,
    DIAGNOSTIC_RUNS,
    PROBABLE_CAUSES,
)
from app.services.audit import record_audit

logger = logging.getLogger(__name__)


class DiagnosticRunConflict(Exception):
    pass


def _execute_check(function: object, context: CheckContext) -> tuple[CheckResult, int, datetime, datetime]:
    started_at = datetime.now(UTC)
    started = perf_counter()
    try:
        result = function(context)  # type: ignore[operator]
        result.summary = result.summary[:1000]
        result.details = sanitize_evidence(result.details)
    except Exception as exc:
        result = CheckResult(
            getattr(function, "__name__", "unknown_check")[:100],
            DiagnosticCheckCategory.application,
            DiagnosticCheckStatus.error,
            "Diagnostic check failed safely.",
            {"error_type": type(exc).__name__},
        )
    completed_at = datetime.now(UTC)
    duration_ms = max(0, round((perf_counter() - started) * 1000))
    return result, duration_ms, started_at, completed_at


def run_diagnostics(
    db: Session,
    incident: Incident,
    *,
    level: DiagnosticLevel,
    actor: str,
    settings: Settings,
    trigger_type: DiagnosticTriggerType = DiagnosticTriggerType.api,
) -> DiagnosticRun:
    locked_incident = db.scalar(
        select(Incident).where(Incident.id == incident.id).with_for_update()
    )
    if locked_incident is None:
        raise LookupError("Incident not found")
    active = db.scalar(
        select(DiagnosticRun).where(
            DiagnosticRun.incident_id == incident.id,
            DiagnosticRun.status.in_(
                (DiagnosticRunStatus.pending, DiagnosticRunStatus.running)
            ),
        )
    )
    if active is not None:
        raise DiagnosticRunConflict("A diagnostic run is already active for this incident")

    run = DiagnosticRun(
        incident=locked_incident,
        diagnostic_level=level,
        trigger_type=trigger_type,
        status=DiagnosticRunStatus.running,
        started_at=datetime.now(UTC),
        evidence_json={},
        recommendations_json=[],
    )
    db.add(run)
    db.flush()
    record_audit(
        db,
        incident=locked_incident,
        actor_type=ActorType.user,
        actor=actor,
        action="diagnostic_run_started",
        resource_type="diagnostic_run",
        resource_id=str(run.id),
        details={"level": level.value},
    )
    db.commit()

    started = perf_counter()
    results: dict[str, CheckResult] = {}
    context = CheckContext(db=db, incident=locked_incident, settings=settings)
    try:
        for function in diagnostic_checks():
            result, duration_ms, check_started, check_completed = _execute_check(
                function, context
            )
            results[result.name] = result
            db.add(
                DiagnosticCheck(
                    diagnostic_run=run,
                    check_name=result.name[:100],
                    check_category=result.category,
                    status=result.status,
                    started_at=check_started,
                    completed_at=check_completed,
                    duration_ms=duration_ms,
                    summary=result.summary,
                    details_json=result.details,
                )
            )
            DIAGNOSTIC_CHECKS.labels(
                category=result.category.value, status=result.status.value
            ).inc()

        classification = classify_probable_cause(locked_incident, results)
        run.probable_cause = classification.probable_cause
        run.confidence = classification.confidence
        run.summary = classification.summary[:1000]
        run.evidence_json = {
            name: {
                "status": result.status.value,
                "category": result.category.value,
                "summary": result.summary,
                "details": result.details,
            }
            for name, result in results.items()
        }
        run.recommendations_json = classification.recommendations
        error_count = sum(
            result.status == DiagnosticCheckStatus.error for result in results.values()
        )
        run.status = (
            DiagnosticRunStatus.partial if error_count else DiagnosticRunStatus.completed
        )
        run.completed_at = datetime.now(UTC)
        run.duration_ms = max(0, round((perf_counter() - started) * 1000))
        record_audit(
            db,
            incident=locked_incident,
            actor_type=ActorType.user,
            actor=actor,
            action="diagnostic_run_completed",
            resource_type="diagnostic_run",
            resource_id=str(run.id),
            details={
                "status": run.status.value,
                "probable_cause": run.probable_cause,
                "confidence": run.confidence.value,
                "check_count": len(results),
            },
        )
        DIAGNOSTIC_RUNS.labels(level=level.value, status=run.status.value).inc()
        PROBABLE_CAUSES.labels(
            probable_cause=classification.probable_cause,
            confidence=classification.confidence.value,
        ).inc()
        db.commit()
        logger.info(
            "Diagnostic run completed",
            extra={
                "incident_id": locked_incident.id,
                "incident_number": locked_incident.incident_number,
                "diagnostic_run_id": run.id,
                "status": run.status.value,
                "probable_cause": run.probable_cause,
                "confidence": run.confidence.value,
                "duration_ms": run.duration_ms,
            },
        )
        return run
    except Exception:
        db.rollback()
        failed_run = db.get(DiagnosticRun, run.id)
        if failed_run is not None:
            failed_run.status = DiagnosticRunStatus.failed
            failed_run.completed_at = datetime.now(UTC)
            failed_run.duration_ms = max(0, round((perf_counter() - started) * 1000))
            failed_run.summary = "Diagnostic run failed safely."
            DIAGNOSTIC_RUNS.labels(level=level.value, status="failed").inc()
            db.commit()
        raise
