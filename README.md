# CloudOps Sentinel

CloudOps Sentinel is a travel-domain SRE platform for monitoring, incident triage, deterministic diagnostics, and controlled local recovery. Sprint 5 adds persistent orchestration, bounded retries, cooldown, a service lock, circuit breaker, maintenance mode, escalation, notifications, and reliability measurements around the one allowlisted booking restart.

## Sprint 5 architecture

```text
booking-service -> PostgreSQL
       |
       v
   Prometheus -> Alertmanager -> incident-service -> incident_management schema
       |                              |       |
       v                              |       +-> diagnostic checks/classifier/policies
    Grafana                           |
                                      +-> orchestration state -> PostgreSQL
                                      |        |
                                      |        +-> lock/retry/cooldown/circuit
                                      |        +-> notifications/reliability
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
| Grafana | `127.0.0.1:3000` | Provisioned booking and incident-recovery dashboards |
| PostgreSQL | Internal only | Booking public schema and isolated incident schema |
| recovery-agent | Internal only | Bounded container evidence and one booking restart action |

See [architecture](docs/architecture.md) for trust boundaries and data flow.

## Recovery orchestration and safety controls

Only a critical `BookingServiceDown` with high-confidence `booking_service_unavailable` evidence, an enabled low-risk restart policy, both automatic flags, a ready agent, and every persisted safety check can recover automatically. Database, CPU/load, latency, error-rate, readiness, recovery-system, unknown, medium/high-risk, maintenance, open-circuit, cooldown, lock, and exhausted-retry cases do not restart.

The PostgreSQL `service_recovery_state` row serializes recovery for `booking-service + environment`. A bounded TTL prevents stale ownership. Every actual restart starts cooldown. Failed verification schedules at most three persisted retries with bounded backoff; an explicit endpoint processes one due retry without an in-process loop. Three consecutive failures open the circuit; reset time permits one half-open test. Maintenance blocks both automatic orchestration and the legacy manual restart.

Success requires the fixed verification profile and moves an incident to `recovered`, never `resolved`. Retry exhaustion, circuit opening, unavailable agent, repeated/database failure, critical undetermined evidence, maintenance blocking, and stuck orchestration escalate. See [orchestration](docs/recovery-orchestration.md), [automatic recovery](docs/automatic-recovery.md), [retry policy](docs/retry-policy.md), [circuit breaker](docs/circuit-breaker.md), and [maintenance mode](docs/maintenance-mode.md).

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
| POST | `/api/v1/incidents/{id}/orchestrate` | Evaluate and run one explicit orchestration |
| GET | `/api/v1/incidents/{id}/orchestrations` | Paginated orchestration history |
| GET | `/api/v1/recovery-orchestrations/{id}` | Orchestration, eligibility, retry, and attempt detail |
| POST | `/api/v1/recovery-orchestrations/{id}/process-retry` | Process one persisted due retry |
| GET | `/api/v1/recovery-state/booking-service` | Circuit, cooldown, maintenance, and lock state |
| POST | `/api/v1/recovery-state/booking-service/reset-circuit` | Audited development-only reset |
| GET/POST | `/api/v1/recovery-state/booking-service/maintenance` | Read/change maintenance state |
| GET | `/api/v1/reliability/summary` | Aggregate reliability measures and rates |
| GET | `/api/v1/reliability/incidents/{id}` | Incident MTTD/MTTA/MTTR/recovery duration |
| GET | `/api/v1/notifications` | Filtered, paginated durable notifications |
| GET | `/api/v1/services[/{id}]` | Service catalogue |
| GET | `/api/v1/audit-logs` | Filtered audit pagination |

Interactive incident-service documentation is at `http://localhost:8100/docs`. Manual host-facing APIs are deliberately unauthenticated for this isolated local environment; production requires authentication/RBAC/TLS.

## Data model

Sprint 5 adds `recovery_orchestrations`, `service_recovery_state`, `notifications`, and `reliability_measurements`, plus an optional attempt-to-orchestration reference. Migration `20260713_0003` extends the incident-owned schema without altering booking data or earlier migrations.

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
| `cloudops_incident_recovery_orchestrations_total` | trigger_type, result |
| `cloudops_incident_recovery_eligibility_total` | result, reason |
| `cloudops_incident_recovery_retries_total` | result |
| `cloudops_incident_recovery_lock_events_total` | result |
| `cloudops_incident_recovery_circuit_state` | service, environment, state |
| `cloudops_incident_recovery_cooldown_active` | service, environment |
| `cloudops_incident_maintenance_mode` | service, environment |
| `cloudops_incident_recovery_success_rate` | service, environment |
| `cloudops_incident_mttd_seconds`, `mtta`, `mttr` | service, severity |
| `cloudops_incident_notifications_total` | channel, event_type, result |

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
make orchestration-test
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
- [Recovery circuit open](docs/runbooks/recovery-circuit-open.md)
- [Retries exhausted](docs/runbooks/retries-exhausted.md)
- [Recovery orchestration failed](docs/runbooks/recovery-orchestration-failed.md)
- [Critical incident not recovered](docs/runbooks/critical-incident-not-recovered.md)
- [Maintenance blocked recovery](docs/runbooks/maintenance-mode-blocked-recovery.md)
- [Recovery lock contention](docs/runbooks/recovery-lock-contention.md)
- Existing alert and incident runbooks remain applicable.

## Honest limitations and Sprint 6

- FastAPI background tasks are a local handoff, not a distributed durable queue
- PostgreSQL logical locking coordinates this single-host design, not multiple regions
- Email is a persistence/logging stub; webhook delivery is optional and bounded
- No production authentication/RBAC/TLS for host-facing manual APIs
- Local shared secrets rather than a managed secret store
- Docker socket access is isolated to recovery-agent but remains a powerful single-host trust boundary
- In-memory agent replay cache; durable idempotency is enforced by incident-service/PostgreSQL
- Local single-host Compose design; no cloud, Kubernetes, Terraform, or Ansible deployment
- No AI/ML diagnosis, arbitrary command execution, shell access, Loki, or distributed tracing

Sprint 6 may add CI/CD, security scanning, GitHub/demo polish, and final portfolio documentation. It is not implemented here.
