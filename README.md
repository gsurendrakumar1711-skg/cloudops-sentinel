# CloudOps Sentinel

CloudOps Sentinel is a travel-domain SRE platform for monitoring, incident triage, deterministic diagnostics, and controlled local recovery. Sprint 4 connects durable incidents to L1 evidence, L2 probable-cause rules, recovery-policy selection, one manually approved allowlisted restart, post-action verification, and an updated audit timeline.

## Sprint 4 architecture

```text
booking-service -> PostgreSQL
       |
       v
   Prometheus -> Alertmanager -> incident-service -> incident_management schema
       |                              |       |
       v                              |       +-> diagnostic checks/classifier/policies
    Grafana                           |
                                      +-> recovery-agent -> Docker Engine
                                              |
                                              +-> booking-service only
```

The platform has seven Compose services:

| Service | Local endpoint | Purpose |
| --- | --- | --- |
| booking-service | `127.0.0.1:8000` | Booking workload, health, metrics, controlled simulation |
| incident-service | `127.0.0.1:8100` | Alert ingestion, incident lifecycle, diagnostics, policy and recovery APIs |
| Prometheus | `127.0.0.1:9090` | Scrapes booking, incident, and recovery-agent metrics and evaluates rules |
| Alertmanager | `127.0.0.1:9093` | Groups and routes firing/resolved alerts |
| Grafana | `127.0.0.1:3000` | Provisioned booking dashboard |
| PostgreSQL | Internal only | Booking public schema and isolated incident schema |
| recovery-agent | Internal only | Bounded container evidence and one booking restart action |

See [architecture](docs/architecture.md) for trust boundaries and data flow.

## Setup and safe operation

Requirements are Docker Engine with Compose v2 and optionally GNU Make.

```bash
cp .env.example .env
# Replace development-only passwords, ALERT_WEBHOOK_TOKEN, and RECOVERY_AGENT_TOKEN.
docker compose config --quiet
docker compose build
docker compose up -d
docker compose ps
```

Do not commit `.env`. Normal shutdown preserves every named volume:

```bash
docker compose down
```

Never use `docker compose down -v` in normal operation. Do not prune/remove volumes, containers, systems, or images as part of diagnostics. `make clean` remains explicitly guarded and is not called by any normal target.

## Incident and diagnostic flow

Alertmanager sends an authenticated Bearer webhook over the internal network. The service validates and sanitizes it, classifies severity/category, deduplicates on fingerprint/service/environment within a bounded window, stores an alert event, and writes audit history.

An operator then explicitly starts an `l1`, `l2`, or `combined` diagnostic run. The engine persists all check results and uses centralized rules to report a *probable cause* and confidence. It never uses AI and never claims a guaranteed root cause.

L1 covers:

- Booking liveness, readiness, metrics, and read-only booking-list access
- Incident database `SELECT 1` and booking database-dependency signal
- DNS and TCP checks for booking, PostgreSQL, Prometheus, and Alertmanager
- Recovery-agent container/resource evidence with bounded redacted logs
- Recent incident events/transitions and safe configuration-presence booleans
- Bounded Prometheus request, 5xx, and traffic signals

L2 rules classify booking unavailable, database dependency failure, application error pattern, resource pressure/load, legitimate high load, repeated application failure, or undetermined evidence. See [diagnostics](docs/diagnostics.md).

## Recovery-policy design

The seeded catalogue maps exact probable cause/category evidence to a fixed action:

| Probable cause | Action | Safety decision |
| --- | --- | --- |
| `booking_service_unavailable` | `restart_booking_service` | One low-risk local restart; explicit approval required |
| `database_dependency_failure` | `no_action` | Escalate the dependency; never restart booking blindly |
| `legitimate_high_load` | `collect_evidence` | Recommend capacity investigation; no restart |
| `resource_pressure_or_load` | `collect_evidence` | Investigate latency/resources; no restart |
| `repeated_application_failure` | `escalate` | Preserve evidence; no repeated restart |

Recommendation is read-only. Disabled and mismatched policies cannot execute. Non-restart actions create an auditable skipped attempt without contacting recovery-agent. See [recovery policies](docs/recovery-policies.md).

## Recovery-agent security boundary

Only the dedicated recovery-agent mounts the Docker socket. It has no published host port, is not privileged, uses `no-new-privileges` and a read-only root filesystem, and authenticates protected internal calls. It finds exactly one booking container using fixed Compose project/service labels.

Its only protected operations are a fixed booking diagnostic and a fixed booking restart. There is no request target, command, executable, shell, exec, kill, delete, remove, prune, image, volume, network, or arbitrary restart API. Evidence excludes environment variables, mounts, labels, auth data, full inspect data, and unbounded logs. See [recovery-agent design](docs/recovery-agent.md).

## Manual recovery and idempotency

The operator reviews diagnostics and a recommendation before posting a recovery attempt. Approval is mandatory for restart. Incident-service durably stores the attempt and precheck before the one agent call. A globally unique bounded idempotency key prevents a duplicate execution; the agent also has a bounded local replay cache. There is no retry loop.

After one configured startup grace interval, incident-service performs one post-recovery verification pass. It requires the container running, liveness, readiness, metrics, and read-only booking access. Success marks the attempt `succeeded` and moves an eligible incident to `recovered`, never directly to `resolved`. Failure marks the attempt `failed`, keeps the incident active, and recommends escalation. Synthetic booking creation is off by default.

See [manual recovery](docs/manual-recovery.md) and [verification](docs/verification.md).

## API catalogue

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/api/v1/alerts/alertmanager` | Authenticated Alertmanager batch ingestion |
| GET | `/api/v1/incidents` | Filtered, newest-first incidents |
| GET | `/api/v1/incidents/{id}` | Incident plus evidence, audit, diagnostics, and attempts |
| GET | `/api/v1/incidents/{id}/timeline` | Chronological alert/audit/comment/diagnostic/recovery timeline |
| POST | `/api/v1/incidents/{id}/acknowledge` | Open to acknowledged |
| POST | `/api/v1/incidents/{id}/investigate` | Acknowledged to investigating |
| POST | `/api/v1/incidents/{id}/start-mitigation` | Investigating to mitigation |
| POST | `/api/v1/incidents/{id}/mark-recovered` | Manual lifecycle transition |
| POST | `/api/v1/incidents/{id}/resolve` | Recovered to resolved with summary |
| POST | `/api/v1/incidents/{id}/escalate` | Escalate an eligible incident |
| POST | `/api/v1/incidents/{id}/comments` | Add a bounded operator comment |
| POST | `/api/v1/incidents/{id}/diagnostics` | Run and persist explicit diagnostics |
| GET | `/api/v1/incidents/{id}/diagnostics` | List newest diagnostic runs |
| GET | `/api/v1/incidents/{id}/diagnostics/{run_id}` | Full diagnostic report and checks |
| GET | `/api/v1/diagnostic-checks/{check_id}` | One persisted check |
| GET | `/api/v1/recovery-policies` | List fixed policies |
| GET | `/api/v1/recovery-policies/recommend` | Read-only deterministic recommendation |
| POST | `/api/v1/incidents/{id}/recovery-attempts` | Create one controlled manual attempt |
| GET | `/api/v1/services[/{id}]` | Service catalogue |
| GET | `/api/v1/audit-logs` | Filtered audit pagination |

Interactive incident-service documentation is at `http://localhost:8100/docs`. Manual host-facing APIs are deliberately unauthenticated for this isolated local environment; production requires authentication/RBAC/TLS.

## Data model

The incident-service owns PostgreSQL schema `incident_management` and a separate Alembic version table. Sprint 4 adds `diagnostic_runs`, `diagnostic_checks`, and `recovery_policies`, and enriches `recovery_attempts` with policy/diagnostic references, request identity, idempotency, bounded execution evidence, and failure detail. Existing Sprint 1–3 migrations and booking schema remain unchanged. See [database schema](docs/database-schema.md).

## Metrics catalogue

Incident-service keeps its existing alert, lifecycle, database, readiness, duration, and application-info metrics and adds:

| Metric | Controlled labels |
| --- | --- |
| `cloudops_incident_diagnostic_runs_total` | level, status |
| `cloudops_incident_diagnostic_checks_total` | category, status |
| `cloudops_incident_probable_causes_total` | probable_cause, confidence |
| `cloudops_incident_recovery_policy_recommendations_total` | action_type, risk_level |
| `cloudops_incident_recovery_attempts_total` | action_type, status |
| `cloudops_incident_recovery_duration_seconds` | action_type |
| `cloudops_incident_verification_checks_total` | check_name, status |

Recovery-agent provides:

| Metric | Controlled labels |
| --- | --- |
| `cloudops_recovery_agent_actions_total` | action, result |
| `cloudops_recovery_agent_action_duration_seconds` | action |
| `cloudops_recovery_agent_application_info` | service, version, environment |

Incident IDs, fingerprints, raw exceptions, tokens, URLs, and user input are not labels.

## Tests and validation

```bash
make test
make incident-test
make diagnostics-test
make recovery-agent-test
make prometheus-check
make alertmanager-check
make verify
make smoke-test
```

Equivalent service tests:

```bash
docker compose run --rm --no-deps booking-service python -m pytest
docker compose run --rm --no-deps incident-service python -m pytest
docker compose run --rm --no-deps recovery-agent python -m pytest
```

Safe live inspection:

```bash
docker compose ps
curl --fail http://localhost:8000/health/ready
curl --fail http://localhost:8100/health/ready
docker compose exec -T recovery-agent python -c "import urllib.request; urllib.request.urlopen('http://localhost:8200/health/ready', timeout=3)"
curl --fail http://localhost:9090/-/healthy
curl --fail http://localhost:9093/-/healthy
curl --fail http://localhost:3000/api/health
docker compose logs --tail 100 incident-service
docker compose logs --tail 100 recovery-agent
```

## Runbooks

- [Booking container unavailable](docs/runbooks/booking-container-unavailable.md)
- [Database dependency failure](docs/runbooks/database-dependency-failure.md)
- [High CPU/load](docs/runbooks/high-cpu-load.md)
- [Repeated application failure](docs/runbooks/repeated-application-failure.md)
- [Recovery-agent down](docs/runbooks/recovery-agent-down.md)
- Existing alert and incident runbooks remain applicable.

## Honest limitations and Sprint 5

- No alert-triggered or background automatic remediation
- No retries, cooldown, circuit breaker, distributed lock, or maintenance mode
- No notifications or automatic escalation workflow
- No production authentication/RBAC/TLS for host-facing manual APIs
- Local shared secrets rather than a managed secret store
- Docker socket access is isolated to recovery-agent but remains a powerful single-host trust boundary
- In-memory agent replay cache; durable idempotency is enforced by incident-service/PostgreSQL
- Local single-host Compose design; no cloud, Kubernetes, Terraform, or Ansible deployment
- No AI/ML diagnosis, arbitrary command execution, shell access, Loki, or distributed tracing

Sprint 5 may add explicitly designed recovery safety controls, persistent coordination, retries/cooldowns/circuit breaking, notifications, escalation, and MTTR reporting. None is pre-implemented in Sprint 4.
