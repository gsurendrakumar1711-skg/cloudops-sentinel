# Incident database schema

Incident objects live in PostgreSQL schema `incident_management`; booking tables remain unchanged.

| Table | Purpose | Key controls |
| --- | --- | --- |
| `services` | Monitored service catalogue | unique indexed name, controlled criticality, enabled flag |
| `incidents` | Current incident identity and lifecycle | unique incident number, controlled severity/status, indexed fingerprint and correlation tuple |
| `alert_events` | Validated firing/resolved evidence | required incident FK, indexed fingerprint, JSONB sanitized payload |
| `audit_logs` | Actor/action/state audit trail | optional incident FK, controlled actor type, JSONB bounded details |
| `recovery_attempts` | Sprint 4/5 persistence foundation only | controlled status, unique attempt number per incident; no execution code |
| `incident_comments` | Bounded operator notes | required incident FK, 2,000-character constraint, executable HTML rejected |

Service deletion is restricted while incidents reference it. Incident child records also use restrictive foreign keys; no API deletes incidents or audit history. UTC-aware timestamps are used throughout.

The migration safely creates the schema, tables, indexes, constraints, and a development booking-service catalogue record without altering the existing booking migration or PostgreSQL volume.
