from typing import Any

from sqlalchemy import case, select
from sqlalchemy.orm import Session

from app.models.entities import DiagnosticRun, Incident, RecoveryPolicy
from app.models.enums import RecoveryActionType, RiskLevel
from app.observability.metrics import RECOVERY_POLICY_RECOMMENDATIONS

POLICY_DEFINITIONS: tuple[dict[str, Any], ...] = (
    {
        "name": "booking-service-unavailable-restart",
        "description": "One manually approved local restart after container-unavailable evidence.",
        "incident_category": "availability",
        "probable_cause": "booking_service_unavailable",
        "action_type": RecoveryActionType.restart_booking_service,
        "enabled": True,
        "risk_level": RiskLevel.low,
        "requires_manual_approval": True,
        "verification_profile": "booking_service_standard",
    },
    {
        "name": "database-dependency-escalation",
        "description": "Do not restart booking-service for database failure; escalate the dependency.",
        "incident_category": "dependency",
        "probable_cause": "database_dependency_failure",
        "action_type": RecoveryActionType.no_action,
        "enabled": True,
        "risk_level": RiskLevel.high,
        "requires_manual_approval": False,
        "verification_profile": "database_dependency",
    },
    {
        "name": "legitimate-high-load-evidence",
        "description": "Collect bounded evidence and recommend scaling; do not restart healthy traffic.",
        "incident_category": "latency",
        "probable_cause": "legitimate_high_load",
        "action_type": RecoveryActionType.collect_evidence,
        "enabled": True,
        "risk_level": RiskLevel.medium,
        "requires_manual_approval": False,
        "verification_profile": "booking_service_standard",
    },
    {
        "name": "high-latency-evidence",
        "description": "Collect dependency and resource evidence for latency investigation.",
        "incident_category": "latency",
        "probable_cause": "resource_pressure_or_load",
        "action_type": RecoveryActionType.collect_evidence,
        "enabled": True,
        "risk_level": RiskLevel.medium,
        "requires_manual_approval": False,
        "verification_profile": "booking_service_standard",
    },
    {
        "name": "repeated-application-failure-escalate",
        "description": "Escalate repeated failure; Sprint 4 never loops restarts.",
        "incident_category": "any",
        "probable_cause": "repeated_application_failure",
        "action_type": RecoveryActionType.escalate,
        "enabled": True,
        "risk_level": RiskLevel.high,
        "requires_manual_approval": False,
        "verification_profile": "booking_service_standard",
    },
)


def ensure_recovery_policies(db: Session) -> None:
    existing = set(db.scalars(select(RecoveryPolicy.name)).all())
    for definition in POLICY_DEFINITIONS:
        if definition["name"] not in existing:
            db.add(RecoveryPolicy(**definition))
    db.flush()


def recommend_policy(
    db: Session, incident: Incident, diagnostic_run: DiagnosticRun
) -> RecoveryPolicy | None:
    if not diagnostic_run.probable_cause:
        return None
    policy = db.scalar(
        select(RecoveryPolicy)
        .where(
            RecoveryPolicy.enabled.is_(True),
            RecoveryPolicy.probable_cause == diagnostic_run.probable_cause,
            RecoveryPolicy.incident_category.in_((incident.category, "any")),
        )
        .order_by(
            case((RecoveryPolicy.incident_category == incident.category, 0), else_=1),
            RecoveryPolicy.id,
        )
        .limit(1)
    )
    if policy is not None:
        RECOVERY_POLICY_RECOMMENDATIONS.labels(
            action_type=policy.action_type.value, risk_level=policy.risk_level.value
        ).inc()
    return policy
