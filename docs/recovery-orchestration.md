# Recovery orchestration

Sprint 5 adds a durable state machine around the one existing allowlisted action: restart the local `booking-service` container. PostgreSQL stores eligibility, lock, retry, cooldown, circuit, escalation, notification, and reliability state. There is no arbitrary target or command.

## State flow

```text
pending -> evaluating -> blocked/escalated
                    \-> eligible -> waiting_for_lock
                                 \-> executing -> verifying -> succeeded
                                                          \-> failed -> retry or escalated
```

The engine loads the active incident, latest usable diagnostic run, exact policy, and service recovery state. It records eligibility before acquiring the logical service lock. A valid execution moves an active incident to `mitigation_in_progress`, persists a running attempt, invokes recovery-agent once, and runs the configured verification profile.

For automatic alerts, the `pending` orchestration is committed with the alert and incident before the HTTP response is returned. Background diagnostics then resumes that row rather than creating a memory-only unit of work; the stuck-orchestration scanner can therefore detect and escalate abandoned work after the configured timeout.

Success persists cooldown, closes a half-open circuit, resets consecutive failures, moves the incident to `recovered`, calculates reliability measurements, and emits notifications. It never resolves the incident. Failure persists evidence, cooldown, counters, retry schedule, circuit/escalation state, and notifications. Lock release runs on success, failure, and exceptions.

The lock key is `recovery:<service>:<environment>`. The `service_recovery_state` row is selected for update before logical owner/expiry changes. A held lock returns a persisted waiting result; local processing is fail-fast and therefore within `RECOVERY_LOCK_WAIT_SECONDS`. TTL expiry safely replaces a stale owner without a busy loop.

Host-facing operator APIs remain unauthenticated for isolated local development and need production identity, RBAC, and TLS.
