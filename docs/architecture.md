# CloudOps Sentinel architecture

Sprint 3 connects application monitoring to a durable, auditable incident lifecycle while deliberately excluding diagnostics and recovery execution.

```text
Client ---> booking-service ----------------------> PostgreSQL
                |                                      ^
                | /metrics                             |
                v                                      |
             Prometheus ---> Alertmanager              |
                |               |                      |
                |               | authenticated webhook|
                |               v                      |
                +--------> incident-service -----------+
                              |
                              +--> incident lifecycle
                              +--> alert events
                              +--> audit trail
                              +--> comments
                              +--> recovery-attempt table foundation only

Prometheus ---> Grafana
```

The booking and incident services share one PostgreSQL instance. Booking data remains in the existing public schema; incident objects are isolated in the `incident_management` schema with an independent Alembic version table.

Prometheus scrapes both services every 15 seconds and sends rule state to Alertmanager. Alertmanager groups by `alertname`, `service`, and `environment`, then sends firing and resolved batches to the incident-service over the internal named network. A runtime-only credentials file supplies the Bearer token; the token is not present in the webhook URL or committed Alertmanager YAML.

Only booking-service (8000), incident-service (8100), Prometheus (9090), Alertmanager (9093), and Grafana (3000) bind to `127.0.0.1`. PostgreSQL remains internal. Named PostgreSQL, Prometheus, Alertmanager, and Grafana volumes survive normal `docker compose down`.

Manual incident APIs are intentionally unauthenticated for isolated local development. Authentication and RBAC are required before production use. Sprint 4 may add diagnostic policy; this sprint cannot execute commands, access the Docker socket, or perform recovery.
