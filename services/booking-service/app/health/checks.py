from sqlalchemy import text
from sqlalchemy.orm import Session

from app.observability.metrics import DatabaseTimer, READINESS_STATUS, observe_database_error


def database_is_ready(db: Session) -> bool:
    timer = DatabaseTimer("health_check")
    try:
        db.execute(text("SELECT 1"))
        READINESS_STATUS.set(1)
        return True
    except Exception as exc:
        READINESS_STATUS.set(0)
        observe_database_error("health_check", exc)
        return False
    finally:
        timer.observe()
