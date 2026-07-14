# Screenshot checklist

Capture screenshots only after the final checks pass. Use a clean browser window, hide bookmarks/account details, and redact tokens, passwords, database URLs, passenger personal data, webhook destinations, private repository names, and local machine usernames where appropriate.

| Screenshot | Page / command | Action required | Must be visible | Hide or redact |
| --- | --- | --- | --- | --- |
| Repository structure | GitHub repository root or `tree`/IDE | Expand `.github`, `docs`, `observability`, `scripts`, `services` | Professional layout and README | Local paths, unrelated tabs |
| Seven healthy services | `docker compose ps` | Start with `docker compose up -d` and wait | Seven services, healthy state, loopback published ports | Container IDs if desired; terminal username/path |
| Booking Swagger | `http://localhost:8000/docs` | Expand booking create/list operations | API title, schemas, endpoints | Real passenger data |
| Incident Swagger | `http://localhost:8100/docs` | Expand alerts/diagnostics/orchestration routes | Controlled API groups | Tokens and request headers |
| Booking dashboard | `http://localhost:3000/d/cloudops-booking-overview` | Generate a few local booking/health requests | Request rate, latency, readiness panels | Grafana password, unrelated browser UI |
| Recovery dashboard | `http://localhost:3000/d/cloudops-incident-recovery` | Create a synthetic incident and refresh | Incident/recovery/reliability panels | Incident descriptions containing sensitive data |
| Prometheus targets | `http://localhost:9090/targets` | Wait for all scrapes | Three application targets in `UP` state | Internal host details beyond local service names |
| Prometheus rules | `http://localhost:9090/rules` | Expand booking and recovery groups | Rule names, state, expressions | Nothing sensitive should appear |
| Alertmanager alert | `http://localhost:9093` | Use a controlled local firing scenario | Alert name, labels, grouped status | Token, external URLs, machine data |
| Incident record | `http://localhost:8100/docs` API response or formatted terminal output | Retrieve one synthetic incident | Number, severity, status, occurrence count | Fingerprint if reused externally; passenger data |
| Diagnostic report | Incident diagnostics API response | Run combined diagnostics | Check categories/statuses and bounded evidence | Logs containing identifiers; all credentials |
| Probable-cause classification | Diagnostic response | Highlight probable cause and confidence | “probable cause,” confidence, recommendation | Raw internal URLs if not needed |
| Recovery policy | Policy recommendation response | Query with controlled incident/run IDs | Action, risk, approval, verification profile | No tokens |
| Successful orchestration | Orchestration response/timeline | Use the deterministic test-backed or approved local demo path | Succeeded state, attempt, postchecks, audit event | Idempotency/request keys if shared publicly |
| Cooldown blocked response | API/test output | Attempt second controlled orchestration during cooldown | `COOLDOWN_ACTIVE`, no second restart | Internal IDs if unnecessary |
| Maintenance blocked response | API/test output | Enable local maintenance, evaluate, then disable | Maintenance reason and blocked decision | Operator identity if personal |
| Circuit-open state | Deterministic test output or recovery-state API in a controlled lab | Use test-backed circuit scenario; do not loop live restarts | Open state, counters/reset time | Do not show forced destructive commands |
| Notification list | `/api/v1/notifications` via Swagger/terminal | Filter a synthetic incident | Channel, event, status, bounded message | Webhook recipient/URL and personal email |
| Reliability summary | `http://localhost:8100/api/v1/reliability/summary` | Complete controlled incident scenarios | MTTD/MTTA/MTTR/recovery fields | Incident identifiers if not relevant |
| Test results | Local terminal or CI artifact summary | Run all three suites | `39 passed`, `120 passed`, `6 passed` | Host username and local paths |
| CI pipeline | GitHub Actions run summary | Run PR/main/manual workflow | All 11 jobs and green final summary | Repository secrets and unrelated workflows |
| Security scan summary | CI job summaries/artifacts | Open Ruff/Bandit/Gitleaks/pip-audit/Trivy results | Tool names, pass/fail, image/service scope | Full vulnerable paths if sensitive; never tokens |

Recommended order for a portfolio README gallery: architecture, healthy services, booking Swagger, incident Swagger, both dashboards, Prometheus targets, incident/diagnostic/policy flow, recovery safety states, test results, CI, and security summary.
