# Incident lifecycle

## Manual transition policy

```text
open -> acknowledged -> investigating -> mitigation_in_progress -> recovered -> resolved
  |          |                 |                   |
  +----------+-----------------+-------------------+-> escalated
  |
  +-> suppressed
```

The API exposes acknowledge, investigate, start-mitigation, mark-recovered, resolve, and escalate actions rather than accepting arbitrary target states. Invalid transitions return HTTP 409. Resolved and suppressed incidents are terminal for manual operations.

The first acknowledgement sets `acknowledged_at`. Resolution sets `resolved_at` and requires a bounded resolution summary. Existing acknowledgement timestamps are not overwritten.

## Alertmanager resolution policy

Resolved monitoring events use a narrowly scoped system policy. An active incident becomes resolved when auto-resolution is enabled, or recovered when disabled. The transition, actor, previous/new state, and policy flag are recorded in the audit log.

## Verified manual recovery policy

A manually approved `restart_booking_service` attempt may move an eligible active incident to `recovered` only after every mandatory check in `booking_service_standard` passes. The action never moves an incident directly to `resolved`. Failed verification leaves the incident active and records an escalation recommendation. Non-restart policies are recorded as `skipped` and do not alter lifecycle state.

## Orchestrated recovery policy

An eligible manual or alert-triggered orchestration records a bounded transition from an active triage state to `mitigation_in_progress`; the first recovery action also sets `acknowledged_at` for MTTA. Verified success moves to `recovered`. Retry exhaustion, circuit opening, unavailable recovery-agent, database/repeated failure, critical undetermined evidence, maintenance blocking, and timeout can move an active incident to `escalated`. No orchestration moves directly to `resolved`.

## Auditability

Every state change stores:

- actor type and actor
- action
- resource identity
- previous and new state
- bounded details
- UTC timestamp

State transition metrics use only controlled labels. Automatic recovery is limited to one exact critical availability alert and remains behind two settings.
