.PHONY: build up down logs test migrate clean prometheus-check alertmanager-check incident-test observability-up incident-up smoke-test verify

build:
	docker compose build

up:
	docker compose up -d

down:
	docker compose down

logs:
	docker compose logs -f booking-service incident-service prometheus alertmanager grafana

test:
	docker compose run --rm --no-deps booking-service python -m pytest
	docker compose run --rm --no-deps incident-service python -m pytest

incident-test:
	docker compose run --rm --no-deps incident-service python -m pytest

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
	curl --fail http://localhost:9090/-/healthy
	curl --fail http://localhost:9093/-/healthy
	curl --fail http://localhost:3000/api/health

verify:
	docker compose config --quiet
	docker compose run --rm --no-deps booking-service python -m pytest
	docker compose run --rm --no-deps incident-service python -m pytest
	$(MAKE) prometheus-check
	$(MAKE) alertmanager-check
