# CloudOps Sentinel

**Travel-domain monitoring, incident diagnostics, recovery orchestration, and reliability evidence in one reproducible local platform.**

CloudOps Sentinel surrounds a FastAPI booking workload with the reliability loop an SRE team needs: health and telemetry, Prometheus alerting, authenticated incident ingestion, durable correlation and audit history, deterministic diagnostics, policy-gated recovery, verification, and measurable outcomes. The platform runs as seven Docker Compose services and is deliberately bounded for a developer workstation.

> This is a portfolio-quality local SRE system, not a production-ready control plane. It does not claim production TLS, RBAC, managed secrets, HA, cloud deployment, or unrestricted remediation.

## Why this project exists

A travel booking outage is time-sensitive, but “restart it” is not a safe diagnosis. A database failure, legitimate traffic spike, or repeated application defect can be made worse by blind remediation. CloudOps Sentinel demonstrates a safer pattern:

1. detect a symptom;
2. persist and correlate the incident;
3. gather bounded evidence;
4. classify a probable cause deterministically;
5. select an allowlisted policy;
6. enforce approval, idempotency, lock, cooldown, retry, circuit, and maintenance boundaries;
7. verify recovery before changing incident state;
8. retain audit, notification, and reliability evidence.

## Key capabilities

- Booking create/list APIs with PostgreSQL and forward Alembic migrations
- Liveness, dependency-aware readiness, structured JSON logs, and request correlation IDs
- Controlled Prometheus metrics, 11 alert rules, authenticated Alertmanager delivery, and two Grafana dashboards
- Incident creation, exact active-lifecycle alert correlation, resolved delivery, controlled escalation resolution, comments, statistics, and audit timeline
- Deterministic L1 application/database/network/container/business/configuration evidence
- Deterministic L2 probable-cause classification with confidence and safe recommendations
- Fixed recovery policy catalogue and a separate internal recovery-agent boundary
- Explicit manual approval and narrowly eligible automatic recovery
- Durable idempotency, PostgreSQL lock TTL, cooldown, bounded retries, closed/open/half-open circuit breaker, and maintenance mode
- Mandatory post-recovery checks, escalation, persisted notifications, and MTTD/MTTA/MTTR/recovery measurements
- 182 service tests plus repository, observability, smoke, and full verification scripts
- GitHub Actions gates for tests, Compose, Ruff, Bandit, Gitleaks, pip-audit, Trivy, and final status aggregation

## Architecture

```mermaid
flowchart LR
    client["Travel client"] --> booking["booking-service"]
    booking --> postgres[("PostgreSQL")]
    prometheus["Prometheus"] --> booking
    prometheus --> incident["incident-service"]
    prometheus --> agent["recovery-agent"]
    prometheus --> alertmanager["Alertmanager"]
    alertmanager -->|"Authenticated webhook"| incident
    incident --> postgres
    incident -->|"Fixed internal API"| agent
    agent -->|"One label-filtered restart"| docker["Docker Engine"]
    grafana["Grafana"] --> prometheus
    operator["SRE / operator"] --> incident
    operator --> grafana
```

See [docs/architecture.md](docs/architecture.md) for six GitHub Mermaid diagrams covering system context, containers, alert-to-recovery sequence, incident lifecycle, recovery state machine, and CI.

## Technology stack

| Layer | Technology |
| --- | --- |
| APIs | Python 3.12, FastAPI, Pydantic |
| Persistence | PostgreSQL 16, SQLAlchemy 2, Alembic |
| Monitoring | Prometheus 3, Alertmanager, prometheus-client |
| Visualization | Grafana 13 with provisioned dashboards/data source |
| Runtime | Docker Engine and Docker Compose v2 |
| Tests | pytest, HTTPX TestClient, SQLite isolation, pytest-cov in CI |
| Quality/security | Ruff, Bandit, Gitleaks, pip-audit, Trivy |
| Delivery | GitHub Actions on hosted runners |

## Services and URLs

| Service | Local URL | Role |
| --- | --- | --- |
| booking-service | `http://127.0.0.1:8000` | Booking API, health, metrics, bounded simulation |
| incident-service | `http://127.0.0.1:8100` | Alerts, incidents, diagnostics, policy, recovery, reliability |
| Prometheus | `http://127.0.0.1:9090` | Scraping, PromQL, alert evaluation |
| Alertmanager | `http://127.0.0.1:9093` | Alert grouping/routing |
| Grafana | `http://127.0.0.1:3000` | Booking and incident/recovery dashboards |
| PostgreSQL | Internal only | Booking public schema and `incident_management` schema |
| recovery-agent | Internal only | Fixed booking evidence/restart API |

Useful pages:

- Booking Swagger: `http://localhost:8000/docs`
- Incident Swagger: `http://localhost:8100/docs`
- Prometheus targets: `http://localhost:9090/targets`
- Prometheus rules: `http://localhost:9090/rules`
- Booking dashboard: `http://localhost:3000/d/cloudops-booking-overview`
- Recovery dashboard: `http://localhost:3000/d/cloudops-incident-recovery`

## Safety design

Recovery is intentionally not generic. Only recovery-agent mounts the Docker socket. It has no published port, is not privileged, drops all capabilities, uses `no-new-privileges` and a read-only filesystem, authenticates protected requests, and identifies exactly one booking container using fixed Compose labels. It exposes no request parameter for a target, command, executable, signal, image, volume, or network.

Booking-service and incident-service run as a non-root user in read-only, capability-free containers. Runtime images omit test dependencies/sources. Published interfaces bind only to loopback. PostgreSQL and recovery-agent remain private. Logs and PIDs are bounded.

Policy recommendation cannot execute. Database dependency, high CPU/load, latency, error-rate, repeated application failure, undetermined evidence, medium/high risk, disabled policy, maintenance, open circuit, cooldown, lock contention, exhausted retry, or unavailable agent cannot restart booking-service. Successful recovery requires container, liveness, readiness, metrics, and read-only booking checks and moves an incident to `recovered`, never directly to `resolved`.

## Quick start

Requirements: Docker Desktop/Engine with Compose v2. GNU Make is optional. Python 3.12 is needed for host-side validators; install the pinned quality tools into a local virtual environment.

PowerShell:

```powershell
Set-Location D:\cloudops-sentinel
Copy-Item .env.example .env
# Replace every placeholder in .env. Never commit or print it.
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --requirement requirements-ci.txt
docker compose config --quiet
docker compose build
docker compose up -d
docker compose ps
```

Bash equivalent:

```bash
cp .env.example .env
python3.12 -m venv .venv
.venv/bin/python -m pip install --requirement requirements-ci.txt
docker compose config --quiet
docker compose build
docker compose up -d
docker compose ps
```

Safe shutdown preserves bookings, incidents, and observability data:

```bash
docker compose down
```

Never use `docker compose down -v` for normal operation or verification. Never prune/remove Docker volumes or use destructive Git cleanup to reset this project.

## Reproducible validation

Use `.venv\Scripts\python.exe` as `PYTHON` on Windows if `python` does not contain the pinned CI tools.

| Command | Validation |
| --- | --- |
| `make validate-repository` | Required files, tracked-file hygiene, Python/YAML/JSON syntax, whitespace, Compose |
| `make lint` | Ruff correctness and maintainability rules across Python code |
| `make format-check` | Ruff format check for the new Sprint 6 scripts without rewriting stable legacy modules |
| `make static-security` | Bandit medium/high application and script findings |
| `make secret-scan` | Gitleaks full Git history with redacted output |
| `make dependency-audit` | pip-audit for all three runtime requirement files |
| `make container-scan` | Build three runtime images and scan exported archives for OS/library HIGH/CRITICAL findings |
| `make validate-observability` | Structural validator plus Prometheus and Alertmanager native tools |
| `make test-all` | Three isolated multi-stage test images; 165 tests |
| `make ci-local` | Repository, code, security, dependency, observability, Compose, and test gates |
| `make e2e-smoke` | Guarded seven-service startup/core checks/safe shutdown |
| `make e2e-full` | Smoke plus live booking/incident/diagnostic and deterministic recovery safety matrix |
| `make release-check` | Full local CI-equivalent gate except image/E2E scans |
| `make verify-all` | Release gate, Trivy, and full E2E |

`make container-scan` and GitHub Actions use the immutable, digest-pinned `aquasec/trivy:0.72.0` image against exported archives; the scanner never receives the Docker socket. `make secret-scan`, `prometheus-check`, and `alertmanager-check` use digest-pinned Docker tools as well.

Direct script commands:

```bash
python scripts/validate_repository.py
python scripts/validate_observability.py
python scripts/audit_dependencies.py --output-dir artifacts/dependency-audit
python scripts/e2e_verify.py --smoke
python scripts/e2e_verify.py --full
```

## Test evidence

The baseline and final service suites contain:

| Suite | Tests |
| --- | ---: |
| booking-service | 39 |
| incident-service | 120 |
| recovery-agent | 6 |
| **Total** | **165** |

CI creates JUnit XML and coverage XML/terminal reports for each suite. Coverage is recorded as evidence without an invented pass threshold. The [final verification matrix](docs/final-verification-matrix.md) records module-level results, and [final validation evidence](docs/final-validation-evidence.md) records the exact local gates and remaining external evidence.

## Demo scenarios

The [step-by-step demo guide](docs/demo-guide.md) covers:

1. startup and seven-service health;
2. booking creation;
3. dashboards, Prometheus, and Alertmanager;
4. safe synthetic incident creation and deduplication;
5. L1/L2 diagnostics and policy selection;
6. explicitly approved manual recovery;
7. narrowly eligible automatic recovery;
8. cooldown, maintenance, high-load no-restart, circuit, notifications, and reliability;
9. safe shutdown and volume preservation.

The guarded full E2E combines live non-destructive API/observability checks with deterministic test-backed recovery scenarios. It does not corrupt PostgreSQL, delete containers/volumes, or force repeated live failures.

## Project structure

```text
.
|-- .github/workflows/ci.yml
|-- docker-compose.yml
|-- Makefile
|-- pyproject.toml
|-- requirements-ci.txt
|-- scripts/
|   |-- audit_dependencies.py
|   |-- e2e_verify.py
|   |-- validate_observability.py
|   `-- validate_repository.py
|-- services/
|   |-- booking-service/
|   |-- incident-service/
|   `-- recovery-agent/
|-- observability/
|   |-- prometheus/
|   |-- alertmanager/
|   `-- grafana/
`-- docs/
    |-- runbooks/
    |-- architecture.md
    |-- demo-guide.md
    |-- security.md
    |-- production-readiness.md
    `-- final-verification-matrix.md
```

## API overview

Booking-service exposes `GET/POST /api/bookings`, `/health/live`, `/health/ready`, `/metrics`, and bounded development simulation routes.

Incident-service groups its API under `/api/v1`:

- `/alerts/alertmanager` for authenticated webhook batches;
- `/incidents`, controlled lifecycle actions, comments, timeline, statistics;
- `/incidents/{id}/diagnostics` and `/diagnostic-checks/{id}`;
- `/recovery-policies` and read-only recommendation;
- `/incidents/{id}/recovery-attempts` for the legacy explicit manual boundary;
- `/incidents/{id}/orchestrate`, orchestration history, and due-retry processing;
- `/recovery-state/booking-service` for circuit/cooldown/lock/maintenance;
- `/notifications` and `/reliability`.

The complete interactive catalogue is available in incident Swagger. Host-facing manual routes are unauthenticated only for isolated local development; they require real identity/RBAC/TLS before shared use.

## Observability and incident lifecycle

Prometheus scrapes the three application services every 15 seconds. Rules cover booking down, error rate, latency, readiness, database errors, recovery circuit, retries, orchestration failure, recovery-agent availability, recovery failure rate, and unrecovered critical incidents. Every rule has controlled severity/service/category labels and a versioned runbook.

```text
open -> acknowledged -> investigating -> mitigation_in_progress -> recovered -> resolved
  |          |                 |                   |
  +----------+-----------------+-------------------+-> escalated
                                                        `-> resolved
  `-> suppressed
```

Invalid transitions return conflict responses. A bounded actor-and-summary request can resolve an escalated incident; `resolved` and `suppressed` are terminal. Firing alerts correlate on fingerprint, alert name, service, environment, and source for the full active lifecycle, while resolved Alertmanager deliveries close only the canonical match and are idempotent. Audit events capture actor, action, resource, previous/new state, bounded detail, and UTC time.

## Diagnostics and recovery orchestration

L1 checks application health, booking reads, incident database connectivity, booking dependency signal, internal DNS/TCP, bounded container evidence, recent incident context, safe configuration presence, and Prometheus traffic/5xx signals. L2 classifies booking unavailability, database dependency failure, application error pattern, resource pressure, legitimate load, repeated failure, or undetermined evidence.

The orchestration state machine persists pending/evaluating/blocked/eligible/lock-wait/executing/verifying/succeeded/failed/escalated states. It writes an attempt before the agent call, processes one persisted retry at a time, releases locks on all handled paths, and records notifications and reliability measures. See [recovery orchestration](docs/recovery-orchestration.md), [automatic recovery](docs/automatic-recovery.md), [manual recovery](docs/manual-recovery.md), and [verification](docs/verification.md).

## CI/CD and security scanning

`.github/workflows/ci.yml` runs on pull requests, pushes to `main`, and manual dispatch with `contents: read` only and concurrency cancellation. Its required jobs are:

1. repository validation;
2. booking-service tests;
3. incident-service tests;
4. recovery-agent tests;
5. Compose validation;
6. observability validation;
7. Ruff/Bandit static analysis;
8. Gitleaks history scan;
9. pip-audit dependency scan;
10. Trivy matrix scan for three runtime images;
11. final required summary.

The workflow does not deploy, push images, require paid services, or use self-hosted runners. See [security design](docs/security.md), [SECURITY.md](SECURITY.md), and the [safe release checklist](docs/release-checklist.md).

## Screenshots

The repository intentionally provides a capture plan instead of committing stale or credential-bearing screenshots. Follow [docs/screenshots-checklist.md](docs/screenshots-checklist.md) for 22 recommended views, required visible evidence, and redaction guidance.

## Limitations

- Single-host Docker Compose; no Kubernetes, Terraform, AWS, GCP, or multi-region deployment
- No TLS, SSO, production authentication/RBAC, managed secret storage, or network policy
- Docker socket remains a high-trust boundary despite isolation and fixed APIs
- FastAPI background automatic handoff, not a distributed durable queue/worker
- PostgreSQL logical lock, not multi-node consensus or fencing
- No backup/restore automation, database HA, scale/soak/chaos test, or formal SLO load model
- Log delivery and email are local/stubbed; no enterprise paging provider
- No AI/ML diagnosis, generic command execution, arbitrary remediation, or database repair
- No formal compliance, signed release/provenance policy, or production patch SLO

The [production-readiness review](docs/production-readiness.md) marks every major control implemented, partial, or absent.

## Production roadmap

1. Add TLS/mTLS, SSO, fine-grained RBAC, audit identity, and rate limiting.
2. Replace local secrets with managed short-lived identities and rotation.
3. Replace direct Docker socket actuation with a narrow signed-command executor or orchestrator API.
4. Add durable queue/workers, leases, multi-node fencing, and idempotent resume.
5. Separate database roles and add HA, encryption, backups, PITR, and restore drills.
6. Integrate real paging/case systems and immutable audit export.
7. Define booking SLIs/SLOs/error budgets and run load, soak, chaos, security, and DR tests.
8. Add signed images, SBOM/provenance verification, patch SLAs, and governed exceptions.

## Interview talking points and Sabre SRE alignment

Strong discussion areas are why database/load cases do not restart, why recommendation and execution are separate, how durable idempotency/locking interact, why recovered differs from resolved, how metric cardinality is controlled, and how the Docker socket would be replaced in production.

The project aligns with travel-technology SRE themes relevant to a company such as Sabre: booking-flow impact, Linux/container operations, monitoring and alerting, evidence-based triage, automation with guardrails, database dependency reasoning, measurable recovery, incident communication, and CI/security discipline. It does not claim access to or knowledge of Sabre's internal systems. See [resume and interview material](docs/resume-and-interview.md).

## Usage note

No open-source license file is currently included. Treat the repository as a personal demonstration project unless the owner adds an explicit license. Never use its local defaults or unauthenticated APIs for real passenger data or an internet-facing environment.
