# Booking container unavailable

## Meaning

The booking API is unreachable and container evidence reports the Compose booking-service stopped or unhealthy. The classifier reports `booking_service_unavailable`; high confidence requires agreeing network and container evidence.

## Client/business impact

Clients cannot list or create bookings. Readiness and metrics scraping fail, and new travel transactions are unavailable until service is restored.

## L1 checks

- Review liveness, readiness, metrics, DNS, and booking TCP results.
- Confirm recovery-agent found exactly one allowed booking container.
- Inspect bounded recent logs and container health/restart count.
- Confirm PostgreSQL, Prometheus, and Alertmanager connectivity before choosing an action.

## L2 checks

- Validate that liveness and booking TCP both failed.
- Require stopped/unhealthy container evidence for high confidence.
- If restart count is already elevated or occurrence count is at least three, use the repeated-failure escalation policy instead.

## Safe commands

```bash
docker compose ps
docker compose logs --tail 100 booking-service
make diagnostic-demo INCIDENT_ID=<id>
curl --fail 'http://localhost:8100/api/v1/recovery-policies/recommend?incident_id=<id>&diagnostic_run_id=<run-id>'
```

Use the documented manual-recovery API only after reviewing the recommendation and explicitly approving one restart.

## Probable causes

- Process exited during startup or controlled simulation.
- Application startup or migration failure.
- Container health check failure.
- Local Docker/container runtime interruption.

## Allowed actions

- Capture bounded diagnostics and logs.
- Approve one `restart_booking_service` action when the exact low-risk local policy matches.
- Escalate immediately when evidence disagrees or repeated failure is detected.

## Prohibited actions

- Alert-triggered or repeated restart loops.
- Arbitrary Docker restart/kill/exec/remove operations.
- Volume deletion, pruning, image deletion, or `docker compose down -v`.
- Marking the incident resolved without verification.

## Escalation criteria

Escalate when no policy matches, container identity is ambiguous, restart count is elevated, one restart fails, verification fails, database/network evidence indicates a dependency problem, or data integrity is uncertain.

## Verification

Require container running plus successful liveness, readiness, metrics, and read-only booking-list checks. Confirm the attempt is `succeeded`, the incident is `recovered` (not resolved), and the audit/timeline contain one action.
