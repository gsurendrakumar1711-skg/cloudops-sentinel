from datetime import datetime, timedelta

from app.models.entities import ServiceRecoveryState
from app.orchestration.state import as_utc, sync_state_metrics, utc_now


def cooldown_active(
    state: ServiceRecoveryState, *, now: datetime | None = None
) -> bool:
    current = now or utc_now()
    until = as_utc(state.cooldown_until)
    active = until is not None and until > current
    if until is not None and not active:
        state.cooldown_until = None
    sync_state_metrics(state, now=current)
    return active


def start_cooldown(
    state: ServiceRecoveryState,
    seconds: int,
    *,
    now: datetime | None = None,
) -> datetime:
    current = now or utc_now()
    state.cooldown_until = current + timedelta(seconds=seconds)
    state.updated_at = current
    sync_state_metrics(state, now=current)
    return state.cooldown_until

