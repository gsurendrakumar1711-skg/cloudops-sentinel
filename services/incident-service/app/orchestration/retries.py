from datetime import datetime, timedelta

from app.core.config import Settings
from app.models.entities import RecoveryOrchestration, ServiceRecoveryState
from app.observability.metrics import RECOVERY_RETRIES
from app.orchestration.state import as_utc, utc_now


def retry_backoff_seconds(orchestration: RecoveryOrchestration, settings: Settings) -> int:
    multiplier = 2 ** min(orchestration.retry_count, 3)
    return min(settings.recovery_retry_backoff_seconds * multiplier, 3600)


def schedule_retry(
    orchestration: RecoveryOrchestration,
    service_state: ServiceRecoveryState,
    settings: Settings,
    *,
    now: datetime | None = None,
) -> datetime | None:
    current = now or utc_now()
    if orchestration.retry_count >= orchestration.max_retries:
        orchestration.next_retry_at = None
        RECOVERY_RETRIES.labels(result="exhausted").inc()
        return None
    retry_at = current + timedelta(seconds=retry_backoff_seconds(orchestration, settings))
    cooldown_until = as_utc(service_state.cooldown_until)
    if cooldown_until is not None and cooldown_until > retry_at:
        retry_at = cooldown_until
    orchestration.next_retry_at = retry_at
    RECOVERY_RETRIES.labels(result="scheduled").inc()
    return retry_at


def retry_is_due(
    orchestration: RecoveryOrchestration, *, now: datetime | None = None
) -> bool:
    due = as_utc(orchestration.next_retry_at)
    return due is not None and due <= (now or utc_now())

