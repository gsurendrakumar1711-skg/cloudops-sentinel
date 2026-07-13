# CloudOps Sentinel

CloudOps Sentinel is a travel-domain Site Reliability Engineering platform for service monitoring, incident diagnostics, and future controlled recovery. Sprint 2 keeps the Day 1 FastAPI/PostgreSQL booking workload and adds a complete local application-observability foundation: Prometheus metrics and rules, request correlation, structured access logs, bounded failure demonstrations, an automatically provisioned Grafana dashboard, runbooks, and automated tests.

## Architecture

```text
Client -> booking-service (FastAPI / SQLAlchemy) -> PostgreSQL
                    |
                    +-- /metrics -> Prometheus -> Grafana
                                      |
                                      +-- local pending/firing alert rules
```

Prometheus evaluates rules locally; Alertmanager is planned for Sprint 3. See [docs/architecture.md](docs/architecture.md) for boundaries and data flow.

| Service | Host port | Purpose |
| --- | ---: | --- |
| booking-service | 8000 | Booking API, health, metrics, and local-only simulations |
| Prometheus | 9090 | Metrics storage, queries, targets, and local alert evaluation |
| Grafana | 3000 | Automatically provisioned booking-service dashboard |
| PostgreSQL | internal only | Persistent booking database |

The services use the named `cloudops_sentinel_network`. PostgreSQL, Prometheus, and Grafana data remain in named volumes after `docker compose down`.

## Prerequisites and setup

- Docker Engine with Docker Compose v2
- GNU Make (optional convenience wrapper)
- Python 3.12 (only for host-based unit tests)

Create a local environment file and replace the example development credentials:

```bash
cp .env.example .env
```

Never commit `.env`, real credentials, tokens, or production database URLs. `SIMULATION_ENABLED=true` is appropriate only for an isolated local demonstration; production should set it to `false`.

For a host Python environment:

```bash
python -m venv .venv
source .venv/bin/activate  # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r services/booking-service/requirements.txt
python -m pytest services/booking-service
```

## Start and use the platform

```bash
docker compose build
docker compose up -d
docker compose ps
```

Open:

- Booking API docs: `http://localhost:8000/docs`
- Prometheus targets: `http://localhost:9090/targets`
- Prometheus rules: `http://localhost:9090/rules`
- Grafana: `http://localhost:3000`

Grafana uses `GRAFANA_ADMIN_USER` and `GRAFANA_ADMIN_PASSWORD` from `.env`. The examples are `admin` and `change-me-local-only`; change them for local use. No manual data-source or dashboard setup is required.

Stop services without deleting data:

```bash
docker compose down
```

`make clean` explicitly removes local named volumes and should be used only when their data is no longer needed. Normal `down` does not remove volumes.

## Application endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/health/live` | Confirms the application process is serving |
| GET | `/health/ready` | Runs a real lightweight PostgreSQL check; returns 503 on failure |
| GET | `/metrics` | Prometheus text exposition |
| GET | `/api/bookings` | Lists bookings newest first |
| POST | `/api/bookings` | Validates and creates a booking |

Example:

```bash
curl -X POST http://localhost:8000/api/bookings \
  -H "Content-Type: application/json" \
  -H "X-Request-ID: local-demo-001" \
  -d '{"passenger_name":"Ada Lovelace","flight_number":"AI101","origin":"DEL","destination":"LHR","booking_status":"confirmed"}'
```

## Metrics catalogue

All custom metrics use the `cloudops_booking_` prefix and bounded labels. Dynamic request values, SQL, exception messages, credentials, request bodies, and raw paths are not metric labels.

| Metric | Type | Labels / meaning |
| --- | --- | --- |
| `cloudops_booking_http_requests_total` | Counter | method, normalized route, status code |
| `cloudops_booking_http_request_duration_seconds` | Histogram | method and normalized route |
| `cloudops_booking_http_requests_in_progress` | Gauge | active requests by method and normalized route |
| `cloudops_booking_operations_total` | Counter | create/list result |
| `cloudops_booking_database_operation_duration_seconds` | Histogram | predefined database operation |
| `cloudops_booking_database_errors_total` | Counter | predefined operation and bounded error type |
| `cloudops_booking_readiness_status` | Gauge | 1 after successful readiness; 0 after failure |
| `cloudops_booking_application_info` | Gauge | service, version, environment; constant value 1 |
| `cloudops_booking_simulation_events_total` | Counter | bounded simulation type and lifecycle result |

Prometheus scrapes `/metrics` every 15 seconds and evaluates rules every 15 seconds.

## Request IDs and structured logs

The middleware accepts a non-empty `X-Request-ID` containing only letters, numbers, `.`, `_`, `:`, or `-`, up to 128 characters. Missing or invalid values are replaced with a UUID, and every response includes `X-Request-ID`. A `contextvars` value prevents request context from leaking between concurrent requests.

Exactly one JSON access event is emitted per completed request with timestamp, level, logger, message, request ID, method, normalized route, raw path, status, duration, client host, service, version, and environment. Raw paths are allowed in logs but not metric labels. Bodies, authorization headers, passwords, tokens, credentials, and database URLs are never logged. Uvicorn access logs are disabled to avoid duplicates.

## Controlled local failure simulations

> **Safety warning:** These endpoints exist only for controlled local reliability demonstrations. Do not publicly expose them in production. Set `SIMULATION_ENABLED=false` in production; every simulation route then returns 404.

| Method | Path | Bounds and behavior |
| --- | --- | --- |
| POST | `/simulation/latency` | `delay_ms` 100–10000; delays only its own async request |
| POST | `/simulation/http-error` | returns only 500, 502, 503, or 504 |
| POST | `/simulation/database-check` | read-only SQLAlchemy `SELECT 1` |
| POST | `/simulation/cpu` | 1–15 seconds, 10–80%; bounded daemon worker thread |
| GET | `/simulation/status` | current process-local CPU simulation state |

Only one CPU simulation can run in a process. Conflicts return 409. The work ends automatically and never uses shell commands, subprocesses, container controls, process termination, host changes, arbitrary file access, or data deletion. The lock is in-process; multiple replicas would require a distributed lock.

Examples:

```bash
curl -X POST http://localhost:8000/simulation/latency -H "Content-Type: application/json" -d '{"delay_ms":1200}'
curl -X POST http://localhost:8000/simulation/http-error -H "Content-Type: application/json" -d '{"status_code":503}'
curl -X POST http://localhost:8000/simulation/database-check
curl -X POST http://localhost:8000/simulation/cpu -H "Content-Type: application/json" -d '{"duration_seconds":2,"intensity_percent":20}'
curl http://localhost:8000/simulation/status
```

## Grafana dashboard

Grafana provisions the Prometheus data source and **CloudOps Sentinel — Booking Service Overview** dashboard at startup. Its 16 panels cover availability, readiness, overall/2xx/4xx/5xx traffic, p50/p95/p99 latency, in-progress requests, create/list operations, database error rate, database p95 latency, simulations, and recent volume by normalized route. The default range is six hours with a 15-second refresh. It intentionally contains no host or container CPU/memory panels because those exporters are outside this sprint.

## Alert rules and runbooks

Local thresholds are intentionally short enough for demonstrations. Production deployments should tune durations using real traffic and error-budget data, especially the 30-second availability/readiness windows.

| Alert | Local condition | Runbook |
| --- | --- | --- |
| BookingServiceDown | scrape target down for 30 seconds | [booking-service-down.md](docs/runbooks/booking-service-down.md) |
| BookingServiceHighErrorRate | 5xx ratio over 10% for 1 minute | [high-error-rate.md](docs/runbooks/high-error-rate.md) |
| BookingServiceHighLatency | p95 over 1 second for 1 minute | [high-latency.md](docs/runbooks/high-latency.md) |
| BookingServiceReadinessFailed | readiness gauge 0 for 30 seconds | [readiness-failed.md](docs/runbooks/readiness-failed.md) |
| BookingServiceDatabaseErrors | database errors in a five-minute window | [database-errors.md](docs/runbooks/database-errors.md) |

Validate configuration and rules with the exact pinned Prometheus image:

```bash
make prometheus-check
```

## Tests and verification

Unit tests use an isolated in-memory SQLite database and do not require PostgreSQL or internet access after the image is built:

```bash
make test
# equivalent
docker compose run --rm --no-deps booking-service python -m pytest
```

Static and integration checks:

```bash
docker compose config --quiet
make prometheus-check
make verify
docker compose build
docker compose up -d
docker compose ps
curl -i http://localhost:8000/health/live
curl -i http://localhost:8000/health/ready
curl -i http://localhost:8000/metrics
curl -s http://localhost:9090/api/v1/targets
curl -s http://localhost:3000/api/health
docker compose logs --tail 100 booking-service
docker compose down
docker compose ps
docker volume ls
```

Never use `docker compose down -v` during normal operation.

## Troubleshooting

- **Booking service unhealthy:** inspect `docker compose logs --tail 100 booking-service` and `postgres`, then check both health endpoints.
- **Prometheus target down:** verify the booking service is healthy, `/metrics` is reachable, and both services share `cloudops_sentinel_network`.
- **Rules not loaded:** run `make prometheus-check`, then inspect Prometheus logs and `http://localhost:9090/rules`.
- **Grafana dashboard missing:** inspect Grafana provisioning logs, confirm the dashboard JSON is mounted, and query `/api/search?query=CloudOps` with local credentials.
- **Port already used:** change `BOOKING_SERVICE_PORT`, `PROMETHEUS_PORT`, or `GRAFANA_PORT` in `.env`.
- **Simulation routes return 404:** confirm this is an isolated local environment before setting `SIMULATION_ENABLED=true`.

## Current limitations

- No Alertmanager or notifications yet
- No incident-management API or incident database tables yet
- No automated recovery or container restart actions yet
- Simulation locking is in-process and single-instance
- No host/container CPU or memory monitoring yet
- No cloud deployment, Terraform, Ansible, or Kubernetes yet
- No distributed tracing, Loki, or external exporters yet

## Planned Sprint 3 scope

Sprint 3 may add Alertmanager, incident-management persistence/API, controlled L1/L2 diagnostics, notifications, and carefully governed recovery workflows. Those features are not implemented or claimed in Sprint 2.
