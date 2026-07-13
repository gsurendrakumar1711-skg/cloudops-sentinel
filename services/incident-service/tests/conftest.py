import os
from collections.abc import Callable, Generator
from copy import deepcopy

os.environ["INCIDENT_DATABASE_URL"] = "sqlite+pysqlite:///:memory:"
os.environ["ALERT_WEBHOOK_TOKEN"] = "test-webhook-token"
os.environ["RECOVERY_AGENT_TOKEN"] = "test-recovery-token"
os.environ["RECOVERY_VERIFICATION_DELAY_SECONDS"] = "0"
os.environ["INCIDENT_ENVIRONMENT"] = "development"
os.environ["INCIDENT_AUTO_RESOLVE_ENABLED"] = "true"
os.environ["AUTO_RECOVERY_ENABLED"] = "false"
os.environ["BOOKING_SERVICE_AUTO_RECOVERY_ENABLED"] = "false"
os.environ["NOTIFICATIONS_ENABLED"] = "false"
os.environ["LOG_LEVEL"] = "WARNING"

import pytest
from fastapi.testclient import TestClient

from app.db.base import Base
from app.db.session import engine
from app.main import app


def make_payload(
    *,
    alert_name: str = "BookingServiceDown",
    fingerprint: str = "abc123",
    status: str = "firing",
    severity: str | None = None,
    environment: str = "development",
    service: str = "booking-service",
) -> dict:
    labels = {
        "alertname": alert_name,
        "service": service,
        "environment": environment,
        "category": "availability",
    }
    if severity is not None:
        labels["severity"] = severity
    ends_at = "2026-07-13T10:05:00Z" if status == "resolved" else "0001-01-01T00:00:00Z"
    return {
        "version": "4",
        "groupKey": f"{{}}:{alert_name}",
        "truncatedAlerts": 0,
        "status": status,
        "receiver": "incident-service-webhook",
        "groupLabels": {"alertname": alert_name},
        "commonLabels": {},
        "commonAnnotations": {},
        "externalURL": "http://alertmanager:9093",
        "alerts": [
            {
                "status": status,
                "labels": labels,
                "annotations": {
                    "summary": f"{alert_name} summary",
                    "description": f"{alert_name} description",
                },
                "startsAt": "2026-07-13T10:00:00Z",
                "endsAt": ends_at,
                "generatorURL": "http://prometheus:9090/graph",
                "fingerprint": fingerprint,
            }
        ],
    }


@pytest.fixture(autouse=True)
def fresh_database() -> Generator[None, None, None]:
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


@pytest.fixture
def client() -> Generator[TestClient, None, None]:
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def webhook_headers() -> dict[str, str]:
    return {"Authorization": "Bearer test-webhook-token"}


@pytest.fixture
def payload_factory() -> Callable[..., dict]:
    def factory(**kwargs: object) -> dict:
        return deepcopy(make_payload(**kwargs))

    return factory
