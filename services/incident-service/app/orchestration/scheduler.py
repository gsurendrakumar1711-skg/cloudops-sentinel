from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models.entities import RecoveryOrchestration
from app.models.enums import OrchestrationState
from app.orchestration.escalation import escalate_orchestration
from app.orchestration.state import utc_now


def process_persisted_retry(
    db: Session,
    orchestration: RecoveryOrchestration,
    *,
    settings: Settings,
    actor: str,
) -> RecoveryOrchestration:
    from app.orchestration.engine import process_retry

    return process_retry(db, orchestration=orchestration, settings=settings, actor=actor)


def escalate_stuck_orchestrations(
    db: Session, *, settings: Settings
) -> list[RecoveryOrchestration]:
    cutoff = utc_now() - timedelta(
        seconds=settings.recovery_orchestration_timeout_seconds
    )
    stuck = list(
        db.scalars(
            select(RecoveryOrchestration).where(
                RecoveryOrchestration.current_state.in_(
                    (
                        OrchestrationState.pending,
                        OrchestrationState.evaluating,
                        OrchestrationState.waiting_for_lock,
                        OrchestrationState.executing,
                        OrchestrationState.verifying,
                    )
                ),
                RecoveryOrchestration.updated_at <= cutoff,
            )
        ).all()
    )
    for orchestration in stuck:
        escalate_orchestration(
            db,
            incident=orchestration.incident,
            orchestration=orchestration,
            reason_code="orchestration_timeout",
            settings=settings,
        )
    if stuck:
        db.commit()
    return stuck
