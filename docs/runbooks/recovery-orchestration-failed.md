# Recovery orchestration failed

## Meaning

An allowlisted restart failed to execute or did not pass mandatory post-recovery verification.

## Business impact

The booking service may remain unavailable or unsafe for traffic. A completed container restart is not equivalent to recovery.

## L1 checks

- Inspect orchestration, attempt, precheck, execution result, and every postcheck.
- Check recovery-agent readiness, service state, circuit, cooldown, and retry schedule.
- Verify the incident remains active or escalated rather than resolved.

## L2 checks

- Correlate the failed verification with booking and PostgreSQL logs.
- Identify whether the failure is recoverable, repeated, or dependency-owned.
- Validate lock release and absence of concurrent restart activity.

## Safe commands

```bash
docker compose ps
docker compose logs --tail 100 booking-service
docker compose logs --tail 100 recovery-agent
curl --fail http://localhost:8100/api/v1/recovery-state/booking-service
```

## Probable causes

Recovery-agent failure, application restart failure, failed readiness, database dependency problems, or a persistent application defect.

## Prohibited actions

Do not bypass verification, manually clear cooldowns, loop the retry endpoint, use arbitrary shell/exec, manipulate volumes, or auto-resolve the incident.

## Escalation criteria

Escalate when the agent is unavailable, verification repeatedly fails, retries exhaust, the circuit opens, or data/dependency risk exists.

## Verification

Confirm the lock is released, retry state is persisted, and any eventual success passes container, liveness, readiness, metrics, and read-only booking checks.

## Client communication guidance

Report that mitigation did not pass health validation, clarify continuing customer impact, and provide the investigation owner and next update checkpoint.

