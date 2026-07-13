from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.entities import ServiceRecoveryState
from app.models.enums import CircuitState
from app.observability.metrics import (
    MAINTENANCE_MODE,
    RECOVERY_CIRCUIT_STATE,
    RECOVERY_COOLDOWN_ACTIVE,
    RECOVERY_SUCCESS_RATE,
)

BOOKING_SERVICE = "booking-service"
VERIFICATION_PROFILES = frozenset({"booking_service_standard", "database_dependency"})


def utc_now() -> datetime:
    return datetime.now(UTC)


def as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def lock_key(service_name: str, environment: str) -> str:
    return f"recovery:{service_name}:{environment}"


def get_service_state(
    db: Session,
    service_name: str,
    environment: str,
    *,
    for_update: bool = False,
) -> ServiceRecoveryState:
    statement = select(ServiceRecoveryState).where(
        ServiceRecoveryState.service_name == service_name,
        ServiceRecoveryState.environment == environment,
    )
    if for_update:
        statement = statement.with_for_update()
    state = db.scalar(statement)
    if state is None:
        state = ServiceRecoveryState(
            service_name=service_name,
            environment=environment,
            circuit_state=CircuitState.closed,
        )
        db.add(state)
        db.flush()
    return state


def sync_state_metrics(state: ServiceRecoveryState, *, now: datetime | None = None) -> None:
    current = now or utc_now()
    for circuit in CircuitState:
        RECOVERY_CIRCUIT_STATE.labels(
            service=state.service_name,
            environment=state.environment,
            state=circuit.value,
        ).set(1 if state.circuit_state == circuit else 0)
    RECOVERY_COOLDOWN_ACTIVE.labels(
        service=state.service_name, environment=state.environment
    ).set(int(as_utc(state.cooldown_until) is not None and as_utc(state.cooldown_until) > current))
    MAINTENANCE_MODE.labels(
        service=state.service_name, environment=state.environment
    ).set(int(state.maintenance_mode))
    total = state.successful_recoveries + state.failed_recoveries
    RECOVERY_SUCCESS_RATE.labels(
        service=state.service_name, environment=state.environment
    ).set(state.successful_recoveries / total if total else 0)


def service_state_dict(state: ServiceRecoveryState) -> dict[str, object]:
    return {
        "id": state.id,
        "service_name": state.service_name,
        "environment": state.environment,
        "consecutive_failures": state.consecutive_failures,
        "successful_recoveries": state.successful_recoveries,
        "failed_recoveries": state.failed_recoveries,
        "circuit_state": state.circuit_state.value,
        "circuit_opened_at": state.circuit_opened_at,
        "circuit_reset_at": state.circuit_reset_at,
        "cooldown_until": state.cooldown_until,
        "cooldown_active": bool(
            as_utc(state.cooldown_until) is not None
            and as_utc(state.cooldown_until) > utc_now()
        ),
        "maintenance_mode": state.maintenance_mode,
        "maintenance_reason": state.maintenance_reason,
        "maintenance_started_at": state.maintenance_started_at,
        "maintenance_ends_at": state.maintenance_ends_at,
        "locked_until": state.locked_until,
        "lock_owner": state.lock_owner,
        "created_at": state.created_at,
        "updated_at": state.updated_at,
    }

