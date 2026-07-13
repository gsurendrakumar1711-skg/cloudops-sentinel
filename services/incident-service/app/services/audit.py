from typing import Any

from sqlalchemy.orm import Session

from app.models.entities import AuditLog, Incident
from app.models.enums import ActorType


def record_audit(
    db: Session,
    *,
    incident: Incident | None,
    actor_type: ActorType,
    actor: str,
    action: str,
    resource_type: str,
    resource_id: str,
    previous_state: str | None = None,
    new_state: str | None = None,
    details: dict[str, Any] | None = None,
) -> AuditLog:
    entry = AuditLog(
        incident=incident,
        actor_type=actor_type,
        actor=actor[:100],
        action=action[:100],
        resource_type=resource_type[:50],
        resource_id=resource_id[:100],
        previous_state=previous_state,
        new_state=new_state,
        details_json=details or {},
    )
    db.add(entry)
    return entry
