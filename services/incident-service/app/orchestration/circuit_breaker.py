from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app.models.entities import Incident, ServiceRecoveryState
from app.models.enums import ActorType, CircuitState
from app.orchestration.state import as_utc, sync_state_metrics, utc_now
from app.services.audit import record_audit


def refresh_circuit(
    state: ServiceRecoveryState, *, now: datetime | None = None
) -> CircuitState:
    current = now or utc_now()
    if (
        state.circuit_state == CircuitState.open
        and as_utc(state.circuit_reset_at) is not None
        and as_utc(state.circuit_reset_at) <= current
    ):
        state.circuit_state = CircuitState.half_open
        state.updated_at = current
    sync_state_metrics(state, now=current)
    return state.circuit_state


def record_recovery_failure(
    state: ServiceRecoveryState,
    *,
    threshold: int,
    reset_seconds: int,
    now: datetime | None = None,
) -> bool:
    current = now or utc_now()
    was_half_open = state.circuit_state == CircuitState.half_open
    state.consecutive_failures += 1
    state.failed_recoveries += 1
    opened = was_half_open or state.consecutive_failures >= threshold
    if opened:
        state.circuit_state = CircuitState.open
        state.circuit_opened_at = current
        state.circuit_reset_at = current + timedelta(seconds=reset_seconds)
    state.updated_at = current
    sync_state_metrics(state, now=current)
    return opened


def record_recovery_success(
    state: ServiceRecoveryState, *, now: datetime | None = None
) -> None:
    current = now or utc_now()
    state.consecutive_failures = 0
    state.successful_recoveries += 1
    state.circuit_state = CircuitState.closed
    state.circuit_opened_at = None
    state.circuit_reset_at = None
    state.updated_at = current
    sync_state_metrics(state, now=current)


def reset_circuit(
    db: Session,
    state: ServiceRecoveryState,
    *,
    actor: str,
    reason: str,
    incident: Incident | None = None,
    now: datetime | None = None,
) -> ServiceRecoveryState:
    current = now or utc_now()
    previous = state.circuit_state
    state.circuit_state = CircuitState.closed
    state.consecutive_failures = 0
    state.circuit_opened_at = None
    state.circuit_reset_at = None
    state.updated_at = current
    record_audit(
        db,
        incident=incident,
        actor_type=ActorType.user,
        actor=actor,
        action="recovery_circuit_reset",
        resource_type="service_recovery_state",
        resource_id=str(state.id),
        previous_state=previous.value,
        new_state=CircuitState.closed.value,
        details={"service": state.service_name, "reason": reason[:1000]},
    )
    sync_state_metrics(state, now=current)
    db.flush()
    return state

