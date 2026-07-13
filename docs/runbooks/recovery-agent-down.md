# Recovery-agent down

## Meaning

The internal recovery-agent readiness check or protected API is unavailable. Diagnostics lose container/resource evidence and manual restart execution is unavailable; incident ingestion and non-container checks may continue.

## Client/business impact

The booking API is not necessarily affected, but operators cannot use the controlled recovery path. Diagnostic confidence may fall from high to medium or a run may be partial.

## L1 checks

- Check Compose state and agent readiness from inside its container/network.
- Inspect bounded agent startup logs.
- Confirm Docker Engine is available and the socket mount exists only on recovery-agent.
- Confirm the configured Compose project label matches the running project without printing tokens.

## L2 checks

- Distinguish authentication errors (401/403), missing container identity (404/409), Docker readiness failure (503), and network/TCP failure.
- Verify incident-service can still reach its database and booking endpoints.

## Safe commands

```bash
docker compose ps recovery-agent
docker compose logs --tail 100 recovery-agent
docker compose up -d recovery-agent
docker compose exec -T recovery-agent python -c "import urllib.request; urllib.request.urlopen('http://localhost:8200/health/ready', timeout=3)"
```

## Probable causes

- Docker Engine/socket unavailable to the dedicated agent.
- Token or Compose project configuration mismatch.
- Agent process startup failure.
- Internal network or health-check failure.

## Allowed actions

- Restore the existing recovery-agent service with Compose and rerun diagnostics.
- Continue read-only manual investigation without container evidence.
- Escalate when socket/host access or configuration changes are required.

## Prohibited actions

- Mounting the Docker socket into incident-service or any other application container.
- Publishing the agent port to the host.
- Bypassing the agent with arbitrary Docker commands, exec, kill, remove, or prune.
- Logging/printing the shared token.

## Escalation criteria

Escalate when Docker readiness remains unavailable, authentication cannot be restored safely, container identity is ambiguous, host permissions must change, or booking recovery is time-critical.

## Verification

Confirm agent readiness internally, authenticated fixed diagnostic behavior, Prometheus target health, and that an unknown path returns 404. Do not perform a restart merely to test recovery-agent availability.
