import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from time import perf_counter

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models.entities import (
    AlertEvent,
    Incident,
    RecoveryOrchestration,
    ServiceRecord,
    pending_incident_number,
)
from app.models.enums import (
    ActorType,
    AlertStatus,
    BusinessCriticality,
    IncidentSeverity,
    IncidentStatus,
    CircuitState,
    OrchestrationState,
    OrchestrationTriggerType,
)
from app.observability.metrics import (
    ALERTS_RECEIVED,
    INCIDENTS_CREATED,
    INCIDENTS_DEDUPLICATED,
    PROCESSING_DURATION,
    metric_alert_name,
)
from app.policies.alerts import is_recovery_system_alert
from app.policies.severity import classify_category, classify_severity
from app.schemas.alertmanager import AlertmanagerAlert, AlertmanagerWebhook
from app.services.audit import record_audit
from app.services.lifecycle import apply_alert_resolution
from app.orchestration.state import lock_key

logger = logging.getLogger(__name__)
ACTIVE_STATUSES = (
    IncidentStatus.open,
    IncidentStatus.acknowledged,
    IncidentStatus.investigating,
    IncidentStatus.mitigation_in_progress,
    IncidentStatus.escalated,
)


@dataclass(frozen=True)
class NormalizedAlert:
    alert_name: str
    service_name: str
    environment: str
    severity: IncidentSeverity
    category: str
    summary: str
    description: str
    fingerprint: str
    status: AlertStatus
    starts_at: datetime
    ends_at: datetime | None


def ensure_booking_service(db: Session, environment: str) -> ServiceRecord:
    service = db.scalar(select(ServiceRecord).where(ServiceRecord.name == "booking-service"))
    if service is not None:
        return service
    service = ServiceRecord(
        name="booking-service",
        environment=environment[:50],
        owner_team="travel-platform-sre",
        business_criticality=BusinessCriticality.mission_critical,
        enabled=True,
    )
    db.add(service)
    db.flush()
    return service


def process_webhook(
    db: Session, batch: AlertmanagerWebhook, settings: Settings
) -> list[dict[str, object]]:
    started_at = perf_counter()
    results: list[dict[str, object]] = []
    try:
        for alert in batch.alerts:
            normalized = _normalize(batch, alert, settings)
            ALERTS_RECEIVED.labels(
                alert_name=metric_alert_name(normalized.alert_name),
                status=normalized.status.value,
                severity=normalized.severity.value,
            ).inc()
            if normalized.status == AlertStatus.firing:
                results.append(_process_firing(db, batch, alert, normalized, settings))
            else:
                results.append(_process_resolved(db, batch, alert, normalized))
        db.commit()
        return results
    except Exception:
        db.rollback()
        raise
    finally:
        PROCESSING_DURATION.labels(operation="webhook_batch").observe(
            perf_counter() - started_at
        )


def _normalize(
    batch: AlertmanagerWebhook, alert: AlertmanagerAlert, settings: Settings
) -> NormalizedAlert:
    labels = {**batch.common_labels, **alert.labels}
    annotations = {**batch.common_annotations, **alert.annotations}
    alert_name = labels["alertname"][:150]
    service_name = labels.get("service", "booking-service")[:100]
    environment = labels.get("environment", settings.incident_environment)[:50]
    severity = classify_severity(
        alert_name, labels.get("severity"), settings.incident_default_severity
    )
    category = labels.get("category") or classify_category(alert_name)
    if category not in {"availability", "dependency", "database", "errors", "latency", "recovery", "incident"}:
        category = classify_category(alert_name)
    summary = annotations.get("summary") or alert_name
    description = annotations.get("description") or summary
    ends_at = alert.ends_at if alert.ends_at.year > 1 else None
    return NormalizedAlert(
        alert_name=alert_name,
        service_name=service_name,
        environment=environment,
        severity=severity,
        category=category[:50],
        summary=summary[:250],
        description=description[:4000],
        fingerprint=alert.fingerprint,
        status=AlertStatus(alert.status),
        starts_at=alert.starts_at,
        ends_at=ends_at,
    )


def _service_for(db: Session, normalized: NormalizedAlert) -> ServiceRecord:
    service = db.scalar(
        select(ServiceRecord).where(ServiceRecord.name == normalized.service_name)
    )
    if service is not None:
        return service
    service = ServiceRecord(
        name=normalized.service_name,
        environment=normalized.environment,
        owner_team="unassigned",
        business_criticality=BusinessCriticality.high,
        enabled=True,
    )
    db.add(service)
    db.flush()
    return service


def _active_incident(
    db: Session,
    normalized: NormalizedAlert,
    service_id: int,
) -> Incident | None:
    statement = (
        select(Incident)
        .where(
            Incident.alert_fingerprint == normalized.fingerprint,
            Incident.alert_name == normalized.alert_name,
            Incident.service_id == service_id,
            Incident.environment == normalized.environment,
            Incident.source == "alertmanager",
            Incident.status.in_(ACTIVE_STATUSES),
        )
        .order_by(Incident.created_at.asc(), Incident.id.asc())
        .with_for_update()
    )
    return db.scalar(statement.limit(1))


def _latest_correlated_event_status(
    db: Session, normalized: NormalizedAlert, service_id: int
) -> AlertStatus | None:
    return db.scalar(
        select(AlertEvent.alert_status)
        .join(AlertEvent.incident)
        .where(
            AlertEvent.alert_name == normalized.alert_name,
            AlertEvent.fingerprint == normalized.fingerprint,
            Incident.alert_name == normalized.alert_name,
            Incident.alert_fingerprint == normalized.fingerprint,
            Incident.service_id == service_id,
            Incident.environment == normalized.environment,
            Incident.source == "alertmanager",
        )
        .order_by(AlertEvent.received_at.desc(), AlertEvent.id.desc())
        .limit(1)
    )


def _process_firing(
    db: Session,
    batch: AlertmanagerWebhook,
    alert: AlertmanagerAlert,
    normalized: NormalizedAlert,
    settings: Settings,
) -> dict[str, object]:
    now = datetime.now(UTC)
    service = _service_for(db, normalized)
    incident = _active_incident(db, normalized, service.id)
    if incident is not None:
        incident.occurrence_count += 1
        incident.last_alert_at = now
        incident.title = normalized.summary
        incident.description = normalized.description
        incident.category = normalized.category
        incident.severity = normalized.severity
        _add_alert_event(db, incident, batch, alert, normalized, now)
        record_audit(
            db,
            incident=incident,
            actor_type=ActorType.alertmanager,
            actor="alertmanager",
            action="alert_deduplicated",
            resource_type="incident",
            resource_id=str(incident.id),
            previous_state=incident.status.value,
            new_state=incident.status.value,
            details={
                "correlation_scope": "active_lifecycle",
                "occurrence_count": incident.occurrence_count,
            },
        )
        INCIDENTS_DEDUPLICATED.labels(
            alert_name=metric_alert_name(normalized.alert_name)
        ).inc()
        db.flush()
        logger.info(
            "Alert deduplicated into incident",
            extra={
                "incident_id": incident.id,
                "incident_number": incident.incident_number,
                "alert_name": normalized.alert_name,
                "alert_fingerprint": normalized.fingerprint,
                "action": "alert_deduplicated",
            },
        )
        return {"action": "deduplicated", "incident_id": incident.id}

    incident = Incident(
        incident_number=pending_incident_number(),
        service=service,
        alert_name=normalized.alert_name,
        alert_fingerprint=normalized.fingerprint,
        title=normalized.summary,
        description=normalized.description,
        category=normalized.category,
        severity=normalized.severity,
        status=(
            IncidentStatus.escalated
            if is_recovery_system_alert(normalized.alert_name)
            else IncidentStatus.open
        ),
        source="alertmanager",
        environment=normalized.environment,
        starts_at=normalized.starts_at,
        detected_at=now,
        last_alert_at=now,
        occurrence_count=1,
    )
    db.add(incident)
    db.flush()
    incident.incident_number = f"INC-{now.year}-{incident.id:06d}"
    _add_alert_event(db, incident, batch, alert, normalized, now)
    record_audit(
        db,
        incident=incident,
        actor_type=ActorType.alertmanager,
        actor="alertmanager",
        action="incident_created",
        resource_type="incident",
        resource_id=str(incident.id),
        new_state=incident.status.value,
        details={
            "alert_name": normalized.alert_name,
            "recovery_system_alert": is_recovery_system_alert(normalized.alert_name),
        },
    )
    INCIDENTS_CREATED.labels(
        severity=normalized.severity.value, category=normalized.category
    ).inc()
    if (
        settings.auto_recovery_enabled
        and settings.booking_service_auto_recovery_enabled
        and normalized.alert_name == "BookingServiceDown"
        and normalized.severity == IncidentSeverity.critical
        and normalized.service_name == "booking-service"
        and normalized.category == "availability"
    ):
        orchestration = RecoveryOrchestration(
            incident=incident,
            current_state=OrchestrationState.pending,
            trigger_type=OrchestrationTriggerType.alert,
            retry_count=0,
            max_retries=settings.recovery_max_retries,
            lock_key=lock_key(normalized.service_name, normalized.environment),
            circuit_state=CircuitState.closed,
            escalation_required=False,
        )
        db.add(orchestration)
        db.flush()
        record_audit(
            db,
            incident=incident,
            actor_type=ActorType.system,
            actor="automatic-recovery",
            action="recovery_orchestration_queued",
            resource_type="recovery_orchestration",
            resource_id=str(orchestration.id),
            new_state=OrchestrationState.pending.value,
            details={"durable_before_background_task": True},
        )
    db.flush()
    logger.info(
        "Incident created from alert",
        extra={
            "incident_id": incident.id,
            "incident_number": incident.incident_number,
            "alert_name": normalized.alert_name,
            "alert_fingerprint": normalized.fingerprint,
            "action": "incident_created",
        },
    )
    return {"action": "created", "incident_id": incident.id}


def _process_resolved(
    db: Session,
    batch: AlertmanagerWebhook,
    alert: AlertmanagerAlert,
    normalized: NormalizedAlert,
) -> dict[str, object]:
    service = db.scalar(
        select(ServiceRecord).where(ServiceRecord.name == normalized.service_name)
    )
    if service is None:
        return {"action": "no_op", "incident_id": None}
    if _latest_correlated_event_status(db, normalized, service.id) == AlertStatus.resolved:
        return {"action": "no_op", "incident_id": None}
    incident = _active_incident(db, normalized, service.id)
    if incident is None:
        return {"action": "no_op", "incident_id": None}

    now = datetime.now(UTC)
    incident.last_alert_at = now
    _add_alert_event(db, incident, batch, alert, normalized, now)
    apply_alert_resolution(db, incident)
    db.flush()
    logger.info(
        "Resolved alert applied to incident",
        extra={
            "incident_id": incident.id,
            "incident_number": incident.incident_number,
            "alert_name": normalized.alert_name,
            "alert_fingerprint": normalized.fingerprint,
            "action": "alert_resolved_incident",
            "new_state": incident.status.value,
        },
    )
    return {"action": "resolved", "incident_id": incident.id}


def _add_alert_event(
    db: Session,
    incident: Incident,
    batch: AlertmanagerWebhook,
    alert: AlertmanagerAlert,
    normalized: NormalizedAlert,
    received_at: datetime,
) -> None:
    db.add(
        AlertEvent(
            incident=incident,
            alert_name=normalized.alert_name,
            fingerprint=normalized.fingerprint,
            alert_status=normalized.status,
            severity=normalized.severity,
            category=normalized.category,
            source="alertmanager",
            service_name=normalized.service_name,
            summary=normalized.summary,
            description=normalized.description,
            starts_at=normalized.starts_at,
            ends_at=normalized.ends_at,
            received_at=received_at,
            payload_json=batch.safe_payload_for(alert),
        )
    )
