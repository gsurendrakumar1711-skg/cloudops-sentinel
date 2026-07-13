# Automatic recovery

Automatic processing is deliberately narrow:

1. Alertmanager persists a firing alert and receives HTTP 202 without waiting for recovery.
2. An exact, enabled automatic-recovery candidate commits a `pending` orchestration in the same database transaction as the alert and incident.
3. A local background task writes the incident-created notification, runs diagnostics, and resumes the durable orchestration.
4. Only critical `BookingServiceDown` for `booking-service` continues to diagnostics.
5. Only high-confidence `booking_service_unavailable` with the enabled low-risk restart policy can pass.
6. Lock, maintenance, circuit, cooldown, retry, idempotency, recovery-agent, and verification checks still apply.

No database, CPU, latency, error-rate, readiness, recovery-system, or undetermined alert triggers a restart. Recovery-system alerts escalate only. Success moves to `recovered`, never `resolved`.

Code defaults both automatic flags to false. Compose uses true for the isolated demo. Production should keep them false until authentication/RBAC/TLS, a durable distributed queue, stronger least-privilege execution, and change-management controls exist.
