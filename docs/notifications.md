# Notifications

Each controlled event can create three durable channel records:

- `log`: structured bounded event, marked sent.
- `webhook`: optional URL, bounded timeout/attempts; absent URL is skipped.
- `email_stub`: persists/logs intended delivery and is explicitly skipped because no real provider exists.

Events cover incident creation, recovery start/success/failure, retry scheduling, circuit opening, escalation, and recovery. Messages contain only incident number, service, severity/status, action/result, attempt count, probable cause, duration, and next action. Tokens, database URLs, raw payloads, and full logs are excluded.

`GET /api/v1/notifications` supports controlled filters and bounded pagination. Production needs authenticated providers, managed secrets, destination allowlisting, and stronger delivery/dead-letter handling.

