# Recovery circuit breaker

Circuit state is persisted per service/environment and exposed by `GET /api/v1/recovery-state/booking-service`.

- `closed`: eligible recovery can execute; failures increment `consecutive_failures`.
- `open`: recovery is blocked and the incident escalates. Default threshold is three; reset is 300 seconds.
- `half_open`: one logical-lock-protected test may execute after reset time. Success closes/reset counters; failure reopens.

The development-only reset API requires bounded actor and reason, writes audit history, and does not execute recovery or change incident lifecycle. Production needs RBAC before exposing it.

