from fastapi import APIRouter

from app.api.routes.alerts import router as alerts_router
from app.api.routes.audit_logs import router as audit_router
from app.api.routes.diagnostics import router as diagnostics_router
from app.api.routes.incidents import router as incidents_router
from app.api.routes.recovery import router as recovery_router
from app.api.routes.services import router as services_router

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(alerts_router)
api_router.include_router(incidents_router)
api_router.include_router(services_router)
api_router.include_router(audit_router)
api_router.include_router(diagnostics_router)
api_router.include_router(recovery_router)
