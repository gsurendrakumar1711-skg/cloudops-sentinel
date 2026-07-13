from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.serializers import recovery_attempt_dict, recovery_policy_dict
from app.db.session import get_db
from app.models.entities import DiagnosticRun, Incident, RecoveryPolicy
from app.recovery.agent_client import RecoveryAgentUnavailable
from app.recovery.policies import recommend_policy
from app.recovery.service import (
    RecoveryApprovalRequired,
    RecoveryConflict,
    RecoveryValidationError,
    execute_manual_recovery,
)
from app.schemas.recovery import RecoveryAttemptRequest

router = APIRouter(tags=["recovery-policy"])
DatabaseSession = Annotated[Session, Depends(get_db)]


@router.get("/recovery-policies")
def list_recovery_policies(db: DatabaseSession) -> dict[str, Any]:
    policies = list(db.scalars(select(RecoveryPolicy).order_by(RecoveryPolicy.id)).all())
    return {"items": [recovery_policy_dict(policy) for policy in policies]}


@router.get("/recovery-policies/recommend")
def get_policy_recommendation(
    incident_id: int, diagnostic_run_id: int, db: DatabaseSession
) -> dict[str, Any]:
    incident = db.get(Incident, incident_id)
    if incident is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    diagnostic_run = db.scalar(
        select(DiagnosticRun).where(
            DiagnosticRun.id == diagnostic_run_id,
            DiagnosticRun.incident_id == incident_id,
        )
    )
    if diagnostic_run is None:
        raise HTTPException(status_code=404, detail="Diagnostic run not found")
    policy = recommend_policy(db, incident, diagnostic_run)
    return {
        "incident_id": incident.id,
        "diagnostic_run_id": diagnostic_run.id,
        "probable_cause": diagnostic_run.probable_cause,
        "matched_policy": recovery_policy_dict(policy) if policy else None,
        "explanation": (
            "Matched enabled policy by probable cause and incident category."
            if policy
            else "No enabled policy matched; continue manual investigation."
        ),
    }


@router.post(
    "/incidents/{incident_id}/recovery-attempts",
    status_code=status.HTTP_201_CREATED,
)
def create_recovery_attempt(
    incident_id: int,
    payload: RecoveryAttemptRequest,
    request: Request,
    db: DatabaseSession,
) -> dict[str, Any]:
    incident = db.get(Incident, incident_id)
    if incident is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    policy = db.get(RecoveryPolicy, payload.policy_id)
    if policy is None:
        raise HTTPException(status_code=404, detail="Recovery policy not found")
    try:
        attempt = execute_manual_recovery(
            db,
            incident=incident,
            policy=policy,
            actor=payload.actor,
            approval_confirmed=payload.approval_confirmed,
            idempotency_key=payload.idempotency_key,
            settings=request.app.state.settings,
        )
    except RecoveryApprovalRequired as exc:
        db.rollback()
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except RecoveryValidationError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except (RecoveryConflict, IntegrityError) as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except RecoveryAgentUnavailable as exc:
        raise HTTPException(status_code=503, detail="Recovery agent unavailable") from exc
    return recovery_attempt_dict(attempt)
