from time import perf_counter
from typing import Final

from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram
from sqlalchemy.exc import IntegrityError, OperationalError, SQLAlchemyError, TimeoutError

REGISTRY: Final = CollectorRegistry(auto_describe=True)

HTTP_LATENCY_BUCKETS: Final = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10)
DATABASE_LATENCY_BUCKETS: Final = (0.001, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5)

HTTP_REQUESTS = Counter(
    "cloudops_booking_http_requests_total",
    "Total booking-service HTTP requests by method, normalized route, and response status.",
    ("method", "route", "status_code"),
    registry=REGISTRY,
)
HTTP_REQUEST_DURATION = Histogram(
    "cloudops_booking_http_request_duration_seconds",
    "Booking-service HTTP request duration in seconds by method and normalized route.",
    ("method", "route"),
    buckets=HTTP_LATENCY_BUCKETS,
    registry=REGISTRY,
)
HTTP_REQUESTS_IN_PROGRESS = Gauge(
    "cloudops_booking_http_requests_in_progress",
    "Booking-service HTTP requests currently being processed.",
    ("method", "route"),
    registry=REGISTRY,
)
BOOKING_OPERATIONS = Counter(
    "cloudops_booking_operations_total",
    "Booking business operations by bounded operation and result.",
    ("operation", "result"),
    registry=REGISTRY,
)
DATABASE_OPERATION_DURATION = Histogram(
    "cloudops_booking_database_operation_duration_seconds",
    "Database operation duration in seconds by bounded operation name.",
    ("operation",),
    buckets=DATABASE_LATENCY_BUCKETS,
    registry=REGISTRY,
)
DATABASE_ERRORS = Counter(
    "cloudops_booking_database_errors_total",
    "Database errors by bounded operation and error classification.",
    ("operation", "error_type"),
    registry=REGISTRY,
)
READINESS_STATUS = Gauge(
    "cloudops_booking_readiness_status",
    "Whether the latest booking-service readiness database check succeeded (1) or failed (0).",
    registry=REGISTRY,
)
APPLICATION_INFO = Gauge(
    "cloudops_booking_application_info",
    "Static booking-service build and runtime environment information.",
    ("service", "version", "environment"),
    registry=REGISTRY,
)
SIMULATION_EVENTS = Counter(
    "cloudops_booking_simulation_events_total",
    "Controlled local simulation lifecycle events by bounded type and result.",
    ("simulation_type", "result"),
    registry=REGISTRY,
)


def set_application_info(service: str, version: str, environment: str) -> None:
    APPLICATION_INFO.labels(service=service, version=version, environment=environment).set(1)


def classify_database_error(exc: BaseException) -> str:
    if isinstance(exc, TimeoutError):
        return "timeout"
    if isinstance(exc, IntegrityError):
        return "integrity_error"
    if isinstance(exc, OperationalError):
        return "connection_error"
    return "unknown_database_error"


def observe_database_error(operation: str, exc: BaseException) -> None:
    DATABASE_ERRORS.labels(operation=operation, error_type=classify_database_error(exc)).inc()


class DatabaseTimer:
    def __init__(self, operation: str) -> None:
        self.operation = operation
        self.started_at = perf_counter()

    def observe(self) -> None:
        DATABASE_OPERATION_DURATION.labels(operation=self.operation).observe(
            perf_counter() - self.started_at
        )
