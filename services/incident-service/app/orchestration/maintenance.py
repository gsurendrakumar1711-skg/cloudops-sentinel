from datetime import datetime

from sqlalchemy.orm import Session

from app.models.entities import Incident, ServiceRecoveryState
from app.models.enums import ActorType
from app.orchestration.state import as_utc, sync_state_metrics, utc_now
from app.services.audit import record_audit


def refresh_maintenance(
    state: ServiceRecoveryState, *, now: datetime | None = None
) -> bool:
    current = now or utc_now()
    if (
        state.maintenance_mode
        and as_utc(state.maintenance_ends_at) is not None
        and as_utc(state.maintenance_ends_at) <= current
    ):
        state.maintenance_mode = False
        state.maintenance_reason = None
        state.maintenance_started_at = None
        state.maintenance_ends_at = None
        state.updated_at = current
        sync_state_metrics(state, now=current)
        return True
    sync_state_metrics(state, now=current)
    return False


def set_maintenance(
    db: Session,
    state: ServiceRecoveryState,
    *,
    enabled: bool,
    actor: str,
    reason: str,
    ends_at: datetime | None,
    incident: Incident | None = None,
    now: datetime | None = None,
) -> ServiceRecoveryState:
    current = now or utc_now()
    previous = state.maintenance_mode
    state.maintenance_mode = enabled
    state.maintenance_reason = reason[:1000] if enabled else None
    state.maintenance_started_at = current if enabled else None
    state.maintenance_ends_at = ends_at if enabled else None
    state.updated_at = current
    record_audit(
        db,
        incident=incident,
        actor_type=ActorType.user,
        actor=actor,
        action="recovery_maintenance_changed",
        resource_type="service_recovery_state",
        resource_id=str(state.id),
        previous_state=str(previous).lower(),
        new_state=str(enabled).lower(),
        details={"service": state.service_name, "reason": reason[:1000], "ends_at": ends_at.isoformat() if ends_at else None},
    )
    sync_state_metrics(state, now=current)
    db.flush()
    return state

