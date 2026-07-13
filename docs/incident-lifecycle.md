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

## Auditability

Every state change stores:

- actor type and actor
- action
- resource identity
- previous and new state
- bounded details
- UTC timestamp

State transition metrics use only controlled state labels. Sprint 4 adds one allowlisted manual restart; alert ingestion never triggers it, and there is no automatic retry.
