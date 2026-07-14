# CloudOps Sentinel demo guide

This guide uses Windows PowerShell from `D:\cloudops-sentinel`. Run it only against the local Compose project. Commands are bounded and preserve named volumes.

## 1. Prepare and start

```powershell
Set-Location D:\cloudops-sentinel
Copy-Item .env.example .env
notepad .env
docker compose config --quiet
docker compose build
docker compose up -d
docker compose ps
```

Replace every `change-me-local-only` value in `.env`. Keep published ports bound to their defaults. Expected result: seven services appear; PostgreSQL and recovery-agent have no host port; health states become `healthy` within roughly two minutes.

For a quick fully guarded demonstration instead, run:

```powershell
.\.venv\Scripts\python.exe scripts\e2e_verify.py --smoke
```

The script starts, checks, and safely shuts down the project. It never uses `down -v`.

## 2. Verify service health

```powershell
curl.exe --fail http://localhost:8000/health/live
curl.exe --fail http://localhost:8000/health/ready
curl.exe --fail http://localhost:8100/health/live
curl.exe --fail http://localhost:8100/health/ready
curl.exe --fail http://localhost:9090/-/ready
curl.exe --fail http://localhost:9093/-/ready
curl.exe --fail http://localhost:3000/api/health
docker compose exec -T recovery-agent python -c "import urllib.request; r=urllib.request.urlopen('http://localhost:8200/health/ready', timeout=3); print(r.status)"
```

Expected output is `alive`/`ready`, HTTP success, and `200` from the internal agent check. Screenshot moment: `docker compose ps` with all seven healthy and only loopback ports exposed.

## 3. Create and read a booking

```powershell
$booking = @{
  passenger_name = "Demo Traveler"
  flight_number = "AI101"
  origin = "DEL"
  destination = "LHR"
  booking_status = "confirmed"
} | ConvertTo-Json

$createdBooking = Invoke-RestMethod `
  -Method Post `
  -Uri http://localhost:8000/api/bookings `
  -ContentType application/json `
  -Body $booking
$createdBooking
Invoke-RestMethod http://localhost:8000/api/bookings
```

Expected: the POST returns an integer `id`, UTC `created_at`, and the supplied bounded fields; the list includes the same ID. Screenshot moment: booking Swagger at `http://localhost:8000/docs`, with example values only.

## 4. Open Grafana dashboards

- Grafana home: `http://localhost:3000`
- Booking dashboard: `http://localhost:3000/d/cloudops-booking-overview`
- Incident/recovery dashboard: `http://localhost:3000/d/cloudops-incident-recovery`

Sign in with the local values from `.env`; never show the password in a screenshot. Refresh after generating booking and health requests. Expected: provisioned Prometheus data source and both dashboards without manual import.

## 5. Inspect Prometheus

- Targets: `http://localhost:9090/targets`
- Rules: `http://localhost:9090/rules`
- Graph: `http://localhost:9090/graph`

Expected: `booking-service`, `incident-service`, and `recovery-agent` targets are `UP`; booking and recovery rule groups load. Screenshot the targets and expanded rules without unrelated browser details.

## 6. Inspect Alertmanager

Open `http://localhost:9093`. The receiver routes internally to incident-service. Its bearer token is delivered through a credentials file and must never be displayed. A controlled firing alert appears after the manual injection below or after Prometheus evaluates a demo failure.

## 7. Inject a safe synthetic incident

This creates a warning incident without stopping or corrupting a service.

```powershell
$tokenLine = Get-Content .env | Where-Object { $_ -match '^ALERT_WEBHOOK_TOKEN=' } | Select-Object -First 1
$alertToken = $tokenLine.Split('=', 2)[1]
$fingerprint = [guid]::NewGuid().ToString('N').Substring(0, 24)
$now = (Get-Date).ToUniversalTime().ToString('o')
$payload = @{
  version = '4'
  groupKey = '{}:DemoSyntheticAlert'
  truncatedAlerts = 0
  status = 'firing'
  receiver = 'incident-service-webhook'
  groupLabels = @{ alertname = 'DemoSyntheticAlert' }
  commonLabels = @{}
  commonAnnotations = @{}
  externalURL = 'http://alertmanager:9093'
  alerts = @(@{
    status = 'firing'
    labels = @{
      alertname = 'DemoSyntheticAlert'
      service = 'booking-service'
      environment = 'development'
      category = 'verification'
      severity = 'warning'
    }
    annotations = @{
      summary = 'Controlled demo alert'
      description = 'Non-destructive incident workflow demonstration.'
    }
    startsAt = $now
    endsAt = '0001-01-01T00:00:00Z'
    generatorURL = 'http://prometheus:9090/graph'
    fingerprint = $fingerprint
  })
} | ConvertTo-Json -Depth 8

$headers = @{ Authorization = "Bearer $alertToken" }
$first = Invoke-RestMethod -Method Post -Uri http://localhost:8100/api/v1/alerts/alertmanager -Headers $headers -ContentType application/json -Body $payload
$second = Invoke-RestMethod -Method Post -Uri http://localhost:8100/api/v1/alerts/alertmanager -Headers $headers -ContentType application/json -Body $payload
$incidentId = $first.results[0].incident_id
$first
$second
Invoke-RestMethod "http://localhost:8100/api/v1/incidents/$incidentId"
```

Expected: first action `created`, second action `deduplicated`, one incident with `occurrence_count` 2, two alert events, and audit entries. Clear `$alertToken` after use:

```powershell
$alertToken = $null
$headers = $null
```

## 8. Run deterministic diagnostics

```powershell
$diagnosticBody = @{ level = 'combined'; actor = 'demo-operator' } | ConvertTo-Json
$diagnostic = Invoke-RestMethod `
  -Method Post `
  -Uri "http://localhost:8100/api/v1/incidents/$incidentId/diagnostics" `
  -ContentType application/json `
  -Body $diagnosticBody
$diagnostic
Invoke-RestMethod "http://localhost:8100/api/v1/incidents/$incidentId/timeline"
```

Expected: `completed` or `partial`, bounded L1 checks, a probable cause and confidence, recommendations, and persisted timeline/audit evidence. A healthy synthetic warning will usually be `undetermined`; that is correct and must not trigger a restart.

## 9. Demonstrate manual recovery

Manual recovery needs real booking-unavailable evidence. Before this portion, set `AUTO_RECOVERY_ENABLED=false` in `.env` and recreate only incident-service:

```powershell
docker compose up -d --force-recreate incident-service
docker compose stop booking-service
```

Repeat the injection from step 7 with these changes: alert name `BookingServiceDown`, category `availability`, severity `critical`, and a new fingerprint. Store the returned ID in `$incidentId`, then run combined diagnostics as in step 8.

```powershell
$recommendation = Invoke-RestMethod "http://localhost:8100/api/v1/recovery-policies/recommend?incident_id=$incidentId&diagnostic_run_id=$($diagnostic.id)"
$recommendation
$policyId = $recommendation.matched_policy.id
$attemptBody = @{
  policy_id = $policyId
  actor = 'demo-operator'
  approval_confirmed = $true
  idempotency_key = "demo-$incidentId-$([guid]::NewGuid().ToString('N'))"
} | ConvertTo-Json
$attempt = Invoke-RestMethod `
  -Method Post `
  -Uri "http://localhost:8100/api/v1/incidents/$incidentId/recovery-attempts" `
  -ContentType application/json `
  -Body $attemptBody
$attempt
curl.exe --fail http://localhost:8000/health/ready
```

Expected: low-risk `restart_booking_service`, manual approval required, exactly one agent action, all standard postchecks passing, attempt `succeeded`, and incident `recovered` rather than `resolved`. If evidence differs, recovery must be rejected; do not bypass it.

## 10. Demonstrate automatic recovery

Set both automatic flags to `true` in `.env`, optionally use a short local-only cooldown such as 10 seconds, and recreate incident-service:

```powershell
docker compose up -d --force-recreate incident-service
docker compose stop booking-service
```

Inject a new critical `BookingServiceDown` payload with a new fingerprint. The HTTP 202 response returns after persistence; poll the incident and orchestrations:

```powershell
Start-Sleep -Seconds 15
Invoke-RestMethod "http://localhost:8100/api/v1/incidents/$incidentId"
Invoke-RestMethod "http://localhost:8100/api/v1/incidents/$incidentId/orchestrations"
curl.exe --fail http://localhost:8000/health/ready
```

Expected: automatic diagnostic, exact eligibility decision, one restart, postchecks, and recovered state. Do not repeat the stop loop if it fails; inspect the timeline and runbook.

## 11. Verify cooldown

```powershell
Invoke-RestMethod http://localhost:8100/api/v1/recovery-state/booking-service
```

Immediately after a real attempt, `cooldown_active` should be true. The deterministic regression for a blocked second restart is:

```powershell
docker build --target test --tag cloudops-sentinel-incident-service-test:demo services/incident-service
docker run --rm --read-only --tmpfs /tmp:rw,noexec,nosuid,size=128m --cap-drop ALL --security-opt no-new-privileges:true cloudops-sentinel-incident-service-test:demo python -m pytest -q tests/test_orchestration_api.py::test_cooldown_blocks_second_service_restart_with_409
```

Expected: test passes and no second restart occurs.

## 12. Verify maintenance mode

```powershell
$on = @{ enabled = $true; actor = 'demo-operator'; reason = 'controlled demo maintenance' } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri http://localhost:8100/api/v1/recovery-state/booking-service/maintenance -ContentType application/json -Body $on
Invoke-RestMethod http://localhost:8100/api/v1/recovery-state/booking-service/maintenance
$off = @{ enabled = $false; actor = 'demo-operator'; reason = 'demo maintenance complete' } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri http://localhost:8100/api/v1/recovery-state/booking-service/maintenance -ContentType application/json -Body $off
```

Expected: both changes are persisted and audited. The matching regression test proves manual/automatic orchestration cannot bypass maintenance.

## 13. Demonstrate high CPU without restart

```powershell
$cpu = @{ duration_seconds = 10; intensity_percent = 30 } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri http://localhost:8000/simulation/cpu -ContentType application/json -Body $cpu
Invoke-RestMethod http://localhost:8000/simulation/status
docker compose ps booking-service
```

The bounded simulation ends automatically. High-load classification recommends evidence/capacity investigation, not restart. Validate that decision with `python -m pytest tests/test_classifiers.py` in the incident test image. Do not use host stress tools or unbounded load.

## 14. Demonstrate the circuit breaker safely

Do not force three live failures. Use the deterministic persisted-state tests:

```powershell
docker run --rm --read-only --tmpfs /tmp:rw,noexec,nosuid,size=128m --cap-drop ALL --security-opt no-new-privileges:true cloudops-sentinel-incident-service-test:demo python -m pytest -q tests/test_orchestration_controls.py tests/test_orchestration_api.py::test_circuit_opens_escalates_and_blocks_further_recovery
Invoke-RestMethod http://localhost:8100/api/v1/recovery-state/booking-service
```

Expected: closed → open → half-open → closed behavior passes in isolated test state, open state blocks a later action, and the live API remains readable.

## 15. Review reliability and notifications

```powershell
Invoke-RestMethod http://localhost:8100/api/v1/reliability/summary
Invoke-RestMethod 'http://localhost:8100/api/v1/notifications?page=1&page_size=20'
```

Expected: null-safe MTTD/MTTA/MTTR/recovery fields and durable bounded notification records. Local email delivery is intentionally a stub; webhook may be `skipped` when no URL is configured.

## 16. Safe shutdown

```powershell
docker compose down
docker compose ps --all
docker volume ls --format '{{.Name}}' | Select-String 'cloudops_sentinel_'
```

Expected: no project containers remain and all four named volumes are still listed.

## Screenshot moments

Use [screenshots-checklist.md](screenshots-checklist.md). Best moments are healthy Compose state, both Swagger pages, both dashboards, Prometheus targets/rules, one incident and diagnostic report, policy/attempt/postcheck evidence, cooldown/maintenance/circuit safety output, reliability summary, all tests, CI summary, and security scans. Redact every credential and personal value.

## Troubleshooting

- **Required variable error:** compare `.env` keys with `.env.example`; do not print the file into shared logs.
- **Port occupied:** choose a different loopback port in `.env`; never change the host IP to `0.0.0.0`.
- **Service unhealthy:** use `docker compose ps` and `docker compose logs --tail 100 <service>`.
- **Recovery-agent not ready:** confirm Docker Desktop is running and inspect only recovery-agent logs; never mount the socket elsewhere.
- **Prometheus target down:** check service readiness and `docker compose logs --tail 100 prometheus`.
- **Grafana dashboard absent:** validate provisioning with `python scripts/validate_observability.py` and inspect Grafana logs.
- **Recovery rejected:** treat the reason as a safety result; inspect evidence, maintenance, cooldown, circuit, lock, policy, and agent state.
- **E2E interruption:** run `docker compose down`; volumes remain.

## Reset while preserving data

```powershell
docker compose down
docker compose up -d
```

This recreates containers/network and retains bookings, incidents, Prometheus data, Grafana data, and Alertmanager state.

## Prohibited commands

Never use `docker compose down -v`, `docker volume rm`, volume/system/container/image prune commands, destructive database deletion, `git clean -fd[x]`, `git reset --hard`, privileged containers, or arbitrary recovery-agent commands. Do not expose PostgreSQL/recovery-agent, print `.env`, or commit real credentials.
