# Maintenance mode blocked recovery

## Meaning

Persisted maintenance mode intentionally blocked manual and automatic booking recovery. Critical incidents are escalated rather than bypassing the change boundary.

## Business impact

An outage during planned work can remain active until the maintenance owner confirms whether recovery is safe.

## L1 checks

- Read the maintenance reason, start, and optional end time.
- Identify the actor/change owner and compare the incident start with the change window.
- Confirm no restart attempt executed.

## L2 checks

- Decide with the change owner whether to complete, roll back, or end maintenance.
- Review database and application safety before re-enabling recovery.

## Safe commands

```bash
curl --fail http://localhost:8100/api/v1/recovery-state/booking-service/maintenance
docker compose ps
docker compose logs --tail 100 incident-service
```

## Probable causes

Expected service interruption, an overrun change, stale maintenance end time, or an incident unrelated to the planned work.

## Prohibited actions

Do not bypass maintenance in a recovery request, forge an actor/reason, restart PostgreSQL, or manipulate containers/volumes outside the approved change.

## Escalation criteria

Escalate critical impact immediately, missing/unknown ownership, an expired window that did not clear, or data integrity concerns.

## Verification

Audit the maintenance disable/expiry event, rerun diagnostics, re-evaluate eligibility, and require post-recovery checks before declaring recovery.

## Client communication guidance

State that recovery is paused by an active change safety boundary and that the change owner is evaluating rollback or completion.

