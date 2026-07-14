# Incident lifecycle

## Manual transition policy

```text
open -> acknowledged -> investigating -> mitigation_in_progress -> recovered -> resolved
  |          |                 |                   |
  +----------+-----------------+-------------------+-> escalated
                                                        |
                                                        +-> resolved
  |
  +-> suppressed
```

The API exposes acknowledge, investigate, start-mitigation, mark-recovered, resolve, and escalate actions rather than accepting arbitrary target states. Invalid transitions return HTTP 409. Resolved and suppressed incidents are terminal for manual operations.

The first acknowledgement sets `acknowledged_at`. Resolution sets `resolved_at` and requires a nonblank, bounded resolution summary. Existing acknowledgement timestamps are not overwritten. An operator may resolve an escalated incident through `POST /api/v1/incidents/{id}/resolve`; the request requires an actor and resolution summary. The audit record retains the previous/new state, actor, summary, and request ID. Missing fields return HTTP 422, an invalid or already-terminal transition returns HTTP 409, and an unknown incident returns HTTP 404.

## Active-lifecycle correlation

A firing Alertmanager event correlates by exact fingerprint, alert name, service, environment, and Alertmanager source. Correlation covers `open`, `acknowledged`, `investigating`, `mitigation_in_progress`, and `escalated` for the entire active lifecycle; the five-minute Alertmanager repeat interval does not bound it. Each repeat updates `last_alert_at`, increments `occurrence_count`, refreshes bounded alert metadata, and persists a separate alert event and audit record.

If historical active duplicates exist, the earliest active incident by creation time and ID is the canonical target. Existing duplicate history is not merged, deleted, or rewritten. `recovered` and `resolved` incidents are inactive, so a later firing alert creates a new incident.

## Alertmanager resolution policy

An Alertmanager `resolved` event never creates an incident. It closes the canonical exact-match active incident, sets `resolved_at` and `last_alert_at`, stores the explicit resolution summary `Alertmanager reported this alert as resolved.`, and persists the resolved alert event plus lifecycle audit. Repeated resolved deliveries are idempotent. When historical duplicates exist, only the canonical incident is changed; subsequent duplicate resolved delivery does not cascade across the old duplicate history.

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

Recovery-system alerts (`CriticalIncidentNotRecovered`, `RecoveryCircuitOpen`, `RecoveryRetriesExhausted`, `RecoveryOrchestrationFailure`, `RecoveryAgentUnavailable`, and `IncidentServiceHighRecoveryFailureRate`) may create, deduplicate, escalate, and resolve incidents. They cannot run booking diagnostics or recovery, even through manual orchestration eligibility. These meta incidents are excluded from the active critical booking-incident gauge so they cannot perpetuate `CriticalIncidentNotRecovered` recursively.
