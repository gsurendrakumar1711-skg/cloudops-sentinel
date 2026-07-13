from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.serializers import diagnostic_check_dict, diagnostic_run_dict
from app.db.session import get_db
from app.diagnostics.engine import DiagnosticRunConflict, run_diagnostics
from app.models.entities import DiagnosticCheck, DiagnosticRun, Incident
from app.schemas.diagnostics import DiagnosticRequest

router = APIRouter(tags=["diagnostics"])
DatabaseSession = Annotated[Session, Depends(get_db)]


def _incident_or_404(db: Session, incident_id: int) -> Incident:
    incident = db.get(Incident, incident_id)
    if incident is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    return incident


@router.post(
    "/incidents/{incident_id}/diagnostics",
    status_code=status.HTTP_201_CREATED,
)
def start_diagnostics(
    incident_id: int,
    payload: DiagnosticRequest,
    request: Request,
    db: DatabaseSession,
) -> dict[str, Any]:
    incident = _incident_or_404(db, incident_id)
    try:
        run = run_diagnostics(
            db,
            incident,
            level=payload.level,
            actor=payload.actor,
            settings=request.app.state.settings,
        )
    except DiagnosticRunConflict as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return diagnostic_run_dict(run)
@router.get("/incidents/{incident_id}/diagnostics")
def list_diagnostics(incident_id: int, db: DatabaseSession) -> dict[str, Any]:
    _incident_or_404(db, incident_id)
    runs = list(
        db.scalars(
            select(DiagnosticRun)
            .where(DiagnosticRun.incident_id == incident_id)
            .order_by(DiagnosticRun.created_at.desc(), DiagnosticRun.id.desc())
        ).all()
    )
    return {"items": [diagnostic_run_dict(run, include_checks=False) for run in runs]}


@router.get("/incidents/{incident_id}/diagnostics/{diagnostic_run_id}")
def get_diagnostic_run(
    incident_id: int, diagnostic_run_id: int, db: DatabaseSession
) -> dict[str, Any]:
    _incident_or_404(db, incident_id)
    run = db.scalar(
        select(DiagnosticRun).where(
            DiagnosticRun.id == diagnostic_run_id,
            DiagnosticRun.incident_id == incident_id,
        )
    )
    if run is None:
        raise HTTPException(status_code=404, detail="Diagnostic run not found")
    return diagnostic_run_dict(run)


@router.get("/diagnostic-checks/{check_id}")
def get_diagnostic_check(check_id: int, db: DatabaseSession) -> dict[str, Any]:
    check = db.get(DiagnosticCheck, check_id)
    if check is None:
        raise HTTPException(status_code=404, detail="Diagnostic check not found")
    return diagnostic_check_dict(check)
