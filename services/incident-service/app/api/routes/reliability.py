from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.entities import Incident, ReliabilityMeasurement
from app.reliability.service import (
    reliability_measurement_dict,
    reliability_summary,
    update_reliability_measurement,
)

router = APIRouter(prefix="/reliability", tags=["reliability"])
DatabaseSession = Annotated[Session, Depends(get_db)]


@router.get("/summary")
def get_reliability_summary(db: DatabaseSession) -> dict[str, Any]:
    return reliability_summary(db)


@router.get("/incidents/{incident_id}")
def get_incident_reliability(
    incident_id: int, db: DatabaseSession
) -> dict[str, Any]:
    incident = db.get(Incident, incident_id)
    if incident is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    measurement = db.scalar(
        select(ReliabilityMeasurement).where(
            ReliabilityMeasurement.incident_id == incident_id
        )
    )
    if measurement is None:
        measurement = update_reliability_measurement(db, incident=incident)
        db.commit()
    return reliability_measurement_dict(measurement)

