from typing import Final

from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram

REGISTRY: Final = CollectorRegistry(auto_describe=True)

ACTIONS = Counter(
    "cloudops_recovery_agent_actions_total",
    "Allowlisted recovery-agent operations by action and result.",
    ("action", "result"),
    registry=REGISTRY,
)
ACTION_DURATION = Histogram(
    "cloudops_recovery_agent_action_duration_seconds",
    "Allowlisted recovery-agent action duration by action.",
    ("action",),
    buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 20),
    registry=REGISTRY,
)
APPLICATION_INFO = Gauge(
    "cloudops_recovery_agent_application_info",
    "Recovery-agent build and environment identity.",
    ("service", "version", "environment"),
    registry=REGISTRY,
)


def set_application_info(service: str, version: str, environment: str) -> None:
    APPLICATION_INFO.labels(service=service, version=version, environment=environment).set(1)
