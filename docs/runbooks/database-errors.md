# BookingServiceDatabaseErrors runbook

## Alert meaning

At least one classified database error (`connection_error`, `timeout`, `integrity_error`, or `unknown_database_error`) was recorded in the last five minutes.

## Travel-business impact

Database errors can prevent booking creation, hide existing itineraries, or leave customers uncertain whether a booking completed. Integrity errors require careful duplicate/data review.

## Severity

Warning. Upgrade to critical for sustained connection failure, broad write impact, or possible data inconsistency.

## Initial L1 checks

1. Identify the bounded `operation` and `error_type` labels.
2. Check readiness and run the read-only database-check simulation once.
3. Correlate application logs by request ID and timestamp.
4. Inspect PostgreSQL logs for matching connection, timeout, or constraint events.
5. Check container health and resource state.

## Safe commands

```bash
curl -i http://localhost:8000/health/ready
curl -X POST http://localhost:8000/simulation/database-check
docker compose ps
docker compose logs --tail 100 booking-service
docker compose logs --tail 100 postgres
docker stats --no-stream
df -h
```

## Likely causes

- PostgreSQL unavailable or network connection interrupted
- Connection pool timeout or database overload
- Booking constraint/integrity violation
- Query or transaction regression
- Host resource or disk pressure
- Incorrect database configuration

## Safe immediate actions

Avoid repeated booking writes, capture the affected request ID and operation, and verify whether the customer received a booking ID before retrying. Resolve only confirmed configuration/resource issues through approved controls. Never delete data or volumes to clear an error.

## Escalation conditions

Escalate for any suspected data inconsistency, repeated integrity errors, increasing error rate, failed readiness, unavailable PostgreSQL, customer booking ambiguity, or the need for SQL/data repair.

## Recovery verification

Confirm readiness and the read-only database check succeed, one controlled booking create/list works, error counters stop increasing, database latency normalizes, logs show no new failures, and the alert clears after the lookback window.

## Information to capture for L2 escalation

Capture operation/error classification, time window/count, request IDs, booking identifiers if safely available, exact safe API outcomes, PostgreSQL and application log excerpts, health/resource state, recent changes, and whether retries occurred. Never include credentials or full database URLs.
