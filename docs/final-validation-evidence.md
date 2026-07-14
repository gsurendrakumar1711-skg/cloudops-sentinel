# Final validation evidence

Verification date: 2026-07-14 (Asia/Calcutta). Scope: local `feature/ci-security-polish` working tree. Generated reports under `artifacts/` are intentionally ignored and are not release assets.

## Outcomes

| Gate | Result |
| --- | --- |
| Repository validator | PASS, 17/17 checks; 36 required files; 151 Python files; seven Compose services |
| Observability validator | PASS, 6/6 checks; 43 metrics; 11 rules; two dashboards; two provisioning files |
| Native observability tools | `promtool` config/rules PASS; `amtool` config PASS |
| Ruff | Lint PASS; scoped Sprint 6 script format check PASS |
| Bandit | PASS at Medium/High: 0 Medium, 0 High |
| Gitleaks | PASS: five-commit history and 1.19 MB source-only working tree, no leaks |
| pip-audit | PASS: three runtime requirement files, zero known vulnerabilities |
| Trivy 0.72.0 | PASS: booking, incident, and recovery runtime images each have zero High/Critical OS or Python findings |
| Booking tests | PASS: 39 |
| Incident tests | PASS: 120 |
| Recovery-agent tests | PASS: 6, without a Docker socket |
| Total tests | PASS: 165 |
| Smoke E2E | PASS: 8/8 checks |
| Full E2E | PASS: 12/12 checks |
| Final shutdown | PASS: no project containers; all four named volumes retained |

The full E2E run created/read a booking, created and deduplicated a synthetic incident, persisted diagnostics, exercised deterministic policy/manual/automatic recovery, idempotency, locks, cooldown, retries, circuit breaking, maintenance, safe no-restart decisions, escalation, notifications and reliability paths, and discovered both provisioned Grafana dashboards through the live API.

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
