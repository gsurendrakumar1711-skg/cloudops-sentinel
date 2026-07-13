# Bounded retry policy

Only `restart_booking_service` can retry. The initial attempt starts with `retry_count=0`; each due retry increments the count immediately before execution. Default `RECOVERY_MAX_RETRIES=3` prevents a fourth retry for the incident.

Failed verification schedules `next_retry_at` using bounded exponential backoff from `RECOVERY_RETRY_BACKOFF_SECONDS`. The timestamp is never earlier than restart cooldown. There is no sleep loop or memory-only scheduler: `POST /api/v1/recovery-orchestrations/{id}/process-retry` processes one persisted due retry.

Database dependency, legitimate load, latency, healthy-service error rate, maintenance, open circuit, unavailable recovery-agent, and missing evidence do not retry. Exhaustion escalates and clears `next_retry_at`; the same incident never resets its count automatically.

