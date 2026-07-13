# Alertmanager integration

Prometheus sends evaluated alerts to `alertmanager:9093`. Alertmanager `v0.32.1` groups notifications by alert name, service, and environment using a 10-second group wait, 30-second group interval, and five-minute repeat interval.

The receiver posts both firing and resolved batches to:

```text
http://incident-service:8100/api/v1/alerts/alertmanager
```

The URL is internal and is not published as a separate webhook port. The incident-service port itself is bound only to localhost for development inspection.

## Authentication

Alertmanager's documented `http_config.authorization.credentials_file` supplies a Bearer token. Compose writes `ALERT_WEBHOOK_TOKEN` to `/tmp/alert_webhook_token` with a restrictive umask immediately before starting Alertmanager. This avoids query-string secrets and keeps credentials out of committed YAML. The token remains a local shared secret; production should use managed secret delivery, TLS, rotation, and network policy.

## Validation

The receiver accepts Alertmanager webhook version `4`, including the bounded optional `notification_reason` field added by Alertmanager 0.32, validates all documented batch and alert fields, bounds maps and text, rejects invalid fingerprints, and extracts only explicit normalized fields. Unknown top-level fields remain forbidden. Sensitive-looking label/annotation keys are removed from the persisted validated payload. Full payloads and authorization data are never logged at INFO; validation diagnostics contain only field locations and error types.

Use `make alertmanager-check` to validate the mounted configuration with `amtool` and the same pinned image.
