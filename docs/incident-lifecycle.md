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

## Auditability

Every state change stores:

- actor type and actor
- action
- resource identity
- previous and new state
- bounded details
- UTC timestamp

State transition metrics use only controlled state labels. No recovery action is executed in Sprint 3.
