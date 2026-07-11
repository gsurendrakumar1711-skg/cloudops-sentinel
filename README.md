# CloudOps Sentinel

CloudOps Sentinel is a Sabre-focused, travel-domain Site Reliability Engineering platform for service monitoring, incident diagnostics, and future automated recovery. Day 1 establishes a production-shaped foundation and a small travel booking workload that later reliability modules can observe.

## Day 1 architecture

The monorepo currently contains one independently deployable FastAPI service and root-level local orchestration:

```text
Client -> booking-service (FastAPI / SQLAlchemy) -> PostgreSQL
```

The booking service is separated into API routes, configuration, database setup, models, schemas, business services, and health checks. Alembic owns database schema changes. Docker Compose provides the service and a persistent PostgreSQL database.

## Prerequisites

- Docker Engine with Docker Compose v2
- GNU Make (optional convenience wrapper)
- Python 3.12 (only needed for running tests outside Docker)

## Environment setup

Create the local environment file and change the development-only password if desired:

```bash
cp .env.example .env
```

Never commit `.env` or production credentials. Compose builds `DATABASE_URL` from these environment variables.

For a host-based Python test environment:

```bash
python -m venv .venv
source .venv/bin/activate  # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r services/booking-service/requirements.txt
```

## Start with Docker

```bash
docker compose build
docker compose up -d
docker compose ps
docker compose logs -f booking-service
```

The application runs Alembic migrations before Uvicorn starts. Stop it with `docker compose down`; data remains in the named `postgres_data` volume. Use `make clean` only when the local database volume should also be removed.

## API endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/health/live` | Confirms the application process is serving requests |
| GET | `/health/ready` | Confirms PostgreSQL accepts a query; returns 503 otherwise |
| GET | `/api/bookings` | Lists bookings in newest-first order |
| POST | `/api/bookings` | Validates and creates a booking |

Example request:

```bash
curl -X POST http://localhost:8000/api/bookings \
  -H "Content-Type: application/json" \
  -d '{"passenger_name":"Ada Lovelace","flight_number":"AI101","origin":"DEL","destination":"LHR","booking_status":"confirmed"}'
```

Interactive OpenAPI documentation is available at `http://localhost:8000/docs`.

## Tests

Tests use an isolated in-memory database and exercise the HTTP API:

```bash
make test
# or
python -m pytest services/booking-service
```

Useful commands are `make build`, `make up`, `make down`, `make logs`, `make test`, `make migrate`, and `make clean`.

## Current scope

Day 1 includes only the monorepo foundation, booking API, PostgreSQL persistence, schema migration, structured JSON logging, health endpoints, containers, and automated tests.

## Planned future modules

Future days may add Prometheus, Grafana, Alertmanager, automated recovery, Terraform, Ansible, and AWS integration. None of those monitoring, recovery, or infrastructure-as-code modules are included in Day 1.

