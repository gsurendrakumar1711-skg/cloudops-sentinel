# BookingServiceDown runbook

## Alert meaning

Prometheus has failed to scrape `booking-service:8000/metrics` for 30 seconds. The short duration supports local demonstrations; production should normally use a longer duration to reduce noise.

## Travel-business impact

Customers and agents may be unable to create or retrieve flight bookings. Availability loss can interrupt the booking path and increase abandonment.

## Severity

Critical. Treat as an active customer-facing outage until health and request flow are verified.

## Initial L1 checks

1. Confirm the alert and Prometheus target state at `http://localhost:9090/targets`.
2. Check container state and health: `docker compose ps`.
3. Test the process endpoint: `curl -i http://localhost:8000/health/live`.
4. Test dependency readiness: `curl -i http://localhost:8000/health/ready`.
5. Review the latest service logs: `docker compose logs --tail 100 booking-service`.

## Safe commands

```bash
docker compose ps
docker compose logs --tail 100 booking-service
docker compose logs --tail 100 postgres
docker stats --no-stream
curl -i http://localhost:8000/health/live
curl -i http://localhost:8000/health/ready
curl -i http://localhost:8000/metrics
docker inspect cloudops-sentinel-booking-service-1
```

## Likely causes

- Application startup or migration failure
- Process crash or failed health check
- PostgreSQL unavailable during startup
- Port binding or container-network issue
- Resource exhaustion on the Docker host
- Invalid configuration introduced during a deployment

## Safe immediate actions

Preserve logs and confirm whether only the scrape path or the whole API is affected. Correct an identified configuration or port conflict through the normal deployment workflow. A single controlled service restart may be considered only after evidence is captured and the on-call procedure authorizes it; do not use restart loops.

## Escalation conditions

Escalate to L2 immediately if the outage exceeds five minutes, startup repeatedly fails, database errors are present, data integrity is uncertain, or the cause requires code/config changes outside the L1 procedure.

## Recovery verification

Confirm both health endpoints return 200, `/metrics` returns Prometheus text, the target is `UP`, a test booking can be created and listed, and the alert returns to inactive after its evaluation window.

## Information to capture for L2 escalation

Capture alert start time, request IDs, affected endpoints, `docker compose ps`, the last 100 booking and PostgreSQL log lines, recent changes, host resource snapshot, health responses, and Prometheus target error text.
