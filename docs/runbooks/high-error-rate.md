# BookingServiceHighErrorRate runbook

## Alert meaning

More than 10% of booking-service requests have returned 5xx responses for at least one minute. The rule divides by a clamped total request rate so idle periods cannot create divide-by-zero results.

## Travel-business impact

Booking creation or lookup may fail intermittently, causing duplicate customer attempts, abandoned purchases, or agent rework.

## Severity

Warning. Escalate quickly if the rate rises, booking creation is affected, or the condition is sustained.

## Initial L1 checks

1. Identify affected route/status labels in Grafana and Prometheus.
2. Reproduce only with safe read/health requests; do not repeatedly create bookings.
3. Correlate 5xx log entries by `request_id`.
4. Check readiness and PostgreSQL logs.
5. Confirm whether recent simulation traffic intentionally generated errors.

## Safe commands

```bash
docker compose ps
docker compose logs --tail 100 booking-service
docker compose logs --tail 100 postgres
curl -i http://localhost:8000/health/ready
curl -s http://localhost:8000/api/bookings
docker stats --no-stream
```

Use `grep` or `tail` on exported local logs to narrow by request ID or status code; never search secrets or request bodies because the service does not log them.

## Likely causes

- PostgreSQL connectivity, timeout, or integrity errors
- Application exception or regression on one route
- Resource pressure producing timeouts
- Invalid deployment configuration
- Controlled `/simulation/http-error` demonstration traffic

## Safe immediate actions

Separate simulated failures from real API failures, reduce optional test traffic, preserve representative request IDs, and correct a confirmed configuration issue through the normal workflow. Avoid retries that could create duplicate bookings.

## Escalation conditions

Escalate when booking writes fail, the 5xx ratio persists for five minutes, database errors increase, multiple routes are affected, or a code rollback/change is required.

## Recovery verification

Verify liveness/readiness, successful booking list and one controlled create, a falling 5xx rate, normal dependency metrics, and alert resolution after the rule window.

## Information to capture for L2 escalation

Provide time range, request volume and error ratio, route/status breakdown, representative request IDs, safe response bodies, recent changes, resource snapshot, health output, and relevant booking/PostgreSQL log excerpts.
