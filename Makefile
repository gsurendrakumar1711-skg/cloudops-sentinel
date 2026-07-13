.PHONY: build up down logs test migrate clean prometheus-check alertmanager-check incident-test diagnostics-test recovery-agent-test observability-up incident-up smoke-test recovery-agent-logs diagnostic-demo manual-recovery-demo verify

build:
	docker compose build

up:
	docker compose up -d

down:
	docker compose down

logs:
	docker compose logs -f booking-service incident-service recovery-agent prometheus alertmanager grafana

test:
	docker compose run --rm --no-deps booking-service python -m pytest
	docker compose run --rm --no-deps incident-service python -m pytest
	docker compose run --rm --no-deps recovery-agent python -m pytest

incident-test:
	docker compose run --rm --no-deps incident-service python -m pytest

diagnostics-test:
	docker compose run --rm --no-deps incident-service python -m pytest tests/test_diagnostics.py tests/test_l1_checks.py tests/test_classifiers.py

recovery-agent-test:
	docker compose run --rm --no-deps recovery-agent python -m pytest

migrate:
	docker compose run --rm booking-service alembic upgrade head
	docker compose run --rm incident-service alembic upgrade head

clean:
	@echo "WARNING: this removes all local CloudOps Sentinel named volumes and data."
	@test "$(CONFIRM)" = "REMOVE_LOCAL_VOLUMES" || (echo "Refusing. Re-run with CONFIRM=REMOVE_LOCAL_VOLUMES only after explicit approval." && exit 1)
	docker compose down --volumes --remove-orphans

prometheus-check:
	docker run --rm --entrypoint promtool -v "$(CURDIR)/observability/prometheus:/etc/prometheus:ro" prom/prometheus:v3.11.3 check config /etc/prometheus/prometheus.yml
	docker run --rm --entrypoint promtool -v "$(CURDIR)/observability/prometheus:/etc/prometheus:ro" prom/prometheus:v3.11.3 check rules /etc/prometheus/rules/booking-service.yml

alertmanager-check:
	docker compose run --rm --no-deps --entrypoint sh alertmanager -c 'umask 077; printf "%s" "$$ALERT_WEBHOOK_TOKEN" > /tmp/alert_webhook_token; /bin/amtool check-config /etc/alertmanager/alertmanager.yml'

observability-up:
	docker compose up -d incident-service alertmanager prometheus grafana

incident-up:
	docker compose up -d incident-service alertmanager

smoke-test:
	curl --fail http://localhost:8000/health/ready
	curl --fail http://localhost:8100/health/ready
	docker compose exec -T recovery-agent python -c "import urllib.request; urllib.request.urlopen('http://localhost:8200/health/ready', timeout=3)"
	curl --fail http://localhost:9090/-/healthy
	curl --fail http://localhost:9093/-/healthy
	curl --fail http://localhost:3000/api/health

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

verify:
	docker compose config --quiet
	docker compose run --rm --no-deps booking-service python -m pytest
	docker compose run --rm --no-deps incident-service python -m pytest
	docker compose run --rm --no-deps recovery-agent python -m pytest
	$(MAKE) prometheus-check
	$(MAKE) alertmanager-check
