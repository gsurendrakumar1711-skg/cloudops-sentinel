# Diagnostics

Diagnostics are explicit, synchronous API operations attached to an incident. They gather bounded evidence, persist every check, and apply deterministic rules. They do not execute recovery and never describe a classification as certain root cause.

## Running diagnostics

```bash
curl --fail-with-body -X POST \
  -H 'Content-Type: application/json' \
  -d '{"level":"combined","actor":"local-operator"}' \
  http://localhost:8100/api/v1/incidents/1/diagnostics
```

Levels are `l1`, `l2`, and `combined`; trigger type is recorded as `api`. A row lock and active-run lookup reject a second simultaneous run for the same incident with HTTP 409. Completed and partial runs retain all evidence even if the incident later changes state.

## L1 check catalogue

| Check | Category | Evidence |
| --- | --- | --- |
| `booking_service_liveness` | application | Bounded GET `/health/live` result |
| `booking_service_readiness` | dependency | Bounded GET `/health/ready` result |
| `booking_service_metrics` | application | `/metrics` reachability only |
| `incident_database_connectivity` | database | `SELECT 1` against the incident database |
| `booking_database_dependency_signal` | database | Booking readiness plus Prometheus readiness signal when available |
| `internal_dns_resolution` | network | Resolution booleans for booking, PostgreSQL, Prometheus, and Alertmanager |
| `internal_tcp_connectivity` | network | Bounded TCP attempts to ports 8000, 5432, 9090, and 9093 |
| `booking_container_evidence` | container/resource | Agent-provided status, health, restarts, bounded logs, CPU, memory, and network snapshots |
| `recent_incident_context` | business | Alert identity, occurrence count, recent events and lifecycle transitions |
| `safe_configuration_presence` | configuration | Presence booleans only; never configuration values |
| `booking_business_read` | business | Read-only GET `/api/bookings` |
| `prometheus_application_signals` | application/resource | Bounded recent 5xx and request-traffic queries |

Check statuses are `passed`, `failed`, `warning`, `skipped`, or `error`. A failed evidence source does not erase the run: the run becomes `partial` when appropriate and retains each result.

## L2 probable-cause rules

| Probable cause | Deterministic evidence | Confidence | Recommendation |
| --- | --- | --- | --- |
| `booking_service_unavailable` | Liveness and booking TCP fail | High when stopped/unhealthy container evidence agrees; otherwise medium | Consider one manually approved restart |
| `database_dependency_failure` | Process live, readiness/dependency checks fail | High | No booking restart; escalate dependency |
| `application_error_pattern` | High-error alert, service healthy, recent 5xx present | Medium | Collect evidence |
| `resource_pressure_or_load` | High-latency alert, healthy dependency, elevated CPU/memory | Medium | Collect evidence and investigate capacity/latency |
| `legitimate_high_load` | Elevated CPU, healthy service, traffic, no recent 5xx | Medium | Collect evidence and recommend scaling; no restart |
| `repeated_application_failure` | Occurrence count at least three or restart count at least two | High | Escalate; do not repeatedly restart |
| `undetermined` | No stronger rule matches | Low | Manual investigation |

Rules live in one independently tested classifier. Resource thresholds are evidence heuristics (CPU at least 80% or memory at least 85%), not predictions.

## Retrieval

```text
GET /api/v1/incidents/{incident_id}/diagnostics
GET /api/v1/incidents/{incident_id}/diagnostics/{diagnostic_run_id}
GET /api/v1/diagnostic-checks/{check_id}
```

The incident detail and timeline also include diagnostic activity. Stored evidence is recursively bounded and redacts token/password/secret/authorization-like keys and text.
