from fastapi import APIRouter

from app.api.routes.alerts import router as alerts_router
from app.api.routes.audit_logs import router as audit_router
from app.api.routes.diagnostics import router as diagnostics_router
from app.api.routes.incidents import router as incidents_router
from app.api.routes.notifications import router as notifications_router
from app.api.routes.orchestrations import router as orchestrations_router
from app.api.routes.recovery import router as recovery_router
from app.api.routes.recovery_state import router as recovery_state_router
from app.api.routes.reliability import router as reliability_router
from app.api.routes.services import router as services_router

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(alerts_router)
api_router.include_router(incidents_router)
api_router.include_router(services_router)
api_router.include_router(audit_router)
api_router.include_router(diagnostics_router)
api_router.include_router(recovery_router)
api_router.include_router(orchestrations_router)
api_router.include_router(recovery_state_router)
api_router.include_router(reliability_router)
api_router.include_router(notifications_router)
