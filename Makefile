.PHONY: build up down logs test migrate clean

build:
	docker compose build

up:
	docker compose up -d

down:
	docker compose down

logs:
	docker compose logs -f booking-service

test:
	docker compose run --rm --no-deps booking-service python -m pytest

migrate:
	docker compose run --rm booking-service alembic upgrade head

clean:
	docker compose down --volumes --remove-orphans

