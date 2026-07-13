# Database dependency failure

## Meaning

The booking process is live but cannot become ready because PostgreSQL or its booking dependency signal fails. The probable cause is `database_dependency_failure`; it does not prove a specific PostgreSQL root cause.

## Client/business impact

The API process may answer liveness while booking reads/writes are unavailable or unsafe. Clients can receive errors and should not treat liveness as service readiness.

## L1 checks

- Compare booking liveness and readiness.
- Review booking database dependency signal and incident-service `SELECT 1` result.
- Check DNS/TCP for `postgres:5432`.
- Review bounded booking logs and recent database alert events.

## L2 checks

- Require liveness success with readiness/dependency failure.
- Distinguish booking-specific database use from total PostgreSQL reachability: incident `SELECT 1` can pass while booking credentials/schema/migrations fail.
- Treat conflicting evidence as `undetermined` and investigate manually.

## Safe commands

```bash
docker compose ps postgres booking-service incident-service
docker compose logs --tail 100 postgres
docker compose logs --tail 100 booking-service
make diagnostic-demo INCIDENT_ID=<id>
```

## Probable causes

- PostgreSQL not ready or TCP/DNS interruption.
- Booking credentials or connection configuration mismatch.
- Connection exhaustion, transaction contention, or migration/schema failure.
- Storage or database integrity issue requiring specialist review.

## Allowed actions

- Select the `database-dependency-escalation` no-action policy.
- Preserve evidence, restrict writes if instructed by the incident owner, and escalate to the database/service owner.
- Run read-only health and diagnostics checks.

## Prohibited actions

- Restarting booking-service blindly.
- Deleting/recreating PostgreSQL, database files, migrations, or named volumes.
- Running volume/prune commands or destructive SQL.
- Automatically resolving from liveness alone.

## Escalation criteria

Escalate immediately for PostgreSQL unavailability, suspected storage/integrity problems, credential/schema failures, persistent readiness failure, or any need for data-changing database operations.

## Verification

Use the `database_dependency` profile: booking liveness, booking readiness, and PostgreSQL connectivity must all pass. Retest a read-only booking list and keep the incident active until an operator verifies the dependency and completes the lifecycle deliberately.
