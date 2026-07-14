# Incident-management foundation

## Responsibilities

The incident-service validates Alertmanager webhook version 4 payloads, authenticates the sender, classifies severity/category, correlates alerts, persists incidents and alert events, and exposes query and controlled lifecycle APIs. It also records an immutable application-level audit trail for creation, deduplication, transitions, and comments.

It does not diagnose faults, restart services, execute commands, notify external systems, or perform remediation.

## Incident identity

Incidents use integer database keys and human-readable numbers in the form `INC-YYYY-NNNNNN`. The numeric suffix is derived from the transactionally allocated incident row ID, so committed incident numbers are unique.

## Correlation and deduplication

Firing alerts correlate on all five values:

- alert fingerprint
- alert name
- service
- environment
- source

An exact matching incident in `open`, `acknowledged`, `investigating`, `mitigation_in_progress`, or `escalated` receives a new alert event, an incremented occurrence count, refreshed bounded metadata, an updated last-alert timestamp, and an audit record regardless of elapsed time. The earliest active creation time and ID select the canonical incident when historical duplicates exist. Resolved alerts close that canonical active incident with an explicit Alertmanager resolution summary. Repeated resolved deliveries are idempotent and never create incidents or cascade through historical duplicates. A later firing event creates a new incident once the prior lifecycle is `recovered` or `resolved`.

## Development access boundary

The Alertmanager endpoint requires a Bearer token and compares it in constant time. Manual lifecycle/query endpoints are unauthenticated only for this isolated local sprint. Add real identity, authorization, and RBAC before any shared or production deployment.
