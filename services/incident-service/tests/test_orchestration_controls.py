from datetime import timedelta

from app.core.config import Settings
from app.db.session import SessionLocal
from app.models.entities import RecoveryOrchestration, ServiceRecoveryState
from app.models.enums import CircuitState, OrchestrationState, OrchestrationTriggerType
from app.orchestration.circuit_breaker import (
    record_recovery_failure,
    record_recovery_success,
    refresh_circuit,
)
from app.orchestration.cooldown import cooldown_active, start_cooldown
from app.orchestration.locks import acquire_recovery_lock, release_recovery_lock
from app.orchestration.retries import retry_backoff_seconds, schedule_retry
from app.orchestration.state import get_service_state, utc_now


def test_persistent_lock_acquire_second_block_stale_replace_and_release() -> None:
    with SessionLocal() as db:
        first = acquire_recovery_lock(
            db,
            service_name="booking-service",
            environment="development",
            owner="first",
            ttl_seconds=60,
        )
        second = acquire_recovery_lock(
            db,
            service_name="booking-service",
            environment="development",
            owner="second",
            ttl_seconds=60,
        )
        assert first.acquired is True
        assert second.acquired is False
        state = get_service_state(db, "booking-service", "development", for_update=True)
        state.locked_until = utc_now() - timedelta(seconds=1)
        stale = acquire_recovery_lock(
            db,
            service_name="booking-service",
            environment="development",
            owner="second",
            ttl_seconds=60,
        )
        assert stale.acquired is True
        assert release_recovery_lock(
            db,
            service_name="booking-service",
            environment="development",
            owner="second",
        ) is True
        assert state.lock_owner is None


def test_lock_release_rejects_non_owner() -> None:
    with SessionLocal() as db:
        acquire_recovery_lock(
            db,
            service_name="booking-service",
            environment="development",
            owner="first",
            ttl_seconds=60,
        )
        assert release_recovery_lock(
            db,
            service_name="booking-service",
            environment="development",
            owner="other",
        ) is False


def test_cooldown_set_active_and_expires_with_fake_time() -> None:
    state = ServiceRecoveryState(
        service_name="booking-service",
        environment="development",
        circuit_state=CircuitState.closed,
        consecutive_failures=0,
        successful_recoveries=0,
        failed_recoveries=0,
        maintenance_mode=False,
    )
    now = utc_now()
    until = start_cooldown(state, 30, now=now)
    assert cooldown_active(state, now=now + timedelta(seconds=29))
    assert not cooldown_active(state, now=until + timedelta(seconds=1))
    assert state.cooldown_until is None


def test_circuit_closed_opens_half_open_success_closes() -> None:
    state = ServiceRecoveryState(
        service_name="booking-service",
        environment="development",
        circuit_state=CircuitState.closed,
        consecutive_failures=0,
        successful_recoveries=0,
        failed_recoveries=0,
        maintenance_mode=False,
    )
    now = utc_now()
    assert record_recovery_failure(state, threshold=3, reset_seconds=30, now=now) is False
    assert record_recovery_failure(state, threshold=3, reset_seconds=30, now=now) is False
    assert record_recovery_failure(state, threshold=3, reset_seconds=30, now=now) is True
    assert state.circuit_state == CircuitState.open
    assert refresh_circuit(state, now=now + timedelta(seconds=31)) == CircuitState.half_open
    record_recovery_success(state, now=now + timedelta(seconds=32))
    assert state.circuit_state == CircuitState.closed
    assert state.consecutive_failures == 0


def test_half_open_failure_reopens_circuit() -> None:
    state = ServiceRecoveryState(
        service_name="booking-service",
        environment="development",
        circuit_state=CircuitState.half_open,
        consecutive_failures=3,
        successful_recoveries=0,
        failed_recoveries=3,
        maintenance_mode=False,
    )
    assert record_recovery_failure(state, threshold=3, reset_seconds=30)
    assert state.circuit_state == CircuitState.open


def test_bounded_exponential_retry_and_cooldown_alignment() -> None:
    orchestration = RecoveryOrchestration(
        current_state=OrchestrationState.failed,
        trigger_type=OrchestrationTriggerType.manual,
        retry_count=0,
        max_retries=3,
        circuit_state=CircuitState.closed,
        escalation_required=False,
    )
    state = ServiceRecoveryState(
        service_name="booking-service",
        environment="development",
        circuit_state=CircuitState.closed,
        consecutive_failures=0,
        successful_recoveries=0,
        failed_recoveries=0,
        maintenance_mode=False,
    )
    settings = Settings(recovery_retry_backoff_seconds=30)
    now = utc_now()
    state.cooldown_until = now + timedelta(seconds=60)
    assert retry_backoff_seconds(orchestration, settings) == 30
    assert schedule_retry(orchestration, state, settings, now=now) == state.cooldown_until
    orchestration.retry_count = orchestration.max_retries
    assert schedule_retry(orchestration, state, settings, now=now) is None

