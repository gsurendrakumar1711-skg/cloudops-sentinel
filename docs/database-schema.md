# Incident database schema

Incident objects live in PostgreSQL schema `incident_management`; booking tables remain unchanged. Migration `20260713_0002` is forward-only from the Sprint 3 revision and does not rewrite existing data.

| Table | Purpose | Key controls |
| --- | --- | --- |
| `services` | Monitored service catalogue | Unique indexed name, controlled criticality, enabled flag |
| `incidents` | Current incident identity and lifecycle | Unique incident number, controlled severity/status, indexed correlation tuple |
| `alert_events` | Validated firing/resolved evidence | Incident FK, indexed fingerprint, sanitized JSONB payload |
| `audit_logs` | Actor/action/state audit trail | Optional incident FK, bounded JSONB details |
| `incident_comments` | Bounded operator notes | Incident FK and 2,000-character constraint |
| `diagnostic_runs` | One L1, L2, or combined evidence/classification execution | Incident FK, controlled trigger/status/confidence, bounded summary, JSONB evidence/recommendations |
| `diagnostic_checks` | Individual persisted check outcomes | Diagnostic-run FK, controlled category/status, duration and sanitized JSONB details |
| `recovery_policies` | Deterministic allowlisted policy catalogue | Unique name, controlled action/risk, enabled and approval flags, verification profile |
| `recovery_attempts` | Durable manual action record | Incident/policy/diagnostic FKs, globally unique idempotency key, JSONB precheck/execution/postcheck, controlled status |
| `recovery_orchestrations` | Persistent recovery state machine | Incident/diagnostic/policy FKs, eligibility, bounded retry, cooldown, lock key, circuit and escalation state |
| `service_recovery_state` | Per-service coordination | Unique service/environment, lock TTL/owner, cooldown, circuit counters/times, maintenance state |
| `notifications` | Bounded local delivery records | Controlled channel/status, incident/orchestration FKs, bounded message/attempt/failure fields |
| `reliability_measurements` | One reliability row per incident | MTTD, MTTA, MTTR, recovery duration, attempt count and success |

All timestamps are UTC-aware. Diagnostic and recovery records remain after incident state changes. Relationships use restrictive foreign keys and no API deletes incidents, evidence, policies, attempts, or audit history.

Evidence JSON is sanitized and bounded before persistence. It excludes secret values, complete environments, Docker inspect objects, mounts, auth data, and unbounded logs. The schema stores *probable cause* and confidence, not a guaranteed root cause.

Recovery attempts are persisted in `running` state before the recovery-agent is called. An optional orchestration FK links Sprint 5 attempts to their state machine. Success, failure, or skipped outcome and verification evidence are committed afterward. The unique idempotency key prevents the same request from executing twice.
