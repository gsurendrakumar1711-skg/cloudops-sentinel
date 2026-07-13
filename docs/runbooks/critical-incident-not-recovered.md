# Critical incident not recovered

## Meaning

At least one critical incident has remained active for ten minutes. Recovery may be blocked, unsuccessful, or not eligible.

## Business impact

Customers or agents may be unable to complete booking operations for a sustained period.

## L1 checks

- Identify the active critical incident and review its chronological timeline.
- Confirm diagnostics, eligibility reason, recovery state, and notification delivery.
- Check booking health, Prometheus targets, PostgreSQL, incident-service, and recovery-agent.

## L2 checks

- Determine whether the incident is application, dependency, resource, or configuration owned.
- Review failed mitigation and all recent changes.
- Confirm whether a broader incident commander is required.

## Safe commands

```bash
curl --fail 'http://localhost:8100/api/v1/incidents?severity=critical'
docker compose ps
docker compose logs --tail 100 booking-service
docker compose logs --tail 100 postgres
```

## Probable causes

Ineligible diagnosis, blocked safety control, repeated restart failure, unavailable recovery-agent, database outage, or an unresolved application defect.

## Prohibited actions

Do not disable controls, restart on unrelated CPU/latency alerts, delete data, prune Docker, or communicate recovery before verification.

## Escalation criteria

The alert is itself an escalation criterion. Assign incident ownership and engage service/database specialists according to evidence.

## Verification

Require restored health/readiness/business reads, a recovered lifecycle state, persisted MTTR, and explicit later resolution.

## Client communication guidance

Use a regular update cadence with confirmed impact, mitigation status, current owner, and next checkpoint. Avoid speculative causes or ETAs.

