# High CPU or load

## Meaning

Container CPU is elevated while the booking service may remain healthy. With request traffic and no significant recent 5xx evidence, the probable cause is `legitimate_high_load`, not a crash.

## Client/business impact

Clients may see increased latency or reduced capacity. A restart can discard useful evidence and temporarily reduce capacity without addressing demand.

## L1 checks

- Confirm liveness, readiness, metrics, and read-only booking access.
- Review bounded CPU, memory, network, request-rate, and 5xx snapshots.
- Check PostgreSQL readiness and internal network dependencies.
- Correlate the current alert with recent incident events.

## L2 checks

- Elevated CPU threshold is 80% for the current snapshot.
- Legitimate-load classification also requires healthy endpoints, positive request traffic, and no recent 5xx evidence.
- High latency plus healthy database and elevated CPU/memory may classify as `resource_pressure_or_load`.

## Safe commands

```bash
docker compose ps booking-service
curl --fail http://localhost:8000/health/ready
curl --fail http://localhost:8000/metrics
make diagnostic-demo INCIDENT_ID=<id>
```

## Probable causes

- Legitimate traffic growth or burst.
- Expensive request mix or inefficient application path.
- Database latency causing application work accumulation.
- Local host contention; snapshot evidence alone cannot prove which.

## Allowed actions

- Select a `collect_evidence` policy.
- Preserve request, latency, CPU/memory, and dependency evidence.
- Recommend capacity/scaling or application profiling to the owner.

## Prohibited actions

- Restarting a healthy service as a CPU response.
- Automatic scaling or cloud/orchestrator changes in Sprint 4.
- Load generation that can damage local state.
- Claiming the snapshot proves root cause.

## Escalation criteria

Escalate for sustained saturation, client errors, rising latency, memory pressure, failed readiness, database degradation, or insufficient capacity to meet the service objective.

## Verification

Confirm all health/read-only checks pass and observe bounded metrics after the investigation window. A collect-evidence attempt is expected to be `skipped` with no restart and no incident lifecycle change.
