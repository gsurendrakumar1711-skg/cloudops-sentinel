import json
import logging
from datetime import UTC, datetime

import httpx
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models.entities import Incident, Notification, RecoveryOrchestration
from app.models.enums import NotificationChannel, NotificationDeliveryStatus
from app.observability.metrics import NOTIFICATIONS_TOTAL

logger = logging.getLogger(__name__)

NOTIFICATION_EVENTS = frozenset(
    {
        "incident_created",
        "recovery_started",
        "recovery_succeeded",
        "recovery_failed",
        "retry_scheduled",
        "circuit_opened",
        "incident_escalated",
        "incident_recovered",
    }
)


def _safe_message(
    incident: Incident, event_type: str, details: dict[str, object]
) -> tuple[str, str, dict[str, object]]:
    safe = {
        "incident_number": incident.incident_number,
        "service": incident.service.name,
        "severity": incident.severity.value,
        "status": incident.status.value,
        "action": str(details.get("action", "none"))[:100],
        "result": str(details.get("result", event_type))[:100],
        "attempt_count": max(0, int(details.get("attempt_count", 0) or 0)),
        "probable_cause": str(details.get("probable_cause", "unknown"))[:100],
        "recovery_duration_seconds": details.get("recovery_duration_seconds"),
        "next_action": str(details.get("next_action", "review incident timeline"))[:500],
    }
    subject = f"[{incident.severity.value}] {event_type}: {incident.incident_number}"[:250]
    return subject, json.dumps(safe, sort_keys=True, default=str)[:2000], safe


def _new_notification(
    *,
    incident: Incident,
    orchestration: RecoveryOrchestration | None,
    channel: NotificationChannel,
    event_type: str,
    recipient: str,
    subject: str,
    message: str,
) -> Notification:
    return Notification(
        incident=incident,
        recovery_orchestration=orchestration,
        channel=channel,
        event_type=event_type,
        recipient=recipient[:250],
        subject=subject,
        message=message,
        delivery_status=NotificationDeliveryStatus.pending,
        attempts=0,
    )


def _record_metric(notification: Notification) -> None:
    NOTIFICATIONS_TOTAL.labels(
        channel=notification.channel.value,
        event_type=notification.event_type,
        result=notification.delivery_status.value,
    ).inc()


def emit_notifications(
    db: Session,
    *,
    incident: Incident,
    event_type: str,
    settings: Settings,
    orchestration: RecoveryOrchestration | None = None,
    details: dict[str, object] | None = None,
) -> list[Notification]:
    if event_type not in NOTIFICATION_EVENTS:
        raise ValueError("Unsupported notification event")
    subject, message, safe_payload = _safe_message(incident, event_type, details or {})
    created: list[Notification] = []

    log_notice = _new_notification(
        incident=incident,
        orchestration=orchestration,
        channel=NotificationChannel.log,
        event_type=event_type,
        recipient="structured-log",
        subject=subject,
        message=message,
    )
    log_notice.attempts = 1
    log_notice.delivery_status = NotificationDeliveryStatus.sent
    log_notice.sent_at = datetime.now(UTC)
    db.add(log_notice)
    created.append(log_notice)
    logger.info("Recovery notification", extra={"notification_event": event_type, **safe_payload})

    webhook = _new_notification(
        incident=incident,
        orchestration=orchestration,
        channel=NotificationChannel.webhook,
        event_type=event_type,
        recipient=settings.notification_webhook_url or "not-configured",
        subject=subject,
        message=message,
    )
    db.add(webhook)
    created.append(webhook)
    if not settings.notification_webhook_url:
        webhook.delivery_status = NotificationDeliveryStatus.skipped
        webhook.failure_reason = "webhook_not_configured"
    else:
        for attempt_number in range(1, settings.notification_webhook_max_attempts + 1):
            webhook.attempts = attempt_number
            try:
                response = httpx.post(
                    settings.notification_webhook_url,
                    json={"event_type": event_type, **safe_payload},
                    timeout=settings.notification_webhook_timeout_seconds,
                    follow_redirects=False,
                )
                if 200 <= response.status_code < 300:
                    webhook.delivery_status = NotificationDeliveryStatus.sent
                    webhook.sent_at = datetime.now(UTC)
                    break
                webhook.failure_reason = f"http_{response.status_code}"[:500]
            except httpx.HTTPError as exc:
                webhook.failure_reason = type(exc).__name__[:500]
        if webhook.delivery_status == NotificationDeliveryStatus.pending:
            webhook.delivery_status = NotificationDeliveryStatus.failed

    email_stub = _new_notification(
        incident=incident,
        orchestration=orchestration,
        channel=NotificationChannel.email_stub,
        event_type=event_type,
        recipient=settings.notification_email_recipient,
        subject=subject,
        message=message,
    )
    email_stub.delivery_status = NotificationDeliveryStatus.skipped
    email_stub.failure_reason = "email_delivery_is_a_local_stub"
    db.add(email_stub)
    created.append(email_stub)
    logger.info(
        "Email notification stub",
        extra={"notification_event": event_type, "recipient": settings.notification_email_recipient},
    )

    db.flush()
    for notification in created:
        _record_metric(notification)
    return created

