import logging
import re
from time import perf_counter
from uuid import uuid4

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.routing import compile_path

from app.core.config import Settings
from app.core.request_context import reset_request_id, set_request_id
from app.observability.metrics import (
    BOOKING_OPERATIONS,
    HTTP_REQUEST_DURATION,
    HTTP_REQUESTS,
    HTTP_REQUESTS_IN_PROGRESS,
)

logger = logging.getLogger("cloudops.access")
_REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")


def _request_id_from_header(value: str | None) -> str:
    if value is not None and _REQUEST_ID_PATTERN.fullmatch(value):
        return value
    return str(uuid4())


def _route_candidates(routes: list[object], prefix: str = "") -> list[tuple[str, set[str] | None]]:
    candidates: list[tuple[str, set[str] | None]] = []
    for route in routes:
        path_regex = getattr(route, "path_regex", None)
        path = getattr(route, "path", None)
        methods = getattr(route, "methods", None)
        if path_regex is not None and path is not None:
            candidates.append((f"{prefix}{path}", methods))
            continue

        original_router = getattr(route, "original_router", None)
        include_context = getattr(route, "include_context", None)
        if original_router is not None and include_context is not None:
            candidates.extend(
                _route_candidates(
                    original_router.routes,
                    prefix=f"{prefix}{include_context.prefix}",
                )
            )
    return candidates


def _normalized_route(request: Request) -> str:
    for path, methods in _route_candidates(request.app.routes):
        path_regex, _, _ = compile_path(path)
        method_matches = methods is None or request.method in methods
        if path_regex.fullmatch(request.url.path) and method_matches:
            return path
    return "unmatched"


class ObservabilityMiddleware(BaseHTTPMiddleware):
    def __init__(self, app: object, settings: Settings) -> None:
        super().__init__(app)
        self.settings = settings

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        request_id = _request_id_from_header(request.headers.get("X-Request-ID"))
        token = set_request_id(request_id)
        method = request.method.upper()
        route = _normalized_route(request)
        started_at = perf_counter()
        status_code = 500
        in_progress = HTTP_REQUESTS_IN_PROGRESS.labels(method=method, route=route)
        in_progress.inc()

        try:
            response = await call_next(request)
            status_code = response.status_code
            response.headers["X-Request-ID"] = request_id
            if route == "/api/bookings" and method == "POST" and status_code == 422:
                BOOKING_OPERATIONS.labels(operation="create", result="validation_error").inc()
            return response
        except Exception:
            logger.exception(
                "Unhandled request error",
                extra={
                    "request_id": request_id,
                    "method": method,
                    "route": route,
                    "path": request.url.path,
                    "service": self.settings.service_name,
                    "version": self.settings.service_version,
                    "environment": self.settings.environment,
                },
            )
            raise
        finally:
            duration = perf_counter() - started_at
            in_progress.dec()
            HTTP_REQUESTS.labels(
                method=method, route=route, status_code=str(status_code)
            ).inc()
            HTTP_REQUEST_DURATION.labels(method=method, route=route).observe(duration)
            logger.info(
                "HTTP request completed",
                extra={
                    "request_id": request_id,
                    "method": method,
                    "route": route,
                    "path": request.url.path,
                    "status_code": status_code,
                    "duration_ms": round(duration * 1000, 3),
                    "client_host": request.client.host if request.client else None,
                    "service": self.settings.service_name,
                    "version": self.settings.service_version,
                    "environment": self.settings.environment,
                },
            )
            reset_request_id(token)
