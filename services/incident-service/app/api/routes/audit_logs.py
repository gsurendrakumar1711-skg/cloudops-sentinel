from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.serializers import audit_log_dict
from app.db.session import get_db
from app.models.entities import AuditLog
from app.models.enums import ActorType

router = APIRouter(prefix="/audit-logs", tags=["audit"])
DatabaseSession = Annotated[Session, Depends(get_db)]


@router.get("")
def list_audit_logs(
    db: DatabaseSession,
    incident_id: int | None = None,
    actor_type: ActorType | None = None,
    action: str | None = Query(default=None, max_length=100),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> dict[str, Any]:
    conditions = []
    if incident_id is not None:
        conditions.append(AuditLog.incident_id == incident_id)
    if actor_type is not None:
        conditions.append(AuditLog.actor_type == actor_type)
    if action is not None:
        conditions.append(AuditLog.action == action)
    total = db.scalar(select(func.count(AuditLog.id)).where(*conditions)) or 0
    entries = list(
        db.scalars(
            select(AuditLog)
            .where(*conditions)
            .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        ).all()
    )
    return {
        "items": [audit_log_dict(entry) for entry in entries],
        "page": page,
        "page_size": page_size,
        "total": total,
    }
