# Final validation evidence

Verification date: 2026-07-14 (Asia/Calcutta). Scope: local `fix/critical-alert-lifecycle` working tree. Generated reports under `artifacts/` are intentionally ignored and are not release assets.

## Outcomes

| Gate | Result |
| --- | --- |
| Repository validator | PASS, 17/17 checks; 37 required files; 153 Python files; seven Compose services |
| Observability validator | PASS, 6/6 checks; 43 metrics; 11 rules; two dashboards; two provisioning files |
| Native observability tools | `promtool` config/rules PASS; `amtool` config PASS |
| Ruff | Lint PASS; scoped Sprint 6 script format check PASS |
| Bandit | PASS at Medium/High: 0 Medium, 0 High |
| Gitleaks | PASS: five-commit history and 1.19 MB source-only working tree, no leaks |
| pip-audit | PASS: three runtime requirement files, zero known vulnerabilities |
| Trivy 0.72.0 | PASS: booking, incident, and recovery runtime images each have zero High/Critical OS or Python findings |
| Booking tests | PASS: 39 |
| Incident tests | PASS: 137, including 17 hotfix regressions |
| Recovery-agent tests | PASS: 6, without a Docker socket |
| Total tests | PASS: 182 |
| Smoke E2E | PASS: 8/8 checks |
| Incident migration | PASS: `20260714_0004` at head; Alembic check reports no drift |
| Live alert lifecycle | PASS: post-five-minute canonical dedup, resolved handling, replay idempotence, no restart |
| Historical cleanup | PASS: original nine and discovered incident 28 resolved through public APIs |
| Monitoring convergence | PASS: zero active critical incidents, zero Prometheus alerts, Alertmanager `[]` |
| Grafana | PASS: database healthy; both provisioned dashboard UIDs discovered |
| Final shutdown | PASS: no project containers; all four named volumes retained |

The hotfix live scenario posted the existing recursive fingerprint more than five minutes after its last delivery. Incident 14 was selected as the earliest canonical active incident, its occurrence and event counts increased, the total incident count stayed unchanged, and booking-service restart count remained zero. A separate recovery-system alert created incident 29 in `escalated`, produced no orchestration or recovery attempt, resolved through Alertmanager with explicit summary/audit evidence, and treated a duplicate resolved delivery as a no-op. A final exact replay created incident 30, deduplicated an identical second firing to occurrence 2 with two firing events, resolved the canonical incident, treated the resolved replay as a no-op, and left booking restart count at zero.

After booking health/readiness and all three Prometheus targets were confirmed healthy, incidents 5, 9, 11, 14, 17, and 24–27 were resolved through the public incident API with actor `local-verification-operator` and the required summary. A final inventory found the same pre-hotfix synthetic fingerprint on incident 28; it passed the same development/source/no-recovery checks and was resolved identically. No incident or audit evidence was deleted or rewritten. After the normal evaluation cycle, no active critical or stale synthetic critical incident remained, Prometheus had no alerts, and Alertmanager returned an empty list.

## Security evidence details

- Custom images use `python:3.12.13-alpine3.23` pinned to digest. A controlled comparison rejected Bookworm and Trixie bases because the current database reported inherited High/Critical findings; the selected Alpine base and all final runtime images reported zero.
- Trivy runs from the immutable `0.72.0` image pinned to digest and receives exported image archives, never the Docker socket. JSON and SARIF reports are under `artifacts/container-scan/reports/`.
- Gitleaks runs from a digest-pinned image with redaction. The source-only working-tree scan excludes the ignored local `.env`, virtual environment, caches, and generated binary scan archives.
- pip-audit JSON reports are under `artifacts/dependency-audit/`.
- Bandit's two narrow suppressions are `B310` after an explicit loopback HTTP guard and `B108` on a Docker container tmpfs mount specification. Nine Low findings remain below the Medium/High gate; none are hidden by a broad skip.
- All 22 GitHub Actions references use full commit SHAs. All selected third-party Compose and scanning images use content digests.

## Warnings and pending external evidence

- The suites emit one upstream `StarletteDeprecationWarning` per service for FastAPI's current `TestClient` import path. Behavior passes; migrate when the FastAPI/Starlette test interface changes instead of suppressing the warning.
- The workflow is locally parsed and its 11-job graph, triggers, immutable pins, permissions, and no-deploy boundary are validated. A GitHub-hosted run cannot exist until the repository owner commits and pushes the branch.
- Current UI screenshots remain an owner capture task; the redaction and capture plan is in `docs/screenshots-checklist.md`.
- Production status remains no-go for the reasons in `docs/production-readiness.md`.
