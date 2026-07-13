from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app.models.entities import ServiceRecoveryState
from app.observability.metrics import RECOVERY_LOCK_EVENTS
from app.orchestration.state import as_utc, get_service_state, utc_now


@dataclass(frozen=True)
class LockResult:
    acquired: bool
    owner: str | None
    locked_until: datetime | None


def acquire_recovery_lock(
    db: Session,
    *,
    service_name: str,
    environment: str,
    owner: str,
    ttl_seconds: int,
    now: datetime | None = None,
) -> LockResult:
    current = now or utc_now()
    state = get_service_state(
        db, service_name, environment, for_update=True
    )
    active_until = as_utc(state.locked_until)
    if state.lock_owner and active_until and active_until > current and state.lock_owner != owner:
        RECOVERY_LOCK_EVENTS.labels(result="blocked").inc()
        return LockResult(False, state.lock_owner, state.locked_until)
    stale = bool(state.lock_owner and active_until and active_until <= current)
    state.lock_owner = owner[:128]
    state.locked_until = current + timedelta(seconds=ttl_seconds)
    state.updated_at = current
    RECOVERY_LOCK_EVENTS.labels(result="stale_replaced" if stale else "acquired").inc()
    db.flush()
    return LockResult(True, state.lock_owner, state.locked_until)


def release_recovery_lock(
    db: Session,
    *,
    service_name: str,
    environment: str,
    owner: str,
    now: datetime | None = None,
) -> bool:
    state = get_service_state(db, service_name, environment, for_update=True)
    if state.lock_owner != owner:
        RECOVERY_LOCK_EVENTS.labels(result="release_not_owner").inc()
        return False
    state.lock_owner = None
    state.locked_until = None
    state.updated_at = now or utc_now()
    RECOVERY_LOCK_EVENTS.labels(result="released").inc()
    db.flush()
    return True

