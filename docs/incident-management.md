# Incident-management foundation

## Responsibilities

The incident-service validates Alertmanager webhook version 4 payloads, authenticates the sender, classifies severity/category, correlates alerts, persists incidents and alert events, and exposes query and controlled lifecycle APIs. It also records an immutable application-level audit trail for creation, deduplication, transitions, and comments.

It does not diagnose faults, restart services, execute commands, notify external systems, or perform remediation.

## Incident identity

Incidents use integer database keys and human-readable numbers in the form `INC-YYYY-NNNNNN`. The numeric suffix is derived from the transactionally allocated incident row ID, so committed incident numbers are unique.

## Correlation and deduplication

Firing alerts correlate on all three values:

- alert fingerprint
- service
- environment

An active matching incident whose `last_alert_at` falls within `INCIDENT_DEDUP_WINDOW_SECONDS` receives a new alert event, an incremented occurrence count, an updated last-alert timestamp, and an audit record. Alerts outside the window create a new incident even if an older matching incident remains active. Alert name alone is never a correlation key.

Resolved alerts update the newest matching active incident. With `INCIDENT_AUTO_RESOLVE_ENABLED=true`, the incident becomes resolved; otherwise it becomes recovered and requires explicit resolution. Repeated resolved events are no-ops once no matching active incident remains.

## Development access boundary

The Alertmanager endpoint requires a Bearer token and compares it in constant time. Manual lifecycle/query endpoints are unauthenticated only for this isolated local sprint. Add real identity, authorization, and RBAC before any shared or production deployment.
