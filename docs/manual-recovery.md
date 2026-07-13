# Manual recovery

Manual recovery begins only after an operator runs diagnostics and reviews a policy recommendation. Alert ingestion never invokes this workflow.

## Workflow

1. Run combined diagnostics and inspect every check.
2. Request a recommendation with the incident and diagnostic-run IDs.
3. Confirm the policy, probable cause, risk, verification profile, and current lifecycle state.
4. For the restart policy, explicitly set `approval_confirmed` to true and supply a new idempotency key.
5. Incident-service persists a running attempt and precheck before calling the agent.
6. The agent performs exactly one allowlisted booking-service restart.
7. Incident-service waits one configured startup grace period and performs one verification pass.
8. Successful verification marks the attempt succeeded and the incident recovered. Failure marks the attempt failed and leaves the incident active.

```bash
curl --fail-with-body -X POST \
  -H 'Content-Type: application/json' \
  -d '{
    "policy_id": 1,
    "actor": "local-operator",
    "approval_confirmed": true,
    "idempotency_key": "incident-1-restart-20260713-01"
  }' \
  http://localhost:8100/api/v1/incidents/1/recovery-attempts
```

The key must be 8–128 characters using letters, digits, `.`, `_`, `:`, or `-`. Reusing it returns HTTP 409 and cannot execute a second restart. Missing approval returns 403. Disabled/mismatched policy or missing completed diagnostic returns 400; invalid lifecycle or duplicate state returns 409; agent unavailability returns 503 after failure persistence.

Non-restart policies use the same endpoint for an auditable operator acknowledgement. They are persisted as `skipped`, do not contact recovery-agent, do not alter the incident, and carry their recommendation in the result.

## Safe operator commands

```bash
docker compose ps
docker compose logs --tail 100 incident-service
docker compose logs --tail 100 recovery-agent
make diagnostic-demo INCIDENT_ID=1
make manual-recovery-demo INCIDENT_ID=1 POLICY_ID=1 IDEMPOTENCY_KEY=incident-1-restart-01
docker compose down
```

Never use volume-removing/pruning commands, arbitrary Docker actions, or repeated manual restarts as a substitute for escalation.
