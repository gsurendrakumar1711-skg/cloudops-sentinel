# CloudOps Sentinel architecture

Sprint 2 adds local application observability without adding an incident-management or recovery control plane.

```text
Client
  |
  v
booking-service (FastAPI) ----------> PostgreSQL
  |
  | GET /metrics every 15 seconds
  v
Prometheus -- evaluates local alert rules
  |
  v
Grafana (provisioned data source and dashboard)
```

Prometheus shows pending and firing rules in its own UI. Alertmanager, external notifications, incident persistence, diagnostics, and automated recovery are intentionally deferred to Sprint 3.

All four containers share the named `cloudops_sentinel_network`. Only booking-service (8000), Prometheus (9090), and Grafana (3000) publish host ports. PostgreSQL remains internal and persists in its existing named volume. Prometheus and Grafana have separate named data volumes.

Request correlation uses a `contextvars` value scoped to one request. Metrics use normalized route templates and bounded result/error classifications. The local simulator cannot execute commands or control containers; its CPU guard is process-local, so a multi-replica deployment would need a distributed lock.
