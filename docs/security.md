# Security design and threat model

## Scope and assets

CloudOps Sentinel protects local booking records, incident and diagnostic evidence, recovery state, credentials in `.env`, service availability, and the integrity of the one allowlisted remediation. The threat model assumes one developer-controlled workstation and does not claim hostile multi-tenant isolation.

Potential actors include an unauthenticated local process, a malicious alert payload, compromised application code, a dependency or image vulnerability, accidental credential disclosure, and an operator invoking unsafe Docker commands.

## Trust boundaries and threats

| Boundary | Principal threats | Current controls | Production requirement |
| --- | --- | --- | --- |
| Host to booking/incident APIs | Unauthorized reads/actions, malformed input, request floods | Loopback binding, schema validation, field bounds, bounded timeouts | TLS, identity, RBAC, rate limiting, WAF/API gateway |
| Alertmanager webhook | Forged alerts, replay, secret exposure | Internal URL, bearer token, constant-time comparison, sanitized payload persistence | mTLS or signed requests, rotation, replay protection |
| incident-service database | Tampering, over-privilege, loss | Private network, isolated schema convention, restrictive FKs, audit history | Separate DB roles, encryption, backups, PITR, HA |
| recovery-agent | Arbitrary command/target execution | No host port, fixed paths, exact target labels, request/idempotency keys, bounded evidence | Strong workload identity and narrower actuator than Docker socket |
| Docker Engine socket | Host/container control if agent is compromised | Socket mounted only to recovery-agent; non-privileged, read-only root, no capabilities, fixed code path | Rootless/proxied API, policy enforcement, dedicated node |
| CI and dependencies | Supply-chain compromise, leaked logs | `contents: read`, no push/deploy, version pins, redacted Gitleaks, pip-audit, Trivy | SHA pins, attestations, SBOM policy, protected branches |

## Docker socket and recovery-agent isolation

The Docker socket is the most powerful boundary in the design. Possession of it can be equivalent to host-level container control. Only recovery-agent mounts it. Incident-service never receives the socket and cannot choose a container, image, command, executable, signal, volume, or network.

Recovery-agent locates exactly one container using both `com.docker.compose.project=cloudops-sentinel` and `com.docker.compose.service=booking-service`. Zero matches return not found; multiple matches are rejected. The protected API exposes only a booking diagnostic and one booking restart. Logs are capped and redacted, and inspect data, labels, mounts, and environments are not returned.

The agent remains root because Docker Desktop's local socket is root-accessible. Compose drops all Linux capabilities, sets `no-new-privileges`, uses a read-only root filesystem and tmpfs, publishes no port, and does not run privileged. This reduces but does not eliminate socket risk.

## Secret handling

- `.env` is ignored and repository validation fails if it becomes tracked.
- `.env.example` contains obvious local placeholders, not usable credentials.
- Alertmanager receives its token through environment configuration and writes it to a mode-restricted temporary credentials file immediately before startup.
- Pydantic `SecretStr` protects the recovery-agent token from normal representation.
- Authentication data and full payloads are not logged at INFO.
- CI uses explicit placeholders and has only `contents: read`; no repository secret is required.
- Gitleaks scans repository history with redacted findings.

Production requires a managed secret store, short-lived workload identity, rotation, access auditing, and secret injection that avoids broad environment exposure.

## Input, evidence, and logging controls

Alertmanager schemas forbid unknown top-level fields, bound collections and strings, validate fingerprints/timestamps, and remove sensitive-looking label/annotation keys before persistence. Operator comments reject active HTML. Request IDs accept only a bounded character set or are replaced with UUIDs.

Diagnostic evidence is recursively bounded and redacts token/password/secret/authorization/credential/API-key patterns. Metrics use controlled low-cardinality labels and never include incident IDs, fingerprints, request IDs, raw exceptions, tokens, or URLs. JSON logs record controlled exception types rather than credential-bearing messages where practical.

## Recovery integrity

Policy recommendation does not execute. Execution requires a matching enabled policy, active incident, completed evidence, confidence threshold, low risk, supported verification profile, agent readiness, and safety-state checks. Manual restart requires explicit approval. The incident database provides durable idempotency; recovery-agent adds a bounded in-memory replay cache.

PostgreSQL locking serializes a service/environment recovery. TTL handles stale ownership. Cooldown, bounded persisted retries, circuit breaking, maintenance, and mandatory postchecks prevent loops and false success. Database, high-load, repeated-failure, and undetermined diagnoses do not restart the service.

## Denial-of-service considerations

HTTP and network diagnostics use short bounded timeouts. Alert text and collections are bounded. Notification attempts and retries are bounded. Containers have bounded PIDs and logs. These controls reduce accidental amplification but do not provide production DoS resistance. There is no rate limiter, queue backpressure, tenant quota, horizontal scaling, or upstream traffic filter.

## CI security scans

The CI workflow performs Ruff lint/format checks, Bandit application analysis, Gitleaks history scanning, pip-audit for all three runtime requirement files, and Trivy OS/library scans of all three runtime images. Prometheus, Alertmanager, Grafana, YAML, JSON, Python syntax, tracked-file hygiene, Compose bindings, and required files are also validated.

Trivy is run as the immutable, digest-pinned `0.72.0` container and receives exported image archives rather than the Docker socket. High and critical findings fail CI. Unfixed findings are not silently ignored. Any accepted exception must be narrow, documented in the verification matrix, and assigned a remediation.

## Safe operational practices

- Use only a developer-controlled workstation and loopback interfaces.
- Replace every placeholder in `.env` and never commit or paste the file.
- Use `docker compose down` for shutdown; never add `-v` during normal operation.
- Never prune volumes/images/systems as an incident-response shortcut.
- Do not publish recovery-agent or PostgreSQL, mount the socket elsewhere, or add arbitrary action endpoints.
- Review diagnostics, policy, maintenance, circuit, cooldown, and lock state before manual recovery.
- Treat successful restart as mitigation; require verification and explicit resolution.

## Controls still required for production

TLS/mTLS, SSO, production RBAC, managed secrets, separate database roles, encryption at rest, backup/restore testing, immutable audit export, durable queues/workers, multi-node coordination, network policy, signed images and provenance, real notification providers, rate limiting, scale/load tests, patch SLAs, vulnerability exception governance, disaster recovery, and formal compliance are not implemented.
