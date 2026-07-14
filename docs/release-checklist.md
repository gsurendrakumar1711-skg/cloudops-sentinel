# Safe release checklist

This checklist prepares a repository release; it does not create a tag, push an image, deploy, or publish credentials.

## Repository and secrets

- [ ] `git status --short` contains only intended Sprint 6 changes.
- [ ] `git diff --check` passes.
- [ ] `python scripts/validate_repository.py` passes.
- [ ] `.env` is ignored: `git check-ignore -v .env`.
- [ ] `.env` is not tracked: `git ls-files .env` returns nothing.
- [ ] No private keys, runtime databases, caches, coverage artifacts, or Docker volume data are tracked.
- [ ] `make secret-scan` passes with redacted output.
- [ ] Example credentials remain obvious placeholders.

## Code quality and tests

- [ ] `make lint` passes.
- [ ] `make format-check` passes for Sprint 6 scripts.
- [ ] `make static-security` passes at medium/high severity.
- [ ] `make test-all` reports 39 booking, 120 incident, and 6 recovery-agent tests passing.
- [ ] JUnit and coverage artifacts are produced in CI; no invented coverage threshold is enforced.

## Dependencies and images

- [ ] `make dependency-audit` passes or each finding is documented with package, direct/transitive status, severity, compatible fix, and owner.
- [ ] Three runtime images build from the pinned Python patch/minor base.
- [ ] `make container-scan` passes or every high/critical finding is documented and time-bounded.
- [ ] Runtime images omit pytest and test sources.
- [ ] No image is pushed as part of validation.

## Compose and observability

- [ ] `docker compose config --quiet` passes.
- [ ] Exactly seven services are present.
- [ ] PostgreSQL and recovery-agent have no published ports.
- [ ] Every published port binds only to loopback.
- [ ] The Docker socket is mounted only into recovery-agent.
- [ ] `make validate-observability` passes.
- [ ] Prometheus configuration and all 11 rules pass `promtool`.
- [ ] Alertmanager passes `amtool check-config`.
- [ ] Both Grafana dashboard JSON files and provisioning YAML parse.
- [ ] Runbook links resolve to versioned files.

## End-to-end safety

- [ ] `python scripts/e2e_verify.py --smoke` passes.
- [ ] `python scripts/e2e_verify.py --full` passes.
- [ ] All seven services become healthy.
- [ ] Live booking create/read and incident create/deduplicate/diagnose paths pass.
- [ ] Manual/automatic recovery and every safety control pass deterministic scenario tests.
- [ ] Shutdown uses only `docker compose down`.
- [ ] `docker compose ps --all` is empty after shutdown.
- [ ] `cloudops_sentinel_postgres_data`, `cloudops_sentinel_prometheus_data`, `cloudops_sentinel_grafana_data`, and `cloudops_sentinel_alertmanager_data` remain.

## Documentation and evidence

- [ ] README commands and URLs match the final Compose model.
- [ ] Six architecture diagrams render on GitHub.
- [ ] Demo, screenshots, security, production-readiness, resume/interview, and verification documents are current.
- [ ] Production limitations are explicit; no RBAC/TLS/secret-management claim is made.
- [ ] Screenshot checklist is complete and sensitive values are redacted.
- [ ] CI summary shows every required job successful.
- [ ] Final verification matrix has actual results and evidence locations.

## Release decision

- [ ] All unresolved warnings have severity, impact, mitigation, owner, and follow-up date.
- [ ] Final `git diff --check` and `git status --short` have been reviewed.
- [ ] Suggested tag is annotated and semantic, for example `v1.0.0-local-demo`; do not create or push it until review is complete.
- [ ] Commit/merge/push/tag actions remain separate, explicit user decisions.

Never use `docker compose down -v`, volume prune/remove commands, system prune, destructive Git reset/clean, or a force push as part of release validation.
