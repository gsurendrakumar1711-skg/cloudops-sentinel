# CloudOps Sentinel architecture

CloudOps Sentinel is a single-host, travel-domain reliability lab. It combines a booking workload, monitoring, alert routing, incident persistence, deterministic diagnostics, and one tightly allowlisted recovery action. It is intentionally a portfolio-quality local platform, not a production deployment blueprint.

## Business architecture

The platform protects a representative booking flow: create and read passenger flight bookings. Its reliability loop separates four responsibilities:

1. **Serve:** booking-service owns booking APIs and booking health.
2. **Observe:** Prometheus, alert rules, Alertmanager, and Grafana detect and present symptoms.
3. **Decide:** incident-service persists incidents, gathers evidence, classifies a probable cause, selects policy, and enforces safety state.
4. **Act:** recovery-agent exposes only fixed booking diagnostics and a single booking restart operation.

### 1. System context

```mermaid
flowchart LR
    traveler["Travel client"] -->|"Booking HTTP API"| platform["CloudOps Sentinel"]
    operator["SRE / operator"] -->|"Inspect, diagnose, approve"| platform
    platform -->|"Bookings and incident state"| database[("PostgreSQL")]
    platform -->|"Metrics and dashboards"| operator
    platform -->|"Fixed recovery only"| engine["Local Docker Engine"]
```

## Runtime architecture

Seven services share one explicit Compose network. Five user interfaces bind only to `127.0.0.1`; PostgreSQL and recovery-agent have no published host ports. Four named volumes retain database and observability state across normal shutdown.

### 2. Container and service architecture

```mermaid
flowchart TB
    subgraph host["Developer workstation - localhost trust boundary"]
        client["Client / operator"]
        subgraph network["cloudops_sentinel_network"]
            booking["booking-service :8000"]
            incident["incident-service :8100"]
            postgres[("PostgreSQL :5432\ninternal only")]
            prometheus["Prometheus :9090"]
            alertmanager["Alertmanager :9093"]
            grafana["Grafana :3000"]
            agent["recovery-agent :8200\ninternal only"]
        end
        docker["Docker Engine socket"]
    end

    client --> booking
    client --> incident
    client --> prometheus
    client --> alertmanager
    client --> grafana
    booking --> postgres
    incident --> postgres
    prometheus --> booking
    prometheus --> incident
    prometheus --> agent
    prometheus --> alertmanager
    alertmanager -->|"Bearer-authenticated webhook"| incident
    grafana --> prometheus
    incident -->|"Internal Bearer token"| agent
    agent -->|"Fixed label-filtered operations"| docker
```

Custom services use multi-stage images. Runtime images omit pytest and test sources. Booking-service and incident-service run as an unprivileged `app` user with read-only root filesystems, all Linux capabilities dropped, bounded PIDs, `no-new-privileges`, and tmpfs-backed `/tmp`. Recovery-agent remains root only because the local Docker Desktop socket is root-accessible; it is still non-privileged, capability-free, read-only, internal-only, and protected by the fixed API boundary.

All services use bounded local JSON logs. PostgreSQL, Prometheus, Grafana, and Alertmanager retain the permissions their upstream images require; their state is isolated to named volumes.

## Observability and persistence flow

Booking-service, incident-service, and recovery-agent expose Prometheus metrics with controlled labels. Prometheus evaluates 11 alert rules and sends firing/resolved batches to Alertmanager. Alertmanager writes its bearer credential to an in-container temporary file and routes internally to incident-service. Grafana reads Prometheus through a provisioned data source and loads two versioned dashboards.

PostgreSQL contains two logical ownership domains:

- booking-service owns the public `bookings` table and its Alembic history;
- incident-service owns the `incident_management` schema, a separate version table, incidents, alert evidence, audit records, diagnostics, policies, attempts, orchestrations, coordination state, notifications, and reliability measurements.

No API deletes incident evidence or audit history. Normal `docker compose down` removes project containers and network while preserving all named volumes.

## Alert, incident, diagnostic, and recovery flow

### 3. Alert-to-recovery sequence

```mermaid
sequenceDiagram
    participant P as Prometheus
    participant A as Alertmanager
    participant I as incident-service
    participant DB as PostgreSQL
    participant R as recovery-agent
    participant B as booking-service

    P->>A: Firing alert with controlled labels
    A->>I: Authenticated webhook batch
    I->>DB: Persist or active-lifecycle deduplicate incident and audit event
    I-->>A: HTTP 202 after durable persistence
    I->>I: Run bounded L1 evidence checks
    I->>R: Fixed booking diagnostic request
    R-->>I: Redacted bounded container evidence
    I->>I: Apply deterministic L2 probable-cause rules
    I->>DB: Persist diagnostic run and policy decision
    alt Exact automatic candidate or approved manual action
        I->>DB: Check maintenance, circuit, cooldown, lock, retry, idempotency
        I->>R: Fixed restart with request and idempotency keys
        R->>B: Restart one label-matched booking container
        R-->>I: Bounded result
        I->>B: Liveness, readiness, metrics, read-only booking verification
        I->>DB: Persist outcome, reliability, notification, and audit evidence
    else Safety check blocks recovery
        I->>DB: Persist blocked/escalated decision without restart
    end
```

### Diagnostic flow

L1 checks use bounded HTTP, DNS, TCP, SQL `SELECT 1`, Prometheus queries, incident history, safe configuration-presence booleans, and recovery-agent evidence. Failures are retained as evidence rather than erasing a run. L2 applies centralized deterministic rules and reports a *probable cause* with high, medium, or low confidence. It does not use AI and never claims certainty.

Policy selection is read-only. Execution is a separate transition with independent checks. Database failures, high CPU/load, latency, error-rate, repeated failure, undetermined evidence, disabled or high-risk policy, maintenance, open circuit, cooldown, lock contention, exhausted retry, and unavailable recovery-agent paths cannot restart booking-service.

### 4. Incident lifecycle

```mermaid
stateDiagram-v2
    [*] --> Open
    Open --> Acknowledged: acknowledge
    Acknowledged --> Investigating: investigate
    Investigating --> MitigationInProgress: start mitigation
    MitigationInProgress --> Recovered: verified recovery
    Recovered --> Resolved: explicit resolution
    Open --> Escalated
    Acknowledged --> Escalated
    Investigating --> Escalated
    MitigationInProgress --> Escalated
    Escalated --> Resolved: operator or resolved alert
    Open --> Suppressed
    Resolved --> [*]
    Suppressed --> [*]
```

Firing correlation is exact on fingerprint, alert name, service, environment, and source for the complete active lifecycle, independent of Alertmanager's repeat interval. The earliest active match is canonical if historical duplicates exist. A resolved Alertmanager delivery closes only that canonical match, records explicit resolution evidence, and is idempotent; it never creates an incident or rewrites duplicate history. Recovery orchestration never resolves directly: verified recovery stops at `recovered`, preserving an explicit human resolution boundary. An escalated incident can be resolved only by a valid Alertmanager resolution or the bounded operator resolve API.

Recovery-system alerts are persisted and auditable but are categorically ineligible for booking diagnostics or restart. The active critical booking-incident gauge excludes those alert names, preventing `CriticalIncidentNotRecovered` from counting its own incident and recursively sustaining itself.

### 5. Recovery state machine

```mermaid
stateDiagram-v2
    [*] --> Pending
    Pending --> Evaluating
    Evaluating --> Blocked: safety condition fails
    Evaluating --> Eligible: all checks pass
    Eligible --> WaitingForLock: lock held
    Eligible --> Executing: lock acquired
    Executing --> Verifying: fixed action completed
    Verifying --> Succeeded: every mandatory check passes
    Verifying --> Failed: verification fails
    Failed --> WaitingForLock: persisted retry becomes due
    WaitingForLock --> Evaluating: retry evaluation
    Failed --> Escalated: retry exhausted or circuit opens
    Blocked --> Escalated: critical controlled reason
    Succeeded --> [*]
    Escalated --> [*]
```

The per-service PostgreSQL row is the source of truth for lock ownership, TTL, cooldown, circuit state, failure counters, and maintenance. Retries are persisted and processed one at a time; there is no in-process restart loop. Three consecutive failures open the circuit by default. A reset interval permits one half-open test.

## Trust and security boundaries

| Boundary | Controls | Remaining risk |
| --- | --- | --- |
| Host to published APIs | Loopback-only bindings; input bounds; request IDs | Manual APIs have no authentication/RBAC/TLS |
| Alertmanager to incident-service | Internal network, bearer token, constant-time comparison, no token logging | Local shared secret, no rotation service |
| incident-service to recovery-agent | Internal-only address, bearer token, fixed paths and timeouts | Shared secret and single-host network trust |
| recovery-agent to Docker Engine | Dedicated container, exact Compose labels, one fixed restart, no arbitrary target/command | Docker socket is inherently high privilege |
| Application to PostgreSQL | Private network, separate schema ownership convention, migrations | One database instance and local credentials |
| CI to repository | Read-only GitHub token permission, no deployment/push, pinned major/tool versions | Hosted-runner and upstream dependency trust |

Recovery evidence excludes full inspect responses, environment variables, mounts, credentials, authorization data, and unbounded logs. Prometheus labels exclude incident IDs, fingerprints, request IDs, URLs, tokens, and raw exceptions.

## CI validation flow

### 6. CI pipeline

```mermaid
flowchart LR
    trigger["PR, main push, manual dispatch"] --> repo["Repository validation"]
    trigger --> booking["Booking tests"]
    trigger --> incident["Incident tests"]
    trigger --> agent["Recovery-agent tests"]
    trigger --> compose["Compose validation"]
    trigger --> obs["Prometheus / Alertmanager / Grafana"]
    trigger --> static["Ruff / Bandit"]
    trigger --> secrets["Gitleaks history scan"]
    trigger --> deps["pip-audit x3"]
    trigger --> images["Build and Trivy x3"]
    repo --> summary["Final required summary"]
    booking --> summary
    incident --> summary
    agent --> summary
    compose --> summary
    obs --> summary
    static --> summary
    secrets --> summary
    deps --> summary
    images --> summary
```

The workflow never deploys, pushes an image, uses a self-hosted runner, or requires a paid service. Test jobs emit JUnit and coverage artifacts without inventing a coverage gate. Trivy scans exported image archives, so the scanner does not receive the Docker socket.

## Failure modes and recovery limitations

- PostgreSQL failure removes both booking and incident persistence; booking restart is deliberately blocked for dependency evidence.
- Recovery-agent or Docker socket failure removes container evidence/action capability but does not stop alert persistence.
- Prometheus/Alertmanager failure delays detection or incident delivery; it does not affect booking storage.
- A crashed FastAPI background task can leave a durable pending orchestration; there is no distributed worker or production scheduler.
- The logical PostgreSQL lock coordinates this one-host design, not a multi-region control plane.
- Recovery is limited to one booking-service restart. There is no arbitrary shell, exec, kill, delete, database repair, scaling, rollback, or cloud action.
- Local email is a persistence/logging stub and webhook delivery is bounded but not a production notification system.
- TLS, SSO, RBAC, managed secrets, backup/restore automation, multi-node consensus, load testing, formal compliance, and cloud deployment are not implemented.

See [security](security.md), [production readiness](production-readiness.md), and [recovery orchestration](recovery-orchestration.md) for the operational assessment.
