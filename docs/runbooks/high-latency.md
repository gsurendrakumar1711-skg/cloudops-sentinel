# BookingServiceHighLatency runbook

## Alert meaning

The p95 HTTP request duration calculated from the application histogram has exceeded one second for at least one minute.

## Travel-business impact

Slow search-to-book interactions can cause customer abandonment, client timeouts, duplicate submissions, and longer agent handling times even when requests eventually succeed.

## Severity

Warning. Treat as critical if latency becomes an availability problem or booking writes time out.

## Initial L1 checks

1. Identify the slow normalized route in Grafana.
2. Check database operation p95 and database errors.
3. Confirm whether `/simulation/latency` or `/simulation/cpu` is active.
4. Capture container resource usage and host free space/memory.
5. Compare current request rate with the baseline.

## Safe commands

```bash
curl -s http://localhost:8000/simulation/status
curl -i http://localhost:8000/health/ready
docker compose ps
docker compose logs --tail 100 booking-service
docker compose logs --tail 100 postgres
docker stats --no-stream
free -h
df -h
```

On Linux, `ss -lnt` can confirm listening sockets without changing state.

## Likely causes

- Intentional latency or CPU simulation
- Slow or blocked PostgreSQL operation
- Increased request volume
- Container or host CPU/memory pressure
- Connection-pool or network delay
- Application regression on a specific route

## Safe immediate actions

Stop generating demonstration traffic and allow bounded simulations to end automatically. Preserve metrics/log evidence, reduce optional load, and resolve a confirmed host capacity or configuration problem through the approved workflow. Do not kill processes or loop restarts.

## Escalation conditions

Escalate if customer requests time out, p95 stays above one second for five minutes after simulations end, database latency rises, resources remain saturated, or code/database analysis is needed.

## Recovery verification

Confirm simulations are inactive, p50/p95/p99 return to baseline, health checks pass, database latency is normal, representative booking calls complete promptly, and the alert clears.

## Information to capture for L2 escalation

Capture the time window, affected routes, latency percentiles, traffic rate, simulation status, database latency/errors, request IDs for slow calls, container stats, disk/memory output, logs, and recent changes.
