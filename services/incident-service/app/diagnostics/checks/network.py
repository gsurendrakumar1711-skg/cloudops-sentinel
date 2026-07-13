import socket

from app.diagnostics.models import CheckContext, CheckResult
from app.models.enums import DiagnosticCheckCategory, DiagnosticCheckStatus

HOSTS = ("booking-service", "postgres", "prometheus", "alertmanager")
TARGETS = (
    ("booking-service", 8000),
    ("postgres", 5432),
    ("prometheus", 9090),
    ("alertmanager", 9093),
)


def dns_resolution(context: CheckContext) -> CheckResult:
    results: dict[str, bool] = {}
    for host in HOSTS:
        try:
            socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
            results[host] = True
        except OSError:
            results[host] = False
    passed = all(results.values())
    return CheckResult(
        "internal_dns_resolution",
        DiagnosticCheckCategory.network,
        DiagnosticCheckStatus.passed if passed else DiagnosticCheckStatus.failed,
        "Internal DNS resolution passed." if passed else "One or more internal names failed.",
        {"hosts": results},
    )


def tcp_connectivity(context: CheckContext) -> CheckResult:
    results: dict[str, bool] = {}
    for host, port in TARGETS:
        key = f"{host}:{port}"
        try:
            with socket.create_connection(
                (host, port), timeout=context.settings.diagnostic_tcp_timeout_seconds
            ):
                results[key] = True
        except OSError:
            results[key] = False
    passed = all(results.values())
    return CheckResult(
        "internal_tcp_connectivity",
        DiagnosticCheckCategory.network,
        DiagnosticCheckStatus.passed if passed else DiagnosticCheckStatus.failed,
        "Internal TCP connectivity passed."
        if passed
        else "One or more internal TCP targets failed.",
        {"targets": results},
    )
