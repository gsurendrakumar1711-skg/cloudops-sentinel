# Recovery retries exhausted

## Meaning

The orchestration used its configured maximum of three persisted retries. No additional automatic recovery will execute for the incident.

## Business impact

Booking availability may remain degraded; additional automated attempts could increase disruption and hide diagnostic evidence.

## L1 checks

- Review attempt count, `next_retry_at`, cooldown history, and verification failures.
- Confirm the retry count never exceeded `RECOVERY_MAX_RETRIES`.
- Capture the latest safe logs, health responses, and probable-cause evidence.

## L2 checks

- Compare all attempts for a repeating failure signature.
- Review recent code/configuration changes and dependency behavior.
- Determine whether rollback or a separately authorized repair is required.

## Safe commands

```bash
curl --fail http://localhost:8100/api/v1/reliability/summary
docker compose logs --tail 100 booking-service
docker compose logs --tail 100 incident-service
```

## Probable causes

Persistent application defects, incomplete startup, dependency failure, or verification that correctly detects an unhealthy service.

## Prohibited actions

Do not reset the retry count, call recovery-agent directly, execute arbitrary Docker commands, restart the database, or delete data/volumes.

## Escalation criteria

Retry exhaustion always escalates to the owning engineer. Escalate sooner for data integrity risk or broad booking impact.

## Verification

Require a new diagnostic run after the owner applies a fix, one bounded recovery if policy permits, all postchecks, circuit closure, and a stable observation window.

## Client communication guidance

Explain that bounded automated attempts ended and engineering investigation is active. Include impact, evidence gathered, and the next update time.

