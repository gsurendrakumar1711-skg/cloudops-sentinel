# Recovery lock contention

## Meaning

Another orchestration owns the persistent `booking-service + environment` lock. The new action waits in a persisted state and does not execute concurrently.

## Business impact

Mitigation may be delayed briefly, but the lock prevents overlapping restarts and compounded customer disruption.

## L1 checks

- Inspect `lock_owner` and `locked_until` through the recovery-state API.
- Find the owning orchestration and its current attempt.
- Confirm the wait is bounded and no second restart occurred.

## L2 checks

- Determine whether the owner is active, failed, or stale.
- Review incident-service logs for exception-path lock release.
- Allow TTL expiry for a stale owner; do not edit the database manually.

## Safe commands

```bash
curl --fail http://localhost:8100/api/v1/recovery-state/booking-service
docker compose logs --tail 100 incident-service
docker compose ps
```

## Probable causes

An in-progress recovery, slow bounded verification, process interruption before release, or two operators initiating recovery simultaneously.

## Prohibited actions

Do not delete the lock row, shorten TTL during an incident, execute a direct restart, kill containers, or remove/prune data and volumes.

## Escalation criteria

Escalate when the lock remains after TTL, the owner cannot be identified, orchestration exceeds its timeout, or booking impact is critical.

## Verification

Confirm lock release on success/failure/exception, exactly one restart, correct orchestration state, and a clean subsequent eligibility decision.

## Client communication guidance

Communicate that a safety lock is serializing mitigation, identify the active owner, and give the persisted expiry or next check time.

