# CloudOps Sentinel

CloudOps Sentinel is a travel-domain Site Reliability Engineering platform for service monitoring, incident triage, and future controlled recovery. Sprint 3 connects the existing booking workload and observability stack to Alertmanager and a durable incident-management service.

## Sprint 3 architecture

```text
booking-service -> PostgreSQL
       |
       v
   Prometheus -> Alertmanager -> incident-service -> PostgreSQL incident_management schema
       |
       v
     Grafana
```

The flow provides validated alert ingestion, deterministic severity/category policy, fingerprint/service/environment correlation, incident lifecycle APIs, alert-event history, comments, statistics, and an audit trail. It does not execute diagnostics or recovery. See [docs/architecture.md](docs/architecture.md).

| Service | Local endpoint | Purpose |
| --- | --- | --- |
| booking-service | `127.0.0.1:8000` | Booking workload, health, metrics, controlled simulations |
| incident-service | `127.0.0.1:8100` | Alert ingestion, incident lifecycle, query and audit APIs |
| Prometheus | `127.0.0.1:9090` | Scrapes both APIs and evaluates alert rules |
| Alertmanager | `127.0.0.1:9093` | Groups and routes firing/resolved alerts |
| Grafana | `127.0.0.1:3000` | Provisioned booking-service dashboard |
| PostgreSQL | internal only | Booking public schema and isolated incident schema |

## Setup and startup

Requirements are Docker Engine with Compose v2 and optionally GNU Make.

```bash
cp .env.example .env
# Replace all development-only passwords and ALERT_WEBHOOK_TOKEN.
docker compose build
docker compose up -d
docker compose ps
```

Do not commit `.env`. Normal shutdown preserves every named volume:

```bash
docker compose down
```

Never use `docker compose down -v` in normal operation. `make clean` is guarded and refuses to remove local volumes unless the exact explicit confirmation value is supplied after separate approval.

## Alert flow and webhook security

Prometheus scrapes the booking and incident services every 15 seconds and sends evaluated rules to Alertmanager. Alertmanager groups by `alertname`, `service`, and `environment`, waits 10 seconds for a local group, and sends firing and resolved notifications to the internal incident webhook.

Alertmanager uses its standard HTTP Bearer authorization configuration. Compose writes `ALERT_WEBHOOK_TOKEN` to a permission-restricted ephemeral file at runtime; the token is absent from the URL, committed YAML, application logs, and stored payloads. Malformed payloads return 400, missing/invalid authentication returns 401/403, and accepted batches return 202.

Manual lifecycle APIs are deliberately unauthenticated for isolated local development. Authentication and RBAC are mandatory before production use; no fake JWT layer is claimed here. See [docs/alertmanager-integration.md](docs/alertmanager-integration.md).

## Severity and category classification

Priority is a valid alert `severity` label, then centralized alert-name policy, then `INCIDENT_DEFAULT_SEVERITY`.

| Alert | Severity | Category |
| --- | --- | --- |
| BookingServiceDown | critical | availability |
| BookingServiceReadinessFailed | critical | dependency |
| BookingServiceDatabaseErrors | high | database |
| BookingServiceHighErrorRate | warning | errors |
| BookingServiceHighLatency | warning | latency |
| Unknown alert | configured default | unknown |

Classification is deterministic; no AI or predictive logic is used.

## Deduplication and incident identity

Incident numbers use `INC-YYYY-NNNNNN`. A firing alert deduplicates only when fingerprint, service, and environment all match an active incident and its last alert falls within `INCIDENT_DEDUP_WINDOW_SECONDS` (default 300). Deduplication increments occurrence count and persists a new alert event and audit record. Alert name alone never correlates incidents.

With `INCIDENT_AUTO_RESOLVE_ENABLED=true`, a resolved notification resolves the newest matching active incident. When false, it moves to recovered for manual resolution. Duplicate resolved notifications are idempotent no-ops.

## Incident lifecycle

```text
open -> acknowledged -> investigating -> mitigation_in_progress -> recovered -> resolved
open/acknowledged/investigating/mitigation_in_progress -> escalated
open -> suppressed
```

The API exposes explicit actions rather than arbitrary states. Invalid transitions return 409. The first acknowledgement and final resolution timestamps are retained, and every transition is audited. See [docs/incident-lifecycle.md](docs/incident-lifecycle.md).

## Database foundation

The incident-service uses the existing PostgreSQL instance but owns an independent `incident_management` schema and Alembic version table.

- `services`: monitored service catalogue
- `incidents`: human-readable incident and lifecycle state
- `alert_events`: validated sanitized JSONB payload evidence
- `audit_logs`: actor/action/state history
- `incident_comments`: bounded operator notes
- `recovery_attempts`: persistence foundation only; there is no execution logic

See [docs/database-schema.md](docs/database-schema.md).

## Incident API catalogue

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/api/v1/alerts/alertmanager` | Authenticated Alertmanager batch ingestion |
| GET | `/api/v1/incidents` | Filtered, newest-first paginated incidents |
| GET | `/api/v1/incidents/{id}` | Incident, service, events, audit, comments, recovery foundation |
| GET | `/api/v1/incidents/by-number/{number}` | Human-readable lookup |
| POST | `/api/v1/incidents/{id}/acknowledge` | Open to acknowledged |
| POST | `/api/v1/incidents/{id}/investigate` | Acknowledged to investigating |
| POST | `/api/v1/incidents/{id}/start-mitigation` | Investigating to mitigation |
| POST | `/api/v1/incidents/{id}/mark-recovered` | Mitigation to recovered |
| POST | `/api/v1/incidents/{id}/resolve` | Recovered to resolved with summary |
| POST | `/api/v1/incidents/{id}/escalate` | Escalate an eligible active incident |
| POST | `/api/v1/incidents/{id}/comments` | Add bounded plain-text operator comment |
| GET | `/api/v1/incidents/{id}/timeline` | Chronological alert/audit/comment timeline |
| GET | `/api/v1/incidents/statistics/summary` | Counts and mean acknowledgement/resolution durations |
| GET | `/api/v1/services[/{id}]` | Service catalogue |
| GET | `/api/v1/audit-logs` | Filtered audit pagination |

List filters include status, severity, service, category, environment, and ISO-8601 creation bounds. Page size defaults to 20 and is capped at 100. Interactive docs are at `http://localhost:8100/docs`.

## Incident metrics

The incident-service exposes `/metrics` using a private registry:

| Metric | Purpose |
| --- | --- |
| `cloudops_incident_alerts_received_total` | Validated alerts by bounded name/status/severity |
| `cloudops_incident_incidents_created_total` | Created incidents by severity/category |
| `cloudops_incident_incidents_deduplicated_total` | Correlated repeat alerts |
| `cloudops_incident_incident_state_transitions_total` | Controlled state changes |
| `cloudops_incident_webhook_errors_total` | Bounded authentication/validation/processing failures |
| `cloudops_incident_database_errors_total` | Bounded operation/error classification |
| `cloudops_incident_processing_duration_seconds` | Processing latency histogram |
| `cloudops_incident_readiness_status` | Latest database readiness result |
| `cloudops_incident_application_info` | Service/version/environment identity |

Incident IDs, fingerprints, raw payloads, exception messages, tokens, and database URLs are not metric labels.

## Tests and verification

```bash
make test
make incident-test
make prometheus-check
make alertmanager-check
make verify
```

Equivalent test commands:

```bash
docker compose run --rm --no-deps booking-service python -m pytest
docker compose run --rm --no-deps incident-service python -m pytest
```

Useful live checks:

```bash
docker compose ps
curl -i http://localhost:8000/health/ready
curl -i http://localhost:8100/health/ready
curl -i http://localhost:8100/metrics
curl -i http://localhost:9090/-/healthy
curl -i http://localhost:9093/-/healthy
curl -i http://localhost:3000/api/health
docker compose logs --tail 100 incident-service
docker compose logs --tail 100 alertmanager
```

Operational references:

- [Incident management](docs/incident-management.md)
- [Incident lifecycle](docs/incident-lifecycle.md)
- [Alertmanager integration](docs/alertmanager-integration.md)
- [Database schema](docs/database-schema.md)
- [Incident-service-down runbook](docs/runbooks/incident-service-down.md)

## Current limitations

- No automatic L1/L2 diagnostics
- No remediation or recovery execution
- No retry, cooldown, or recovery circuit breaker
- No external notifications
- No authentication/RBAC for manual incident APIs
- Local shared webhook token rather than managed production secrets/TLS
- Database row locking is local PostgreSQL coordination; no cross-system distributed lock
- No host/container exporters or new incident Grafana dashboard
- No cloud deployment, Kubernetes, Terraform, or Ansible
- No Loki or distributed tracing

## Sprint 4 roadmap

Sprint 4 may add controlled L1/L2 diagnostics and policy evaluation. It must preserve this audit boundary and must not infer permission to execute recovery. Recovery verification, notifications, MTTR workflows, and guarded action controls remain later work.
