from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.serializers import recovery_orchestration_dict
from app.db.session import get_db
from app.models.entities import Incident, RecoveryOrchestration
from app.models.enums import OrchestrationState, OrchestrationTriggerType
from app.orchestration.engine import (
    OrchestrationConflict,
    process_retry,
    start_orchestration,
)
from app.schemas.orchestration import OrchestrateRequest, RetryProcessRequest

router = APIRouter(tags=["recovery-orchestration"])
DatabaseSession = Annotated[Session, Depends(get_db)]


def _blocked_status(orchestration: RecoveryOrchestration) -> None:
    blocked_by_eligibility = (
        orchestration.current_state == OrchestrationState.escalated
        and orchestration.eligibility_result is False
    )
    if orchestration.current_state not in {
        OrchestrationState.blocked,
        OrchestrationState.waiting_for_lock,
    } and not blocked_by_eligibility:
        return
    reason = orchestration.eligibility_reason or "RECOVERY_BLOCKED"
    code = status.HTTP_403_FORBIDDEN if reason in {
        "POLICY_DISABLED",
        "POLICY_RISK_TOO_HIGH",
        "ACTION_NOT_ALLOWLISTED",
    } else status.HTTP_409_CONFLICT
    raise HTTPException(
        status_code=code,
        detail={"reason": reason, "orchestration_id": orchestration.id},
    )


@router.post(
    "/incidents/{incident_id}/orchestrate",
    status_code=status.HTTP_201_CREATED,
)
def orchestrate_incident(
    incident_id: int,
    payload: OrchestrateRequest,
    request: Request,
    db: DatabaseSession,
) -> dict[str, Any]:
    incident = db.get(Incident, incident_id)
    if incident is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    try:
        orchestration = start_orchestration(
            db,
            incident=incident,
            actor=payload.actor,
            trigger_type=OrchestrationTriggerType.manual,
            settings=request.app.state.settings,
        )
    except OrchestrationConflict as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    _blocked_status(orchestration)
    return recovery_orchestration_dict(orchestration)


@router.get("/incidents/{incident_id}/orchestrations")
def list_incident_orchestrations(
    incident_id: int,
    db: DatabaseSession,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> dict[str, Any]:
    if db.get(Incident, incident_id) is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    condition = RecoveryOrchestration.incident_id == incident_id
    total = db.scalar(select(func.count(RecoveryOrchestration.id)).where(condition)) or 0
    items = list(
        db.scalars(
            select(RecoveryOrchestration)
            .where(condition)
            .order_by(RecoveryOrchestration.created_at.desc(), RecoveryOrchestration.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        ).all()
    )
    return {
        "items": [recovery_orchestration_dict(item) for item in items],
        "page": page,
        "page_size": page_size,
        "total": total,
    }


@router.get("/recovery-orchestrations/{orchestration_id}")
def get_orchestration(
    orchestration_id: int, db: DatabaseSession
) -> dict[str, Any]:
    orchestration = db.get(RecoveryOrchestration, orchestration_id)
    if orchestration is None:
        raise HTTPException(status_code=404, detail="Recovery orchestration not found")
    return recovery_orchestration_dict(orchestration)


@router.post("/recovery-orchestrations/{orchestration_id}/process-retry")
def process_orchestration_retry(
    orchestration_id: int,
    payload: RetryProcessRequest,
    request: Request,
    db: DatabaseSession,
) -> dict[str, Any]:
    orchestration = db.get(RecoveryOrchestration, orchestration_id)
    if orchestration is None:
        raise HTTPException(status_code=404, detail="Recovery orchestration not found")
    try:
        orchestration = process_retry(
            db,
            orchestration=orchestration,
            settings=request.app.state.settings,
            actor=payload.actor,
        )
    except OrchestrationConflict as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    _blocked_status(orchestration)
    return recovery_orchestration_dict(orchestration)
