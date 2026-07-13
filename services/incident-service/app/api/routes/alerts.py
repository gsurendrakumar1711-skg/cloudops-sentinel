import logging
import secrets
from typing import Annotated, Any

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Request, status
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.session import get_db
from app.observability.metrics import WEBHOOK_ERRORS, observe_database_error
from app.orchestration.engine import process_automatic_incident
from app.schemas.alertmanager import AlertmanagerWebhook
from app.services.alert_processor import process_webhook

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/alerts", tags=["alert-ingestion"])
DatabaseSession = Annotated[Session, Depends(get_db)]


def authenticate_webhook(
    request: Request, authorization: Annotated[str | None, Header()] = None
) -> None:
    expected = request.app.state.settings.alert_webhook_token.get_secret_value()
    if authorization is None:
        WEBHOOK_ERRORS.labels(error_type="authentication_error").inc()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Webhook authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    scheme, separator, supplied = authorization.partition(" ")
    if (
        separator != " "
        or scheme.lower() != "bearer"
        or not secrets.compare_digest(supplied, expected)
    ):
        WEBHOOK_ERRORS.labels(error_type="authentication_error").inc()
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid webhook token")


@router.post(
    "/alertmanager",
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(authenticate_webhook)],
)
async def receive_alertmanager_webhook(
    request: Request, background_tasks: BackgroundTasks, db: DatabaseSession
) -> dict[str, Any]:
    settings: Settings = request.app.state.settings
    try:
        raw_payload = await request.json()
        batch = AlertmanagerWebhook.model_validate(raw_payload)
    except ValidationError as exc:
        WEBHOOK_ERRORS.labels(error_type="validation_error").inc()
        logger.warning(
            "Alertmanager webhook validation failed",
            extra={
                "action": "alertmanager_validation_failed",
                "validation_errors": [
                    {
                        "location": ".".join(str(part) for part in error["loc"]),
                        "type": error["type"],
                    }
                    for error in exc.errors(
                        include_url=False, include_context=False, include_input=False
                    )
                ],
            },
        )
        raise HTTPException(status_code=400, detail="Malformed Alertmanager payload") from None
    except ValueError:
        WEBHOOK_ERRORS.labels(error_type="validation_error").inc()
        raise HTTPException(status_code=400, detail="Malformed Alertmanager payload") from None

    try:
        results = process_webhook(db, batch, settings)
    except SQLAlchemyError as exc:
        WEBHOOK_ERRORS.labels(error_type="database_error").inc()
        observe_database_error("webhook_batch", exc)
        logger.exception("Database failure while processing Alertmanager webhook")
        raise HTTPException(status_code=500, detail="Internal processing error") from exc
    except Exception as exc:
        WEBHOOK_ERRORS.labels(error_type="processing_error").inc()
        logger.exception("Unexpected failure while processing Alertmanager webhook")
        raise HTTPException(status_code=500, detail="Internal processing error") from exc

    logger.info(
        "Alertmanager webhook batch accepted",
        extra={
            "action": "alertmanager_batch_accepted",
            "alert_count": len(batch.alerts),
            "batch_status": batch.status,
        },
    )
    for result in results:
        if (
            (settings.notifications_enabled or settings.auto_recovery_enabled)
            and result.get("action") == "created"
            and isinstance(result.get("incident_id"), int)
        ):
            background_tasks.add_task(
                process_automatic_incident, int(result["incident_id"]), settings
            )
    return {"accepted": len(results), "results": results}
