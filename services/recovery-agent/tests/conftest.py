import os
from collections.abc import Generator
from types import SimpleNamespace
from typing import Any

os.environ["RECOVERY_AGENT_TOKEN"] = "test-recovery-token"
os.environ["LOG_LEVEL"] = "WARNING"

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


class FakeContainer:
    def __init__(self) -> None:
        self.restart_calls = 0
        self.image = SimpleNamespace(tags=["cloudops-sentinel-booking-service:latest"], id="sha256:test")
        self.attrs = {
            "State": {
                "Status": "running",
                "Health": {"Status": "healthy"},
                "RestartCount": 1,
                "StartedAt": "2026-07-13T10:00:00Z",
            }
        }

    def reload(self) -> None:
        return None

    def logs(self, *, tail: int, timestamps: bool) -> bytes:
        lines = [f"line-{index}" for index in range(60)]
        lines.append("token=must-not-leak")
        return "\n".join(lines).encode()

    def stats(self, *, stream: bool) -> dict[str, Any]:
        return {
            "cpu_stats": {
                "cpu_usage": {"total_usage": 200, "percpu_usage": [1, 1]},
                "system_cpu_usage": 1000,
                "online_cpus": 2,
            },
            "precpu_stats": {
                "cpu_usage": {"total_usage": 100},
                "system_cpu_usage": 500,
            },
            "memory_stats": {"usage": 1024, "limit": 4096},
            "networks": {"eth0": {"rx_bytes": 10, "tx_bytes": 20}},
        }

    def restart(self, *, timeout: int) -> None:
        self.restart_calls += 1


class FakeContainers:
    def __init__(self, container: FakeContainer) -> None:
        self.container = container
        self.last_filters: dict[str, Any] | None = None

    def list(self, *, all: bool, filters: dict[str, Any]) -> list[FakeContainer]:
        self.last_filters = filters
        return [self.container]


class FakeDockerClient:
    def __init__(self) -> None:
        self.container = FakeContainer()
        self.containers = FakeContainers(self.container)

    def ping(self) -> bool:
        return True


@pytest.fixture
def fake_docker() -> FakeDockerClient:
    return FakeDockerClient()


@pytest.fixture
def client(fake_docker: FakeDockerClient) -> Generator[TestClient, None, None]:
    settings = Settings(recovery_agent_token="test-recovery-token")
    with TestClient(create_app(settings, fake_docker)) as test_client:
        yield test_client


@pytest.fixture
def auth_headers() -> dict[str, str]:
    return {"Authorization": "Bearer test-recovery-token"}
