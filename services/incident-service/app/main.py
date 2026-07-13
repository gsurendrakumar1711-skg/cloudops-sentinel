import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from starlette.responses import Response

from app.api.router import api_router
from app.api.routes.health import router as health_router
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.db.session import SessionLocal
from app.observability.metrics import REGISTRY, refresh_persistence_metrics, set_application_info
from app.observability.middleware import RequestContextMiddleware
from app.orchestration.state import get_service_state, sync_state_metrics
from app.recovery.policies import ensure_recovery_policies
from app.services.alert_processor import ensure_booking_service

logger = logging.getLogger(__name__)


def create_app(settings_override: Settings | None = None) -> FastAPI:
    settings = settings_override or get_settings()
    configure_logging(settings.log_level)
    set_application_info(
        settings.incident_service_name,
        settings.incident_service_version,
        settings.incident_environment,
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        if settings.incident_environment == "development":
            with SessionLocal() as db:
                ensure_booking_service(db, settings.incident_environment)
                ensure_recovery_policies(db)
                state = get_service_state(
                    db, "booking-service", settings.incident_environment
                )
                sync_state_metrics(state)
                db.commit()
        else:
            with SessionLocal() as db:
                ensure_recovery_policies(db)
                state = get_service_state(
                    db, "booking-service", settings.incident_environment
                )
                sync_state_metrics(state)
                db.commit()
        yield

    application = FastAPI(
        title="CloudOps Sentinel Incident Service",
        version=settings.incident_service_version,
        description=(
            "Sprint 5 persistent recovery orchestration and reliability controls. "
            "Manual lifecycle, diagnostics, and recovery APIs are "
            "unauthenticated for isolated local development and require authentication "
            "and RBAC before production use."
        ),
        lifespan=lifespan,
    )
    application.state.settings = settings
    application.add_middleware(RequestContextMiddleware, settings=settings)
    application.include_router(health_router)
    application.include_router(api_router)

    @application.get("/metrics", include_in_schema=False)
    def metrics() -> Response:
        refresh_persistence_metrics()
        return Response(
            content=generate_latest(REGISTRY), headers={"Content-Type": CONTENT_TYPE_LATEST}
        )

    @application.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.exception(
            "Unhandled incident-service request error",
            extra={
                "method": request.method,
                "path": request.url.path,
                "service": settings.incident_service_name,
                "version": settings.incident_service_version,
                "environment": settings.incident_environment,
            },
        )
        return JSONResponse(status_code=500, content={"detail": "Internal server error"})

    return application


app = create_app()
