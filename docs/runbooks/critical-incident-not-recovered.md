# Critical incident not recovered

## Meaning

At least one critical incident has remained active for ten minutes. Recovery may be blocked, unsuccessful, or not eligible.

The alert's own incident is excluded from the active critical booking-incident gauge. Repeated five-minute Alertmanager notifications deduplicate into the same active lifecycle incident and never trigger booking diagnostics or restart.

## Business impact

Customers or agents may be unable to complete booking operations for a sustained period.

## L1 checks

- Identify the active critical incident and review its chronological timeline.
- Confirm diagnostics, eligibility reason, recovery state, and notification delivery.
- Check booking health, Prometheus targets, PostgreSQL, incident-service, and recovery-agent.
- Confirm the current alert is not merely historical synthetic verification evidence before resolving it.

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

After service health and monitoring are revalidated, resolve a synthetic or completed escalated incident through the public API. Supply a named actor and a specific bounded summary; do not edit the database directly:

```bash
curl --fail-with-body \
  --request POST \
  --header 'Content-Type: application/json' \
  --data '{"actor":"local-verification-operator","resolution_summary":"Local Sprint verification completed; service health and monitoring were revalidated after the critical-alert lifecycle hotfix."}' \
  'http://localhost:8100/api/v1/incidents/INCIDENT_ID/resolve'
```

## Probable causes

Ineligible diagnosis, blocked safety control, repeated restart failure, unavailable recovery-agent, database outage, or an unresolved application defect.

## Prohibited actions

Do not disable this alert, extend the repeat interval as a substitute for lifecycle handling, restart on recovery/meta or unrelated CPU/latency alerts, delete data, prune Docker, or communicate recovery before verification.

## Escalation criteria

The alert is itself an escalation criterion. Assign incident ownership and engage service/database specialists according to evidence.

## Verification

Require restored health/readiness/business reads, a resolved lifecycle state with summary/audit evidence, an inactive Alertmanager result after a normal evaluation cycle, and no new correlated duplicate. Historical duplicates must be resolved individually through the API after verification; do not merge or delete their evidence.

## Client communication guidance

Use a regular update cadence with confirmed impact, mitigation status, current owner, and next checkpoint. Avoid speculative causes or ETAs.
