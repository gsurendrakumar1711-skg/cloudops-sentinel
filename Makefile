.PHONY: build up down logs test migrate clean prometheus-check alertmanager-check incident-test diagnostics-test recovery-agent-test orchestration-test observability-up incident-up smoke-test recovery-agent-logs diagnostic-demo manual-recovery-demo recovery-state circuit-status maintenance-on maintenance-off recovery-demo auto-recovery-demo reliability-summary notification-demo verify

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

orchestration-test:
	docker compose run --rm --no-deps incident-service python -m pytest tests/test_orchestration_eligibility.py tests/test_orchestration_controls.py tests/test_orchestration_api.py tests/test_automatic_orchestration.py tests/test_notifications_reliability.py

migrate:
	docker compose run --rm booking-service alembic upgrade head
	docker compose run --rm incident-service alembic upgrade head

clean:
	@echo "Safe clean stops project containers and preserves all named volumes."
	docker compose down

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

verify:
	docker compose config --quiet
	docker compose run --rm --no-deps booking-service python -m pytest
	docker compose run --rm --no-deps incident-service python -m pytest
	docker compose run --rm --no-deps recovery-agent python -m pytest
	$(MAKE) prometheus-check
	$(MAKE) alertmanager-check
