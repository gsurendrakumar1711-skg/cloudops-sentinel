import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from starlette.responses import Response

from app.api.router import api_router
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.health.router import router as health_router
from app.observability.metrics import REGISTRY, set_application_info
from app.observability.middleware import ObservabilityMiddleware
from app.simulation.router import router as simulation_router

logger = logging.getLogger(__name__)

def create_app(settings_override: Settings | None = None) -> FastAPI:
    settings = settings_override or get_settings()
    configure_logging(settings.log_level)
    set_application_info(settings.service_name, settings.service_version, settings.environment)

    application = FastAPI(
        title=settings.app_name,
        version=settings.service_version,
        description="Travel booking workload with local reliability observability.",
    )
    application.state.settings = settings
    application.add_middleware(ObservabilityMiddleware, settings=settings)
    application.include_router(health_router)
    application.include_router(api_router, prefix="/api")
    application.include_router(simulation_router)

    @application.get("/metrics", include_in_schema=False)
    def metrics() -> Response:
        return Response(
            content=generate_latest(REGISTRY), headers={"Content-Type": CONTENT_TYPE_LATEST}
        )

    @application.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.exception(
            "Unhandled request error",
            extra={
                "method": request.method,
                "path": request.url.path,
                "service": settings.service_name,
                "version": settings.service_version,
                "environment": settings.environment,
            },
        )
        return JSONResponse(status_code=500, content={"detail": "Internal server error"})

    return application


app = create_app()
