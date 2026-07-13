# IncidentServiceDown runbook

## Alert meaning

The incident-service is unavailable or failing readiness, so Alertmanager may be unable to persist new incident notifications even though Prometheus continues evaluating alerts.

## Travel-business impact

Booking alerts may remain visible in Prometheus/Alertmanager but lack a durable incident record, acknowledgement workflow, and audit trail. Detection still exists, but triage coordination and incident closure are degraded.

## Initial L1 checks

1. Check all service health states with `docker compose ps`.
2. Compare `http://localhost:8100/health/live` and `/health/ready`.
3. Inspect the last 100 incident-service and PostgreSQL log lines.
4. Check Alertmanager status and notification errors.
5. Verify host resource availability without changing state.

## Safe commands

```bash
docker compose ps
docker compose logs --tail 100 incident-service
docker compose logs --tail 100 alertmanager
docker compose logs --tail 100 postgres
curl -i http://localhost:8100/health/live
curl -i http://localhost:8100/health/ready
curl -i http://localhost:9093/-/healthy
docker stats --no-stream
df -h
free -h
```

## Likely causes

- Migration or schema startup failure
- PostgreSQL connectivity failure
- Invalid incident-service configuration
- Port or internal network problem
- Host resource pressure
- Invalid Alertmanager token delivery

## Safe immediate actions

Preserve logs and Alertmanager notification state. Correct only a confirmed configuration or resource issue through the normal workflow. Do not delete volumes, reinitialize PostgreSQL, execute database repair, or use restart loops.

## Escalation conditions

Escalate if notifications have failed for more than five minutes, migrations fail, data integrity is uncertain, PostgreSQL reports recovery/corruption, or manual incident reconstruction may be required.

## Recovery verification

Confirm liveness/readiness and `/metrics`, verify both Prometheus targets are up, send one authenticated synthetic firing alert, confirm its incident and audit event, and verify Alertmanager notification errors stop increasing.
