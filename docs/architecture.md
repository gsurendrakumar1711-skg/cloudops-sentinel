# CloudOps Sentinel architecture

Sprint 5 wraps the deterministic Sprint 4 action in persistent eligibility, locking, cooldown, retries, circuit breaking, maintenance, escalation, notification, and reliability controls.

```text
Client ---> booking-service ----------------------------> PostgreSQL
                |                                             ^
                | /metrics                                    |
                v                                             |
             Prometheus ---> Alertmanager                     |
                |               | authenticated webhook       |
                |               v                             |
                +--------> incident-service ------------------+
                              |       |
                              |       +--> diagnostics, policy, and orchestration engine
                              |                  |
                              |                  +--> PostgreSQL lock/circuit/cooldown/retry state
                              |                  +--> notifications and reliability measurements
                              |                  |
                              | internal token   | fixed diagnostic/restart APIs
                              v                  v
                         recovery-agent ---> Docker Engine
                              |
                              +--> booking-service only

Prometheus ---> Grafana
```

The booking and incident services share one PostgreSQL instance. Booking data remains in the public schema; incident objects, diagnostic evidence, policies, recovery attempts, and audit records are isolated in `incident_management` with an independent Alembic version table.

The incident-service performs bounded HTTP, DNS, TCP, database, business, configuration, Prometheus, and incident-context checks without host access. It converts that evidence into a *probable* cause using centralized deterministic rules. A recommendation only selects policy; it never executes an action.

The recovery-agent is a separate security boundary. It alone mounts `/var/run/docker.sock`, is not privileged, has no host port, authenticates protected requests with a local shared token, and locates exactly one booking-service container by Compose project and service labels. Its API has fixed booking-service endpoints and provides no target, command, exec, kill, delete, image, network, or volume parameter.

Only booking-service (8000), incident-service (8100), Prometheus (9090), Alertmanager (9093), and Grafana (3000) bind to `127.0.0.1`. PostgreSQL and recovery-agent remain internal. Named PostgreSQL, Prometheus, Alertmanager, and Grafana volumes survive normal `docker compose down`.

Alert ingestion returns after durable persistence and uses a lightweight FastAPI background task for the local automatic path. PostgreSQL is the durable source of truth; there is no distributed queue or production scheduler. Manual APIs remain unauthenticated at the host boundary for isolated development. Production requires authentication, authorization, TLS, a durable queue, and a narrower control mechanism than a Docker socket.
