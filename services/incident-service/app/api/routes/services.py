from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.serializers import service_dict
from app.db.session import get_db
from app.models.entities import ServiceRecord

router = APIRouter(prefix="/services", tags=["service-catalog"])
DatabaseSession = Annotated[Session, Depends(get_db)]


@router.get("")
def list_services(db: DatabaseSession) -> dict[str, Any]:
    services = list(db.scalars(select(ServiceRecord).order_by(ServiceRecord.name)).all())
    return {"items": [service_dict(service) for service in services]}


@router.get("/{service_id}")
def get_service(service_id: int, db: DatabaseSession) -> dict[str, Any]:
    service = db.get(ServiceRecord, service_id)
    if service is None:
        raise HTTPException(status_code=404, detail="Service not found")
    return service_dict(service)
