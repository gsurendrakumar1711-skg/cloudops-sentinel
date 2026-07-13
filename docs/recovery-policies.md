# Recovery policies

Recovery policy is deterministic selection between a completed diagnostic classification and a fixed local action. Recommendation is read-only:

```bash
curl --fail 'http://localhost:8100/api/v1/recovery-policies/recommend?incident_id=1&diagnostic_run_id=1'
```

Only enabled policies whose probable cause matches and whose category is either the incident category or `any` are eligible. Exact category wins over `any`. No match means manual investigation, not a default action.

| Policy | Category / probable cause | Action | Risk | Approval | Verification |
| --- | --- | --- | --- | --- | --- |
| `booking-service-unavailable-restart` | availability / `booking_service_unavailable` | `restart_booking_service` | low locally | Required | `booking_service_standard` |
| `database-dependency-escalation` | dependency / `database_dependency_failure` | `no_action` and operator escalation | high | No | `database_dependency` |
| `legitimate-high-load-evidence` | latency / `legitimate_high_load` | `collect_evidence` | medium | No | `booking_service_standard` |
| `high-latency-evidence` | latency / `resource_pressure_or_load` | `collect_evidence` | medium | No | `booking_service_standard` |
| `repeated-application-failure-escalate` | any / `repeated_application_failure` | `escalate` | high | No | `booking_service_standard` |

`no_action`, `collect_evidence`, `verify_only`, and `escalate` are recorded as skipped manual attempts and never call the recovery-agent. Only `restart_booking_service` has an executable handler, and that handler has no target parameter.

Policies are seeded idempotently and checked at startup. Disabling one prevents recommendation and execution. Sprint 5 permits only the low-risk booking restart policy to enter orchestration after deterministic safety checks. Retry, cooldown, lock, circuit, and maintenance state cannot turn any non-restart policy into a restart.
