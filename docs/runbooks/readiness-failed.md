# BookingServiceReadinessFailed runbook

## Alert meaning

The latest real `SELECT 1` readiness check failed and the readiness gauge has remained zero for 30 seconds.

## Travel-business impact

The process may be alive but unable to read or write bookings. Sending customer traffic to an unready instance can produce booking failures.

## Severity

Critical because the primary database dependency is unavailable to the application.

## Initial L1 checks

1. Compare `/health/live` and `/health/ready` responses.
2. Check PostgreSQL and booking-service health states.
3. Review bounded database error labels and recent logs.
4. Confirm the PostgreSQL container is listening and not resource constrained.
5. Check for recent credential, database-name, or network configuration changes without printing secret values.

## Safe commands

```bash
curl -i http://localhost:8000/health/live
curl -i http://localhost:8000/health/ready
docker compose ps
docker compose logs --tail 100 booking-service
docker compose logs --tail 100 postgres
docker stats --no-stream
docker inspect cloudops-sentinel-postgres-1
```

## Likely causes

- PostgreSQL startup, crash, or recovery in progress
- Invalid database connectivity configuration
- Named-network resolution problem
- Connection exhaustion or timeout
- Host disk/memory pressure
- Migration/startup issue

## Safe immediate actions

Keep customer traffic away from an unready instance, preserve logs, and correct only a confirmed configuration or resource issue through normal deployment controls. Do not delete volumes, reinitialize PostgreSQL, or repeatedly restart services.

## Escalation conditions

Escalate immediately if PostgreSQL reports corruption/recovery errors, writes may be lost, credentials cannot be validated safely, all service instances are unready, or readiness is not restored within five minutes.

## Recovery verification

Verify readiness returns 200 across repeated checks, the gauge is 1, the database-check simulation returns reachable, booking list/create work, database error counters stop increasing, and the alert clears.

## Information to capture for L2 escalation

Capture timestamps, health responses, database error type/operation labels, service and PostgreSQL health states, relevant logs, resource/disk state, recent configuration or migration changes, and representative request IDs. Redact credentials and URLs.
