# Final verification matrix

Results below are from local verification on 2026-07-14. The GitHub workflow is statically validated, but its hosted run remains pending until the repository owner pushes the branch.

| Module | Purpose | Validation method | Expected result | Actual result | Status | Evidence location |
| --- | --- | --- | --- | --- | --- | --- |
| Booking APIs | Create/list travel bookings safely | Booking tests and live E2E scenario | Valid create/read; invalid request rejected | 39 tests passed; booking 4 created/read live | PASS | `test_bookings.py`; E2E summary |
| PostgreSQL | Durable booking/incident storage | Readiness and post-shutdown volume check | Private, healthy, retained | Healthy; data volume retained | PASS | E2E `core_endpoints`, `volume_preservation` |
| Migrations | Version both owned schemas | Alembic upgrade/head/check | Both histories at head with no drift | Incident `20260714_0004`; booking at head; no new operations | PASS | Smoke E2E; `alembic check` |
| Health checks | Separate liveness/readiness | Tests and seven-service health wait | All seven healthy | All seven healthy | PASS | Health tests; E2E `seven_service_health` |
| Logging | Correlated, bounded operational logs | Tests and Compose review | JSON/request ID; bounded rotation | Tests passed; 10 MB x 3 rotation on all services | PASS | Observability tests; `docker-compose.yml` |
| Metrics | Controlled Prometheus telemetry | Tests, live query, and AST label validator | Metrics exposed; controlled labels; meta incidents excluded | 43 metrics validated; active critical fell to zero without counting meta incidents | PASS | `test_health_metrics.py`; live Prometheus API |
| Prometheus | Scrape/evaluate signals | `promtool` and live targets API | Valid config; three targets up | Config valid; three targets up | PASS | `make prometheus-check`; E2E summary |
| Alert rules | Detect booking/recovery symptoms | `promtool` and metadata validator | 11 unique rules with runbooks | 11 valid rules | PASS | `booking-service.yml` |
| Alertmanager | Group and route authenticated alerts | `amtool` and firing/resolved synthetic ingestion | Valid config; internal receiver and resolved delivery work | Config valid; resolved delivery closed incident 29; replay no-op | PASS | Native `amtool`; live lifecycle scenario |
| Incident ingestion | Validate and persist alerts | Incident tests and E2E | Durable HTTP 202 path | Tests and live synthetic path passed | PASS | `test_webhook_creation.py`; E2E summary |
| Incident deduplication | Correlate repeated alerts for the active lifecycle | Tests, an hours-old duplicate post, and exact replay | Earliest exact active incident incremented without new incident | Incident 14 proved post-window canonical selection; incident 30 replay reached occurrence 2 | PASS | `test_deduplication.py`; live lifecycle scenarios |
| Alert resolution | Close the canonical incident idempotently | Tests and live firing/resolved/replay | Resolved event/audit persisted; replay creates nothing | Incidents 29 and 30 resolved; duplicate resolved deliveries returned no-op | PASS | `test_deduplication.py`; live lifecycle scenarios |
| Incident lifecycle | Enforce controlled states and escalated resolution | Lifecycle tests and cleanup API | Actor/summary required; invalid/terminal rejected | Manual escalated resolution persisted actor, summary, timestamp, and request ID | PASS | `test_lifecycle.py`; cleanup audit timelines |
| Audit events | Preserve action history | Timeline/API tests | Actions recorded | Creation, dedup, resolved alert, manual resolution, diagnostics, and recovery covered | PASS | Incident tests; timeline API |
| L1 diagnostics | Gather bounded evidence | L1 tests and live combined run | Persist pass/fail/error evidence | Live incident diagnosed; tests passed | PASS | `test_l1_checks.py`; E2E summary |
| L2 classifier | Deterministic probable cause | Classifier tests | Seven safe classifications | All classifier tests passed | PASS | `test_classifiers.py` |
| Recovery policies | Separate recommendation/action | Recovery tests | Exact enabled match; safe alternatives | Policy matrix passed | PASS | `test_recovery.py` |
| Recovery-agent | Isolate fixed Docker action | Six tests and internal health | Authenticated fixed paths only | 6 passed; internal target healthy | PASS | `services/recovery-agent/tests/test_agent.py` |
| Manual recovery | Require approval | Recovery/orchestration tests | Approved bounded action only | Controlled matrix passed | PASS | Orchestration tests |
| Automatic recovery | Restrict alert-triggered action | Automatic/eligibility tests and live restart count | Critical BookingServiceDown only; recovery-system alerts blocked | Six system alerts blocked; incident 29 had no orchestration/attempt; restart count stayed 0 | PASS | Automatic/eligibility tests; live lifecycle scenario |
| Recursive alert safety | Prevent monitoring/recovery feedback | Metric tests and normal evaluation cycle | Meta incident excluded; alert clears after real incidents close | Prometheus and Alertmanager both reached zero alerts | PASS | `test_health_metrics.py`; live APIs |
| Historical synthetic cleanup | Close verified local evidence without deletion | Public incident API and audit verification | Named artifacts resolved with exact operator summary | Original nine plus discovered incident 28 resolved; zero stale synthetic critical active | PASS | Incident API responses and timelines |
| Idempotency | Prevent duplicate execution | Recovery/agent replay tests | Same key cannot execute twice | Replay tests passed | PASS | `test_recovery.py`; `test_agent.py` |
| Locks | Serialize recovery | Control tests | Contention/stale/owner rules hold | Lock matrix passed | PASS | `test_orchestration_controls.py` |
| Cooldown | Prevent restart bursts | API/control tests | Immediate repeat blocked | Cooldown matrix passed | PASS | Controlled recovery matrix |
| Retries | Bound repetition | Schedule/API tests | Backoff and maximum enforced | Retry matrix passed | PASS | Orchestration tests |
| Circuit breaker | Stop repeated failures | Control/API tests | Closed/open/half-open behavior | Circuit matrix passed | PASS | Orchestration tests |
| Maintenance mode | Respect change boundaries | Maintenance tests | Recovery blocked/audited | Maintenance matrix passed | PASS | Orchestration tests |
| Escalation | Hand off unsafe cases | Eligibility tests | Controlled escalation reasons | Escalation matrix passed | PASS | `app/orchestration/escalation.py`; tests |
| Notifications | Persist bounded outcomes | Notification tests | Redacted delivery records | Notification matrix passed | PASS | `test_notifications_reliability.py` |
| Reliability metrics | Measure incident/recovery time | Reliability tests/API | Null-safe timing/rates | Reliability matrix passed | PASS | Reliability tests/API |
| Grafana booking dashboard | Visualize booking health | JSON parse and live API | Provisioned UID discoverable | UID discovered live | PASS | `booking-service-overview.json`; E2E |
| Grafana recovery dashboard | Visualize recovery safety | JSON parse and live API | Provisioned UID discoverable | UID discovered live | PASS | `incident-recovery-overview.json`; E2E |
| Docker Compose | Reproduce seven services | Config, build, E2E | Valid hardened local stack | Build passed; seven healthy | PASS | `docker-compose.yml`; E2E |
| Tests | Prevent regressions | Three complete suites | Existing plus hotfix regressions pass | 39 + 137 + 6 = 182 passed | PASS | Local isolated test containers |
| CI | Gate PRs/main | YAML, graph, pin and safety validators | 11 jobs; final summary; no deploy | 11 jobs and 22 action SHA pins validated; hosted run pending | LOCAL PASS | `.github/workflows/ci.yml` |
| Linting | Catch correctness/quality issues | Ruff lint/scoped format | No findings | Both checks passed | PASS | CI static-analysis job |
| Static security | Detect risky Python patterns | Bandit medium/high | No medium/high findings | 0 medium, 0 high | PASS | Bandit terminal evidence |
| Secret scan | Detect repository secrets | Gitleaks history and source-only tree | No findings | 5 commits and 1.19 MB source tree clean | PASS | Gitleaks terminal evidence |
| Dependency scan | Detect known Python CVEs | pip-audit x3 | No known findings | 0 findings across three services | PASS | `artifacts/dependency-audit/` |
| Container scan | Detect runtime image CVEs | Trivy 0.72 OS/library x3 | No High/Critical findings | 0 High/Critical on all three images | PASS | `artifacts/container-scan/reports/` |
| Documentation | Make design/operation reviewable | Required-file and link review | Required docs complete | 37 required files present | PASS | `README.md`; `docs/` |
| Safe shutdown | Stop project containers | E2E `finally` and Compose ps | No project containers | No project containers remained | PASS | E2E `safe_shutdown` |
| Volume preservation | Retain four named volumes | Post-shutdown volume comparison | All four remain | All four remained | PASS | E2E `volume_preservation` |
