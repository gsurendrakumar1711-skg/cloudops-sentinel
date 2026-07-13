# Recovery verification

Verification belongs to incident-service, not recovery-agent, so the component that owns incident state decides whether evidence is sufficient. It is a single bounded pass with no retry loop.

## `booking_service_standard`

Mandatory checks are:

1. Recovery-agent reports the booking container running.
2. Booking `/health/live` returns 200.
3. Booking `/health/ready` returns 200.
4. Booking `/metrics` returns 200.
5. Read-only `GET /api/bookings` returns 200.

An optional clearly identified synthetic booking can be enabled with `SYNTHETIC_BOOKING_VERIFICATION_ENABLED=true`; it is false by default and never runs during normal diagnostics.

## `database_dependency`

This no-restart profile checks booking liveness, booking readiness, and incident-service PostgreSQL connectivity. It exists to validate evidence and guide escalation, not to manipulate the dependency.

Each result stores check name, status, bounded detail, and duration in the recovery attempt postcheck JSON. Metrics use controlled check-name and status labels only.

All mandatory checks passing marks the attempt `succeeded` and moves an eligible incident to `recovered`. The incident is not resolved automatically. Any failure marks the attempt `failed`, retains the active incident state, records an escalation recommendation, and stops—there is no retry, polling loop, cooldown, or fallback restart.

Live verification after startup:

```bash
curl --fail http://localhost:8000/health/ready
curl --fail http://localhost:8100/health/ready
docker compose exec -T recovery-agent python -c "import urllib.request; urllib.request.urlopen('http://localhost:8200/health/ready', timeout=3)"
curl --fail http://localhost:9090/-/healthy
curl --fail http://localhost:9093/-/healthy
curl --fail http://localhost:3000/api/health
```
