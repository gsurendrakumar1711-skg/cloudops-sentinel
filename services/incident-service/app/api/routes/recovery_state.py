from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.enums import ActorType
from app.orchestration.circuit_breaker import refresh_circuit, reset_circuit
from app.orchestration.maintenance import refresh_maintenance, set_maintenance
from app.orchestration.state import (
    BOOKING_SERVICE,
    get_service_state,
    service_state_dict,
)
from app.schemas.orchestration import CircuitResetRequest, MaintenanceRequest
from app.services.audit import record_audit

router = APIRouter(prefix="/recovery-state", tags=["recovery-state"])
DatabaseSession = Annotated[Session, Depends(get_db)]


def _validate_service(service_name: str) -> None:
    if service_name != BOOKING_SERVICE:
        raise HTTPException(status_code=404, detail="Recovery state is available for booking-service only")


def _state(db: Session, service_name: str, environment: str):
    _validate_service(service_name)
    return get_service_state(db, service_name, environment, for_update=True)


@router.get("/{service_name}")
def get_recovery_state(
    service_name: str, request: Request, db: DatabaseSession
) -> dict[str, Any]:
    state = _state(db, service_name, request.app.state.settings.incident_environment)
    expired = refresh_maintenance(state)
    refresh_circuit(state)
    if expired:
        record_audit(
            db,
            incident=None,
            actor_type=ActorType.system,
            actor="recovery-orchestrator",
            action="recovery_maintenance_expired",
            resource_type="service_recovery_state",
            resource_id=str(state.id),
            previous_state="true",
            new_state="false",
            details={"service": service_name},
        )
    db.commit()
    return service_state_dict(state)


@router.post("/{service_name}/reset-circuit")
def reset_service_circuit(
    service_name: str,
    payload: CircuitResetRequest,
    request: Request,
    db: DatabaseSession,
) -> dict[str, Any]:
    settings = request.app.state.settings
    if settings.incident_environment != "development":
        raise HTTPException(status_code=403, detail="Circuit reset is development-only")
    state = _state(db, service_name, settings.incident_environment)
    reset_circuit(db, state, actor=payload.actor, reason=payload.reason)
    db.commit()
    return service_state_dict(state)


@router.post("/{service_name}/maintenance")
def change_maintenance(
    service_name: str,
    payload: MaintenanceRequest,
    request: Request,
    db: DatabaseSession,
) -> dict[str, Any]:
    state = _state(db, service_name, request.app.state.settings.incident_environment)
    set_maintenance(
        db,
        state,
        enabled=payload.enabled,
        actor=payload.actor,
        reason=payload.reason,
        ends_at=payload.ends_at,
    )
    db.commit()
    return service_state_dict(state)


@router.get("/{service_name}/maintenance")
def get_maintenance(
    service_name: str, request: Request, db: DatabaseSession
) -> dict[str, Any]:
    state = _state(db, service_name, request.app.state.settings.incident_environment)
    expired = refresh_maintenance(state)
    if expired:
        record_audit(
            db,
            incident=None,
            actor_type=ActorType.system,
            actor="recovery-orchestrator",
            action="recovery_maintenance_expired",
            resource_type="service_recovery_state",
            resource_id=str(state.id),
            previous_state="true",
            new_state="false",
            details={"service": service_name},
        )
    db.commit()
    result = service_state_dict(state)
    return {
        key: result[key]
        for key in (
            "service_name",
            "environment",
            "maintenance_mode",
            "maintenance_reason",
            "maintenance_started_at",
            "maintenance_ends_at",
        )
    }

