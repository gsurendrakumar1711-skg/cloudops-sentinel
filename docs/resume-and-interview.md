# Resume and interview material

## One-line description

Built a travel-domain SRE reliability platform that converts Prometheus alerts into durable incidents, deterministic diagnostics, policy-gated recovery, and verified reliability evidence using FastAPI, PostgreSQL, Docker Compose, Prometheus, Alertmanager, Grafana, and GitHub Actions.

## Two resume bullets

- Engineered a seven-service travel booking reliability platform with 165 automated tests, structured telemetry, 11 Prometheus alert rules, persisted incident lifecycle/audit evidence, deterministic L1/L2 diagnostics, and two provisioned Grafana dashboards.
- Designed a least-privilege recovery workflow with explicit approval, fixed-target Docker actuation, durable idempotency and locking, cooldown, bounded retries, circuit breaking, maintenance mode, post-recovery verification, CI quality gates, and security scanning.

## Expanded three-bullet version

- Developed FastAPI booking and incident services backed by PostgreSQL and Alembic, including correlation-aware alert ingestion, deduplication, comments, lifecycle transitions, notifications, and MTTD/MTTA/MTTR measurements.
- Implemented deterministic evidence collection and probable-cause classification across application, database, network, container, business, configuration, and Prometheus signals; unsafe database, load, repeated-failure, and uncertain cases explicitly block restarts.
- Delivered GitHub Actions CI with separate service tests, repository/Compose/observability validation, Ruff, Bandit, Gitleaks, pip-audit, and Trivy, plus hardened multi-stage images, safe E2E verification, architecture diagrams, runbooks, and release documentation.

## 30-second explanation

CloudOps Sentinel is a local travel-domain SRE platform around a booking API. Prometheus and Alertmanager detect symptoms, incident-service persists and deduplicates incidents, deterministic checks classify a probable cause, and a separate recovery-agent can perform only one allowlisted booking restart. The important part is the safety design: approval, policy matching, durable idempotency and locks, cooldown, bounded retries, a circuit breaker, maintenance mode, and mandatory verification. CI independently tests and security-scans every layer.

## Two-minute explanation

I wanted to demonstrate the reliability loop rather than only build another CRUD API. The workload is a FastAPI booking service with PostgreSQL, migrations, health endpoints, structured logs, correlation IDs, and Prometheus metrics. Alert rules cover availability, readiness, database errors, latency, error rate, and recovery-system health. Alertmanager sends authenticated internal webhooks to a second FastAPI service.

The incident service validates and sanitizes alerts, correlates by fingerprint/service/environment, deduplicates within a bounded window, persists an audit timeline, and exposes controlled lifecycle APIs. An explicit diagnostic run gathers bounded application, dependency, DNS/TCP, database, container, business, configuration, and Prometheus evidence. Central deterministic rules label a *probable cause* and confidence; they do not pretend to find a guaranteed root cause.

Recovery is deliberately narrow. Only a high-confidence booking-unavailable case can match the low-risk restart policy. Manual recovery requires approval, and automatic recovery additionally requires an exact critical availability alert plus two feature flags. PostgreSQL coordinates idempotency, locking, cooldown, retries, circuit state, and maintenance. A separate internal recovery-agent mounts the Docker socket but exposes no arbitrary target or command. Success requires container, liveness, readiness, metrics, and read-only booking checks.

The final sprint adds reproducible validators, an 11-job GitHub Actions pipeline, service coverage/JUnit artifacts, Ruff, Bandit, Gitleaks, pip-audit, Trivy, multi-stage hardened images, safe smoke/full E2E verification, and honest production-readiness documentation.

## Five-minute technical walkthrough

1. **Workload and persistence:** booking-service owns booking APIs and the public PostgreSQL schema. Incident-service owns a separate `incident_management` schema and independent Alembic history.
2. **Detection:** each application emits bounded-label metrics. Prometheus scrapes three targets and evaluates 11 versioned rules. Alertmanager groups and routes alerts internally with a bearer credentials file.
3. **Incident model:** alert ingestion is schema-bound and authenticated. Firing alerts create or deduplicate an incident on fingerprint, service, environment, and time window. Resolved events follow a controlled policy. Every transition and comment is auditable.
4. **Diagnostics:** L1 checks gather bounded observable facts. L2 is a centralized deterministic classifier for unavailable service, database dependency, application errors, resource pressure, legitimate load, repeated failure, or undetermined evidence.
5. **Policy boundary:** recommendation has no side effects. The restart policy must match category and probable cause, be enabled, low risk, and use a supported verification profile. Other policies collect evidence, do nothing, or escalate.
6. **Actuation boundary:** only recovery-agent sees the Docker socket. It selects one booking container using exact Compose labels, rejects zero/multiple matches, redacts evidence, and exposes one fixed restart. Incident-service cannot request arbitrary execution.
7. **Orchestration:** a PostgreSQL service-state row serializes recovery and persists lock TTL, cooldown, circuit, maintenance, and counters. Attempts are durable before execution. Retries are scheduled with bounded backoff and processed individually. Three failures open the circuit by default.
8. **Verification and measurement:** recovery is successful only when all mandatory postchecks pass. The incident moves to `recovered`, not directly to `resolved`. Reliability rows track MTTD, MTTA, MTTR, duration, attempt count, and outcome.
9. **Delivery quality:** CI has separate test, repository, Compose, observability, static-security, secret, dependency, container, and summary jobs. Runtime images exclude test dependencies. Trivy scans image archives without receiving the Docker socket.
10. **Honest boundary:** it remains a one-host local design without TLS, production RBAC, managed secrets, distributed work execution, HA databases, backup automation, real paging, cloud deployment, or formal compliance.

## Real-world problem statement

Travel bookings are customer-visible, time-sensitive transactions. A service outage can strand users mid-flow, but an unverified restart can amplify dependency failures, obscure evidence, or cause repeated disruption. The project demonstrates how an SRE system can shorten detection and diagnosis while keeping remediation bounded, explainable, auditable, and reversible within a local lab.

## Personal contribution framing

Use first person only for work actually performed: “I designed the service boundaries, data model, deterministic rules, safety state machine, tests, CI gates, and operational documentation.” Do not imply operation of Sabre systems, production traffic, a staffed on-call rotation, or enterprise compliance. Describe it as an independently built local platform informed by SRE practices.

## Design trade-offs

- **Deterministic rules over ML:** predictable and testable, but limited to encoded evidence patterns.
- **PostgreSQL state over an in-memory loop:** durable and auditable, but still one-host coordination rather than a distributed scheduler.
- **Dedicated Docker-socket agent over direct incident-service access:** smaller application blast radius, but the socket remains high privilege.
- **One allowlisted restart over generic remediation:** safer and explainable, but intentionally narrow.
- **Compose over cloud orchestration:** easy to reproduce locally, but no HA, autoscaling, network policy, or managed identity.
- **Synchronous diagnostics plus background automatic handoff:** simple and observable, but not a durable production work queue.

## Strongest technical decisions

1. Separating recommendation, eligibility, execution, and verification into independent persisted stages.
2. Treating database and legitimate-load evidence as no-restart conditions.
3. Keeping incident IDs and other high-cardinality/sensitive values out of metric labels.
4. Enforcing idempotency at both the durable incident layer and bounded actuator cache.
5. Designing CI and E2E checks to preserve volumes and avoid sharing the Docker socket with scanners.

## Limitations to volunteer

No TLS/SSO/RBAC, no managed secrets, no distributed queue or multi-node lock, no cloud deployment, no backup/restore automation, no real paging/email provider, no scale/soak/chaos test, and a high-trust Docker socket boundary. Automatic recovery is demo-enabled in Compose but defaults off in code and should remain off in production without stronger controls.

## Likely follow-up questions

- Why not restart on database readiness failure?
- How does idempotency behave after process restart?
- What prevents two operators from restarting concurrently?
- How would you replace the Docker socket in production?
- What happens if the background task dies after incident commit?
- How would you implement durable retries and multi-region ownership?
- Which metrics would define a booking SLO and error budget?
- How would you secure the manual APIs and webhook path?
- How would you test backup/restore and recovery time objectives?
- Why is recovered separate from resolved?

## Sabre SRE alignment

This project aligns with common travel-technology SRE expectations relevant to a company such as Sabre: customer-impact awareness for booking flows, Linux/container operations, monitoring and alerting, incident triage, automation with guardrails, database dependency reasoning, measurable recovery, post-incident evidence, and CI/security discipline. It does **not** claim knowledge of or integration with Sabre's internal systems. In an interview, connect the design to reliable travel transactions, safe change boundaries, rapid evidence-based diagnosis, cross-team escalation, and continuous improvement.
