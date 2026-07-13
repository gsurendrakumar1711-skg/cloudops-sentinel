.PHONY: build up down logs test migrate clean prometheus-check observability-up verify

build:
	docker compose build

up:
	docker compose up -d

down:
	docker compose down

logs:
	docker compose logs -f booking-service prometheus grafana

test:
	docker compose run --rm --no-deps booking-service python -m pytest

migrate:
	docker compose run --rm booking-service alembic upgrade head

clean:
	docker compose down --volumes --remove-orphans

prometheus-check:
	docker run --rm --entrypoint promtool -v "$(CURDIR)/observability/prometheus:/etc/prometheus:ro" prom/prometheus:v3.11.3 check config /etc/prometheus/prometheus.yml
	docker run --rm --entrypoint promtool -v "$(CURDIR)/observability/prometheus:/etc/prometheus:ro" prom/prometheus:v3.11.3 check rules /etc/prometheus/rules/booking-service.yml

observability-up:
	docker compose up -d prometheus grafana

verify:
	docker compose config --quiet
	docker compose run --rm --no-deps booking-service python -m pytest
	$(MAKE) prometheus-check
