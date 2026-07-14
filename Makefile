PYTHON ?= python
TRIVY_IMAGE := aquasec/trivy:0.72.0@sha256:cffe3f5161a47a6823fbd23d985795b3ed72a4c806da4c4df16266c02accdd6f
GITLEAKS_IMAGE := ghcr.io/gitleaks/gitleaks:v8.28.0@sha256:cdbb7c955abce02001a9f6c9f602fb195b7fadc1e812065883f695d1eeaba854
BOOKING_TEST_IMAGE := cloudops-sentinel-booking-service-test:local
INCIDENT_TEST_IMAGE := cloudops-sentinel-incident-service-test:local
RECOVERY_TEST_IMAGE := cloudops-sentinel-recovery-agent-test:local
BOOKING_RUNTIME_IMAGE := cloudops-sentinel-booking-service:scan
INCIDENT_RUNTIME_IMAGE := cloudops-sentinel-incident-service:scan
RECOVERY_RUNTIME_IMAGE := cloudops-sentinel-recovery-agent:scan

.PHONY: build up down clean logs migrate test test-all booking-service-tests incident-service-tests recovery-agent-tests incident-test diagnostics-test recovery-agent-test orchestration-test lint format-check static-security secret-scan dependency-audit container-scan validate-repository validate-observability compose-validation prometheus-check alertmanager-check ci-local e2e-smoke e2e-full release-check verify-all verify observability-up incident-up smoke-test recovery-agent-logs diagnostic-demo manual-recovery-demo recovery-state circuit-status maintenance-on maintenance-off recovery-demo auto-recovery-demo reliability-summary notification-demo

build:
	docker compose build

up:
	docker compose up -d

down:
	docker compose down

clean:
	@echo "Safe clean stops project containers and preserves all named volumes."
	docker compose down

logs:
	docker compose logs -f booking-service incident-service recovery-agent prometheus alertmanager grafana

migrate:
	docker compose run --rm booking-service alembic upgrade head
	docker compose run --rm incident-service alembic upgrade head

booking-service-tests:
	docker build --target test --tag $(BOOKING_TEST_IMAGE) services/booking-service
	docker run --rm --read-only --tmpfs /tmp:rw,noexec,nosuid,size=128m --cap-drop ALL --security-opt no-new-privileges:true $(BOOKING_TEST_IMAGE) python -m pytest

incident-service-tests:
	docker build --target test --tag $(INCIDENT_TEST_IMAGE) services/incident-service
	docker run --rm --read-only --tmpfs /tmp:rw,noexec,nosuid,size=128m --cap-drop ALL --security-opt no-new-privileges:true $(INCIDENT_TEST_IMAGE) python -m pytest

recovery-agent-tests:
	docker build --target test --tag $(RECOVERY_TEST_IMAGE) services/recovery-agent
	docker run --rm --read-only --tmpfs /tmp:rw,noexec,nosuid,size=128m --cap-drop ALL --security-opt no-new-privileges:true $(RECOVERY_TEST_IMAGE) python -m pytest

test test-all: booking-service-tests incident-service-tests recovery-agent-tests

incident-test: incident-service-tests

diagnostics-test:
	docker build --target test --tag $(INCIDENT_TEST_IMAGE) services/incident-service
	docker run --rm --read-only --tmpfs /tmp:rw,noexec,nosuid,size=128m --cap-drop ALL --security-opt no-new-privileges:true $(INCIDENT_TEST_IMAGE) python -m pytest tests/test_diagnostics.py tests/test_l1_checks.py tests/test_classifiers.py

recovery-agent-test: recovery-agent-tests

orchestration-test:
	docker build --target test --tag $(INCIDENT_TEST_IMAGE) services/incident-service
	docker run --rm --read-only --tmpfs /tmp:rw,noexec,nosuid,size=128m --cap-drop ALL --security-opt no-new-privileges:true $(INCIDENT_TEST_IMAGE) python -m pytest tests/test_orchestration_eligibility.py tests/test_orchestration_controls.py tests/test_orchestration_api.py tests/test_automatic_orchestration.py tests/test_notifications_reliability.py

lint:
	$(PYTHON) -m ruff check .

format-check:
	$(PYTHON) -m ruff format --check scripts

static-security:
	$(PYTHON) -m bandit -c pyproject.toml -r services scripts -x services/booking-service/tests,services/incident-service/tests,services/recovery-agent/tests,services/booking-service/alembic/versions,services/incident-service/alembic/versions -ll

secret-scan:
	docker run --rm -v "$(CURDIR):/repo" $(GITLEAKS_IMAGE) git --redact --no-banner --exit-code=1 /repo

dependency-audit:
	$(PYTHON) scripts/audit_dependencies.py

container-scan:
	mkdir -p artifacts/container-scan/reports artifacts/trivy-cache
	docker build --target runtime --tag $(BOOKING_RUNTIME_IMAGE) services/booking-service
	docker build --target runtime --tag $(INCIDENT_RUNTIME_IMAGE) services/incident-service
	docker build --target runtime --tag $(RECOVERY_RUNTIME_IMAGE) services/recovery-agent
	docker save $(BOOKING_RUNTIME_IMAGE) --output artifacts/container-scan/booking-service.tar
	docker save $(INCIDENT_RUNTIME_IMAGE) --output artifacts/container-scan/incident-service.tar
	docker save $(RECOVERY_RUNTIME_IMAGE) --output artifacts/container-scan/recovery-agent.tar
	docker run --rm -v "$(CURDIR)/artifacts/container-scan:/scan:ro" -v "$(CURDIR)/artifacts/container-scan/reports:/reports" -v "$(CURDIR)/artifacts/trivy-cache:/root/.cache/trivy" $(TRIVY_IMAGE) image --input /scan/booking-service.tar --scanners vuln --pkg-types os,library --severity HIGH,CRITICAL --exit-code 1 --skip-version-check --format sarif --output /reports/booking-service.sarif
	docker run --rm -v "$(CURDIR)/artifacts/container-scan:/scan:ro" -v "$(CURDIR)/artifacts/container-scan/reports:/reports" -v "$(CURDIR)/artifacts/trivy-cache:/root/.cache/trivy" $(TRIVY_IMAGE) image --input /scan/incident-service.tar --scanners vuln --pkg-types os,library --severity HIGH,CRITICAL --exit-code 1 --skip-db-update --skip-version-check --format sarif --output /reports/incident-service.sarif
	docker run --rm -v "$(CURDIR)/artifacts/container-scan:/scan:ro" -v "$(CURDIR)/artifacts/container-scan/reports:/reports" -v "$(CURDIR)/artifacts/trivy-cache:/root/.cache/trivy" $(TRIVY_IMAGE) image --input /scan/recovery-agent.tar --scanners vuln --pkg-types os,library --severity HIGH,CRITICAL --exit-code 1 --skip-db-update --skip-version-check --format sarif --output /reports/recovery-agent.sarif

validate-repository:
	$(PYTHON) scripts/validate_repository.py

compose-validation:
	docker compose config --quiet

prometheus-check:
	docker run --rm --entrypoint promtool -v "$(CURDIR)/observability/prometheus:/etc/prometheus:ro" prom/prometheus:v3.11.3@sha256:e4254400b85610324913f0dc4acf92603d9984e7519414c5a12811aa6146acc3 check config /etc/prometheus/prometheus.yml
	docker run --rm --entrypoint promtool -v "$(CURDIR)/observability/prometheus:/etc/prometheus:ro" prom/prometheus:v3.11.3@sha256:e4254400b85610324913f0dc4acf92603d9984e7519414c5a12811aa6146acc3 check rules /etc/prometheus/rules/booking-service.yml

alertmanager-check:
	docker compose run --rm --no-deps --entrypoint sh alertmanager -c 'umask 077; printf "%s" "$$ALERT_WEBHOOK_TOKEN" > /tmp/alert_webhook_token; /bin/amtool check-config /etc/alertmanager/alertmanager.yml'

validate-observability:
	$(PYTHON) scripts/validate_observability.py
	$(MAKE) prometheus-check
	$(MAKE) alertmanager-check

ci-local: validate-repository lint format-check static-security compose-validation validate-observability secret-scan dependency-audit test-all

e2e-smoke:
	$(PYTHON) scripts/e2e_verify.py --smoke

e2e-full:
	$(PYTHON) scripts/e2e_verify.py --full

release-check: ci-local

verify-all: release-check container-scan e2e-full

verify: release-check

observability-up:
	docker compose up -d incident-service alertmanager prometheus grafana

incident-up:
	docker compose up -d incident-service alertmanager

smoke-test: e2e-smoke

recovery-agent-logs:
	docker compose logs -f recovery-agent

diagnostic-demo:
	@test -n "$(INCIDENT_ID)" || (echo "Set INCIDENT_ID to an existing incident ID." && exit 1)
	curl --fail-with-body -X POST -H "Content-Type: application/json" -d '{"level":"combined","actor":"make-diagnostic-demo"}' "http://localhost:8100/api/v1/incidents/$(INCIDENT_ID)/diagnostics"

manual-recovery-demo:
	@test -n "$(INCIDENT_ID)" || (echo "Set INCIDENT_ID to an existing incident ID." && exit 1)
	@test -n "$(POLICY_ID)" || (echo "Set POLICY_ID to the recommended policy ID." && exit 1)
	@test -n "$(IDEMPOTENCY_KEY)" || (echo "Set IDEMPOTENCY_KEY to a new bounded unique value." && exit 1)
	curl --fail-with-body -X POST -H "Content-Type: application/json" -d '{"policy_id":$(POLICY_ID),"actor":"make-manual-recovery-demo","approval_confirmed":true,"idempotency_key":"$(IDEMPOTENCY_KEY)"}' "http://localhost:8100/api/v1/incidents/$(INCIDENT_ID)/recovery-attempts"

recovery-state:
	curl --fail http://localhost:8100/api/v1/recovery-state/booking-service

circuit-status: recovery-state

maintenance-on:
	curl --fail-with-body -X POST -H "Content-Type: application/json" -d '{"enabled":true,"actor":"make-maintenance","reason":"local controlled maintenance"}' http://localhost:8100/api/v1/recovery-state/booking-service/maintenance

maintenance-off:
	curl --fail-with-body -X POST -H "Content-Type: application/json" -d '{"enabled":false,"actor":"make-maintenance","reason":"local maintenance complete"}' http://localhost:8100/api/v1/recovery-state/booking-service/maintenance

recovery-demo:
	@test -n "$(INCIDENT_ID)" || (echo "Set INCIDENT_ID to an existing diagnosed incident ID." && exit 1)
	curl --fail-with-body -X POST -H "Content-Type: application/json" -d '{"actor":"make-recovery-demo","trigger_type":"manual"}' "http://localhost:8100/api/v1/incidents/$(INCIDENT_ID)/orchestrate"

auto-recovery-demo:
	@echo "Stopping booking-service once. Prometheus/Alertmanager and the allowlisted local policy will control recovery."
	docker compose stop booking-service

reliability-summary:
	curl --fail http://localhost:8100/api/v1/reliability/summary

notification-demo:
	curl --fail 'http://localhost:8100/api/v1/notifications?page=1&page_size=20'
