from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.serializers import notification_dict
from app.db.session import get_db
from app.models.entities import Notification
from app.models.enums import NotificationChannel, NotificationDeliveryStatus

NotificationEvent = Literal[
    "incident_created",
    "recovery_started",
    "recovery_succeeded",
    "recovery_failed",
    "retry_scheduled",
    "circuit_opened",
    "incident_escalated",
    "incident_recovered",
]

router = APIRouter(prefix="/notifications", tags=["notifications"])
DatabaseSession = Annotated[Session, Depends(get_db)]


@router.get("")
def list_notifications(
    db: DatabaseSession,
    channel: NotificationChannel | None = None,
    event_type: NotificationEvent | None = None,
    delivery_status: NotificationDeliveryStatus | None = None,
    incident_id: int | None = Query(default=None, gt=0),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> dict[str, Any]:
    conditions = []
    if channel is not None:
        conditions.append(Notification.channel == channel)
    if event_type is not None:
        conditions.append(Notification.event_type == event_type)
    if delivery_status is not None:
        conditions.append(Notification.delivery_status == delivery_status)
    if incident_id is not None:
        conditions.append(Notification.incident_id == incident_id)
    total = db.scalar(select(func.count(Notification.id)).where(*conditions)) or 0
    items = list(
        db.scalars(
            select(Notification)
            .where(*conditions)
            .order_by(Notification.created_at.desc(), Notification.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        ).all()
    )
    return {
        "items": [notification_dict(item) for item in items],
        "page": page,
        "page_size": page_size,
        "total": total,
    }

