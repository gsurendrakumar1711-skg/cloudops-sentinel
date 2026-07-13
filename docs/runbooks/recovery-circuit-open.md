# Recovery circuit open

## Meaning

Three consecutive recovery failures, or one failed half-open test, opened the persisted booking-service recovery circuit. Automatic and manual orchestration are blocked until the reset window moves it to half-open or an audited development reset is approved.

## Business impact

The original booking outage may remain active while automated mitigation is intentionally stopped to prevent a restart loop.

## L1 checks

- Inspect `GET /api/v1/recovery-state/booking-service` and the incident orchestration timeline.
- Review the three most recent recovery attempts, verification checks, cooldowns, and recovery-agent readiness.
- Confirm whether the problem is application, database, network, or maintenance related.

## L2 checks

- Correlate failure timestamps with application/container logs and recent changes.
- Validate that the circuit threshold and reset time match configuration.
- Treat a failed half-open attempt as evidence of a persistent fault.

## Safe commands

```bash
curl --fail http://localhost:8100/api/v1/recovery-state/booking-service
docker compose ps
docker compose logs --tail 100 incident-service
docker compose logs --tail 100 recovery-agent
```

## Probable causes

Persistent startup defects, failed postchecks, recovery-agent interruption, dependency failure, or a change that restarts cannot correct.

## Prohibited actions

Do not loop restarts, bypass the circuit/cooldown, restart PostgreSQL automatically, delete volumes, prune Docker, or mark the incident resolved without verification.

## Escalation criteria

Circuit opening is an immediate L2 escalation. Engage the service owner and database owner when dependency evidence is present.

## Verification

After a separately approved fix, wait for half-open, run one controlled test, require every postcheck to pass, confirm the circuit closes, and leave resolution explicit.

## Client communication guidance

State that automated mitigation was safely stopped after repeated failures, describe current booking impact, and provide the next human investigation checkpoint without promising a recovery time.

