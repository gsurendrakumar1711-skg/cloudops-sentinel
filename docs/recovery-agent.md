# Recovery-agent security boundary

The recovery-agent isolates the smallest necessary local container-control capability from incident-service. It is a Python 3.12 FastAPI service on the internal Compose network.

## Network and authentication

- No host port is published; the agent is reachable only as `recovery-agent:8200` on the Compose network.
- Protected diagnostic/action requests require `RECOVERY_AGENT_TOKEN` and use constant-time token comparison.
- Restart also requires a bounded `X-Request-ID` and `Idempotency-Key`.
- Prometheus scrapes `/metrics` internally. Health endpoints disclose no container data.

## Docker scope

Only recovery-agent mounts `/var/run/docker.sock`. It runs without Compose `privileged`, uses `no-new-privileges`, a read-only root filesystem, and a temporary `/tmp`. Root inside this dedicated container is currently required to access the local socket; this is a material local-development trust boundary.

The Docker client uses the explicitly configured compatible API version (`RECOVERY_AGENT_DOCKER_API_VERSION`, default `1.41`) so application import does not negotiate with or require a daemon. Readiness and fixed diagnostic/action operations are the points that actually exercise the socket. Unit tests inject a fake client and run without a socket.

The code locates a target only through both labels:

```text
com.docker.compose.project=<configured local project>
com.docker.compose.service=booking-service
```

Exactly one match is required. Requests cannot supply a container name, service, image, executable, or restart count.

The agent implements only:

```text
GET  /health/live
GET  /health/ready
GET  /metrics
GET  /api/v1/diagnostics/booking-service
POST /api/v1/actions/restart-booking-service
```

There is no exec, shell, kill, delete, remove, stop-all, image, build, prune, network, volume, or file API. Unknown paths and arbitrary targets return 404.

## Bounded evidence

Diagnostic output includes container found/status/health/restart count, started time, image name, at most the configured recent log-line count (maximum bounded by settings), and snapshot CPU/memory/network totals. It never returns the full inspect object, environment, mounts, Docker auth, or labels. Secret-like log text is redacted.

The restart endpoint calls Docker restart once. Its in-process bounded idempotency cache replays a completed result for the same key and rejects conflicting reuse. Incident-service also enforces a durable unique idempotency key before making the call. There is no retry loop.

## Production limitation

Possession of a Docker socket is effectively host-level authority despite the narrow application API. This design is for the local single-host demonstration. Production should replace it with a stronger orchestrator-specific least-privilege control plane, managed identity, TLS, persistent idempotency, authentication, and authorization.
