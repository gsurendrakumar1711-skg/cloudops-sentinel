from typing import Any

from app.core.config import Settings
from app.redaction import redact_log_line


class BookingContainerNotFound(Exception):
    pass


class BookingContainerAmbiguous(Exception):
    pass


class BookingContainerController:
    def __init__(self, client: Any, settings: Settings) -> None:
        self.client = client
        self.settings = settings

    def _containers(self) -> list[Any]:
        return list(
            self.client.containers.list(
                all=True,
                filters={
                    "label": [
                        "com.docker.compose.service=booking-service",
                        (
                            "com.docker.compose.project="
                            + self.settings.recovery_agent_compose_project
                        ),
                    ]
                },
            )
        )

    def _container(self) -> Any:
        containers = self._containers()
        if not containers:
            raise BookingContainerNotFound("Allowlisted booking-service container not found")
        if len(containers) != 1:
            raise BookingContainerAmbiguous(
                "Expected exactly one allowlisted booking-service container"
            )
        return containers[0]

    @staticmethod
    def _cpu_percent(stats: dict[str, Any]) -> float:
        cpu_stats = stats.get("cpu_stats", {})
        pre_cpu = stats.get("precpu_stats", {})
        cpu_delta = (
            cpu_stats.get("cpu_usage", {}).get("total_usage", 0)
            - pre_cpu.get("cpu_usage", {}).get("total_usage", 0)
        )
        system_delta = cpu_stats.get("system_cpu_usage", 0) - pre_cpu.get(
            "system_cpu_usage", 0
        )
        online_cpus = cpu_stats.get("online_cpus") or len(
            cpu_stats.get("cpu_usage", {}).get("percpu_usage", [])
        )
        if cpu_delta <= 0 or system_delta <= 0 or online_cpus <= 0:
            return 0.0
        return round((cpu_delta / system_delta) * online_cpus * 100, 3)

    def diagnostics(self) -> dict[str, object]:
        try:
            container = self._container()
        except BookingContainerNotFound:
            return {
                "container_found": False,
                "container_status": "not_found",
                "health_status": None,
                "restart_count": 0,
                "started_at": None,
                "image_name": None,
                "recent_logs": [],
                "cpu_percent": 0.0,
                "memory_usage_bytes": 0,
                "memory_limit_bytes": 0,
                "network_receive_bytes": 0,
                "network_transmit_bytes": 0,
            }
        container.reload()
        attrs = container.attrs or {}
        state = attrs.get("State", {})
        image_tags = list(getattr(container.image, "tags", []) or [])
        image_name = image_tags[0][:200] if image_tags else str(container.image.id)[:200]
        raw_logs = container.logs(
            tail=self.settings.recovery_agent_max_log_lines,
            timestamps=True,
        )
        decoded = raw_logs.decode("utf-8", errors="replace") if isinstance(raw_logs, bytes) else str(raw_logs)
        recent_logs = [
            redact_log_line(line)
            for line in decoded.splitlines()[-self.settings.recovery_agent_max_log_lines :]
        ]
        stats: dict[str, Any] = {}
        if state.get("Status") == "running":
            try:
                stats = container.stats(stream=False) or {}
            except Exception:
                stats = {}
        memory = stats.get("memory_stats", {})
        networks = stats.get("networks", {})
        receive = sum(int(value.get("rx_bytes", 0)) for value in networks.values())
        transmit = sum(int(value.get("tx_bytes", 0)) for value in networks.values())
        return {
            "container_found": True,
            "container_status": state.get("Status", "unknown")[:50],
            "health_status": state.get("Health", {}).get("Status", "none")[:50],
            "restart_count": int(state.get("RestartCount", attrs.get("RestartCount", 0)) or 0),
            "started_at": str(state.get("StartedAt") or "")[:100] or None,
            "image_name": image_name,
            "recent_logs": recent_logs,
            "cpu_percent": self._cpu_percent(stats),
            "memory_usage_bytes": int(memory.get("usage", 0) or 0),
            "memory_limit_bytes": int(memory.get("limit", 0) or 0),
            "network_receive_bytes": receive,
            "network_transmit_bytes": transmit,
        }

    def restart_booking_service(self) -> dict[str, object]:
        container = self._container()
        container.restart(timeout=self.settings.recovery_agent_restart_timeout_seconds)
        container.reload()
        state = (container.attrs or {}).get("State", {})
        return {
            "action": "restart_booking_service",
            "target_service": "booking-service",
            "result": "completed",
            "container_status": state.get("Status", "unknown")[:50],
            "restart_count": int(
                state.get("RestartCount", (container.attrs or {}).get("RestartCount", 0)) or 0
            ),
        }
