# Repeated application failure

## Meaning

The same incident occurred at least three times or container evidence reports at least two restarts. The classifier reports `repeated_application_failure` with high confidence in the pattern, not certainty about its underlying defect.

## Client/business impact

Intermittent booking availability and repeated disruption can create failed or duplicated client workflows. Repeated restarts can hide evidence and increase impact.

## L1 checks

- Review occurrence count, recent alert events, transitions, and audit history.
- Capture bounded application logs and container restart count.
- Check liveness/readiness, database signal, DNS/TCP, and recent 5xx evidence.

## L2 checks

- Verify the count threshold and time context.
- Compare failures with configuration, dependency, traffic, and resource evidence.
- Prefer a more specific dependency diagnosis only when its required evidence is complete.

## Safe commands

```bash
docker compose ps
docker compose logs --tail 100 booking-service
make diagnostic-demo INCIDENT_ID=<id>
curl --fail 'http://localhost:8100/api/v1/incidents/<id>/timeline'
```

## Probable causes

- Persistent startup/runtime defect.
- Dependency flapping or repeated readiness loss.
- Resource exhaustion.
- Configuration or migration defect.

## Allowed actions

- Select `repeated-application-failure-escalate`.
- Preserve evidence and hand off to the owning engineer with the diagnostic run and timeline.
- Keep the incident active until a durable fix is verified.

## Prohibited actions

- Another restart through Sprint 4 recovery policy.
- Retry loops, cooldown orchestration, circuit breakers, or background remediation.
- Deleting containers/volumes or rewriting migrations to clear symptoms.

## Escalation criteria

The repeated-failure classification is itself an escalation criterion. Escalate sooner for data risk, growing client impact, dependency instability, or ambiguous container identity.

## Verification

After an owner applies a separately approved fix, run a new combined diagnostic and the standard read-only checks. Confirm stability over the agreed observation window; do not infer stability merely from one liveness response.
