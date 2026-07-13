from typing import Annotated

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.observability.metrics import READINESS_STATUS, observe_database_error

router = APIRouter(prefix="/health", tags=["health"])
DatabaseSession = Annotated[Session, Depends(get_db)]


def database_is_ready(db: Session) -> bool:
    try:
        db.execute(text("SELECT 1"))
        READINESS_STATUS.set(1)
        return True
    except Exception as exc:
        READINESS_STATUS.set(0)
        observe_database_error("health_check", exc)
        return False


@router.get("/live")
def liveness() -> dict[str, str]:
    return {"status": "alive"}


@router.get("/ready")
def readiness(response: Response, db: DatabaseSession) -> dict[str, str]:
    if database_is_ready(db):
        return {"status": "ready"}
    response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return {"status": "not_ready"}
