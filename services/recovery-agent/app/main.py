import logging
import re
import secrets
from time import perf_counter
from typing import Annotated, Any

import docker
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from starlette.responses import Response

from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.docker_control import (
    BookingContainerAmbiguous,
    BookingContainerController,
    BookingContainerNotFound,
)
from app.idempotency import IdempotencyStore
from app.observability.metrics import (
    ACTION_DURATION,
    ACTIONS,
    REGISTRY,
    set_application_info,
)
from app.observability.middleware import RequestContextMiddleware

logger = logging.getLogger(__name__)
_BOUNDED_KEY = re.compile(r"^[A-Za-z0-9._:-]{8,128}$")
_BOUNDED_REQUEST_ID = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")


def authenticate(request: Request, authorization: Annotated[str | None, Header()] = None) -> None:
    expected = request.app.state.settings.recovery_agent_token.get_secret_value()
    if authorization is None:
        raise HTTPException(status_code=401, detail="Authentication required")
    scheme, separator, supplied = authorization.partition(" ")
    if (
        separator != " "
        or scheme.lower() != "bearer"
        or not secrets.compare_digest(supplied, expected)
    ):
        raise HTTPException(status_code=403, detail="Invalid recovery-agent token")


def create_app(
    settings_override: Settings | None = None, docker_client: Any | None = None
) -> FastAPI:
    settings = settings_override or get_settings()
    configure_logging(settings.log_level)
    set_application_info(
        settings.recovery_agent_service_name,
        settings.recovery_agent_version,
        settings.recovery_agent_environment,
    )
    client = (
        docker_client
        if docker_client is not None
        else docker.from_env(
            timeout=settings.recovery_agent_docker_timeout_seconds,
            version=settings.recovery_agent_docker_api_version,
        )
    )
    controller = BookingContainerController(client, settings)
    idempotency = IdempotencyStore()
    application = FastAPI(
        title="CloudOps Sentinel Recovery Agent",
        version=settings.recovery_agent_version,
        description="Internal fixed-target Docker diagnostics and one allowlisted restart action.",
    )
    application.state.settings = settings
    application.state.docker_client = client
    application.state.controller = controller
    application.state.idempotency = idempotency
    application.add_middleware(RequestContextMiddleware, settings=settings)

    @application.get("/health/live")
    def live() -> dict[str, str]:
        return {"status": "alive"}

    @application.get("/health/ready")
    def ready() -> dict[str, str]:
        try:
            client.ping()
            return {"status": "ready"}
        except Exception as exc:
            raise HTTPException(status_code=503, detail="Docker API unavailable") from exc

    @application.get("/metrics", include_in_schema=False)
    def metrics() -> Response:
        return Response(
            content=generate_latest(REGISTRY),
            headers={"Content-Type": CONTENT_TYPE_LATEST},
        )

    @application.get(
        "/api/v1/diagnostics/booking-service",
        dependencies=[Depends(authenticate)],
    )
    def booking_diagnostics() -> dict[str, object]:
        return controller.diagnostics()

    @application.post(
        "/api/v1/actions/restart-booking-service",
        dependencies=[Depends(authenticate)],
    )
    def restart_booking(
        x_request_id: Annotated[str | None, Header(alias="X-Request-ID")] = None,
        idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
    ) -> dict[str, object]:
        if x_request_id is None or not _BOUNDED_REQUEST_ID.fullmatch(x_request_id):
            raise HTTPException(status_code=400, detail="Explicit valid X-Request-ID required")
        if idempotency_key is None or not _BOUNDED_KEY.fullmatch(idempotency_key):
            raise HTTPException(status_code=400, detail="Valid Idempotency-Key required")
        cached = idempotency.get(idempotency_key)
        if cached is not None:
            cached["idempotent_replay"] = True
            return cached
        started = perf_counter()
        try:
            result = controller.restart_booking_service()
            result["idempotent_replay"] = False
            idempotency.put(idempotency_key, result)
            ACTIONS.labels(action="restart_booking_service", result="succeeded").inc()
            logger.info(
                "Allowlisted recovery action completed",
                extra={
                    "request_id": x_request_id,
                    "action": "restart_booking_service",
                    "target_service": "booking-service",
                    "result": "succeeded",
                    "duration_ms": round((perf_counter() - started) * 1000, 3),
                },
            )
            return result
        except BookingContainerNotFound as exc:
            ACTIONS.labels(action="restart_booking_service", result="not_found").inc()
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except BookingContainerAmbiguous as exc:
            ACTIONS.labels(action="restart_booking_service", result="rejected").inc()
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        finally:
            ACTION_DURATION.labels(action="restart_booking_service").observe(
                perf_counter() - started
            )

    return application


app = create_app()
