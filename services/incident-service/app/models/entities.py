from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, INCIDENT_SCHEMA
from app.models.enums import (
    ActorType,
    AlertStatus,
    BusinessCriticality,
    CircuitState,
    DiagnosticCheckCategory,
    DiagnosticCheckStatus,
    DiagnosticConfidence,
    DiagnosticLevel,
    DiagnosticRunStatus,
    DiagnosticTriggerType,
    IncidentSeverity,
    IncidentStatus,
    NotificationChannel,
    NotificationDeliveryStatus,
    OrchestrationState,
    OrchestrationTriggerType,
    RecoveryActionType,
    RecoveryStatus,
    RiskLevel,
)


def utc_now() -> datetime:
    return datetime.now(UTC)


JSON_DOCUMENT = JSON().with_variant(JSONB, "postgresql")


class ServiceRecord(Base):
    __tablename__ = "services"
    __table_args__ = (
        UniqueConstraint("name"),
        Index("ix_services_name", "name", unique=True),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    environment: Mapped[str] = mapped_column(String(50), nullable=False)
    owner_team: Mapped[str] = mapped_column(String(100), nullable=False)
    business_criticality: Mapped[BusinessCriticality] = mapped_column(
        Enum(BusinessCriticality, native_enum=False, create_constraint=True), nullable=False
    )
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        server_default=func.now(),
        onupdate=utc_now,
        nullable=False,
    )

    incidents: Mapped[list["Incident"]] = relationship(back_populates="service")


class Incident(Base):
    __tablename__ = "incidents"
    __table_args__ = (
        UniqueConstraint("incident_number"),
        Index("ix_incidents_incident_number", "incident_number", unique=True),
        Index("ix_incidents_alert_fingerprint", "alert_fingerprint"),
        Index(
            "ix_incidents_correlation",
            "alert_fingerprint",
            "service_id",
            "environment",
            "status",
            "last_alert_at",
        ),
        Index(
            "ix_incidents_active_alert_correlation",
            "alert_fingerprint",
            "alert_name",
            "service_id",
            "environment",
            "source",
            "status",
            "created_at",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    incident_number: Mapped[str] = mapped_column(String(32), nullable=False)
    service_id: Mapped[int] = mapped_column(
        ForeignKey(f"{INCIDENT_SCHEMA}.services.id", ondelete="RESTRICT"), nullable=False
    )
    alert_name: Mapped[str] = mapped_column(String(150), nullable=False)
    alert_fingerprint: Mapped[str] = mapped_column(String(128), nullable=False)
    title: Mapped[str] = mapped_column(String(250), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(String(50), nullable=False)
    severity: Mapped[IncidentSeverity] = mapped_column(
        Enum(IncidentSeverity, native_enum=False, create_constraint=True), nullable=False
    )
    status: Mapped[IncidentStatus] = mapped_column(
        Enum(IncidentStatus, native_enum=False, create_constraint=True),
        default=IncidentStatus.open,
        nullable=False,
    )
    source: Mapped[str] = mapped_column(String(50), nullable=False)
    environment: Mapped[str] = mapped_column(String(50), nullable=False)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    detected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_alert_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    occurrence_count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    assigned_to: Mapped[str | None] = mapped_column(String(100))
    resolution_summary: Mapped[str | None] = mapped_column(String(1000))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        server_default=func.now(),
        onupdate=utc_now,
        nullable=False,
    )

    service: Mapped[ServiceRecord] = relationship(back_populates="incidents")
    alert_events: Mapped[list["AlertEvent"]] = relationship(
        back_populates="incident", order_by="AlertEvent.received_at"
    )
    audit_logs: Mapped[list["AuditLog"]] = relationship(
        back_populates="incident", order_by="AuditLog.created_at"
    )
    recovery_attempts: Mapped[list["RecoveryAttempt"]] = relationship(
        back_populates="incident", order_by="RecoveryAttempt.created_at"
    )
    recovery_orchestrations: Mapped[list["RecoveryOrchestration"]] = relationship(
        back_populates="incident", order_by="RecoveryOrchestration.created_at"
    )
    notifications: Mapped[list["Notification"]] = relationship(
        back_populates="incident", order_by="Notification.created_at"
    )
    reliability_measurement: Mapped["ReliabilityMeasurement | None"] = relationship(
        back_populates="incident", uselist=False
    )
    diagnostic_runs: Mapped[list["DiagnosticRun"]] = relationship(
        back_populates="incident", order_by="DiagnosticRun.created_at"
    )
    comments: Mapped[list["IncidentComment"]] = relationship(
        back_populates="incident", order_by="IncidentComment.created_at"
    )


class AlertEvent(Base):
    __tablename__ = "alert_events"
    __table_args__ = (
        Index("ix_alert_events_incident_id", "incident_id"),
        Index("ix_alert_events_fingerprint", "fingerprint"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    incident_id: Mapped[int] = mapped_column(
        ForeignKey(f"{INCIDENT_SCHEMA}.incidents.id", ondelete="RESTRICT"),
        nullable=False,
    )
    alert_name: Mapped[str] = mapped_column(String(150), nullable=False)
    fingerprint: Mapped[str] = mapped_column(String(128), nullable=False)
    alert_status: Mapped[AlertStatus] = mapped_column(
        Enum(AlertStatus, native_enum=False, create_constraint=True), nullable=False
    )
    severity: Mapped[IncidentSeverity] = mapped_column(
        Enum(IncidentSeverity, native_enum=False, create_constraint=True), nullable=False
    )
    category: Mapped[str] = mapped_column(String(50), nullable=False)
    source: Mapped[str] = mapped_column(String(50), nullable=False)
    service_name: Mapped[str] = mapped_column(String(100), nullable=False)
    summary: Mapped[str] = mapped_column(String(250), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON_DOCUMENT, nullable=False)

    incident: Mapped[Incident] = relationship(back_populates="alert_events")


class AuditLog(Base):
    __tablename__ = "audit_logs"
    __table_args__ = (
        Index("ix_audit_logs_incident_id", "incident_id"),
        Index("ix_audit_logs_resource", "resource_type", "resource_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    incident_id: Mapped[int | None] = mapped_column(
        ForeignKey(f"{INCIDENT_SCHEMA}.incidents.id", ondelete="RESTRICT")
    )
    actor_type: Mapped[ActorType] = mapped_column(
        Enum(ActorType, native_enum=False, create_constraint=True), nullable=False
    )
    actor: Mapped[str] = mapped_column(String(100), nullable=False)
    action: Mapped[str] = mapped_column(String(100), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(50), nullable=False)
    resource_id: Mapped[str] = mapped_column(String(100), nullable=False)
    previous_state: Mapped[str | None] = mapped_column(String(50))
    new_state: Mapped[str | None] = mapped_column(String(50))
    details_json: Mapped[dict[str, Any]] = mapped_column(JSON_DOCUMENT, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    incident: Mapped[Incident | None] = relationship(back_populates="audit_logs")


class RecoveryAttempt(Base):
    __tablename__ = "recovery_attempts"
    __table_args__ = (
        UniqueConstraint("incident_id", "attempt_number", name="uq_recovery_incident_attempt"),
        UniqueConstraint("idempotency_key", name="uq_recovery_idempotency_key"),
        Index("ix_recovery_attempts_incident_id", "incident_id"),
        Index("ix_recovery_attempts_policy_id", "policy_id"),
        Index("ix_recovery_attempts_diagnostic_run_id", "diagnostic_run_id"),
        Index("ix_recovery_attempts_orchestration_id", "orchestration_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    incident_id: Mapped[int] = mapped_column(
        ForeignKey(f"{INCIDENT_SCHEMA}.incidents.id", ondelete="RESTRICT"),
        nullable=False,
    )
    policy_id: Mapped[int | None] = mapped_column(
        ForeignKey(f"{INCIDENT_SCHEMA}.recovery_policies.id", ondelete="RESTRICT"),
    )
    diagnostic_run_id: Mapped[int | None] = mapped_column(
        ForeignKey(f"{INCIDENT_SCHEMA}.diagnostic_runs.id", ondelete="RESTRICT"),
    )
    orchestration_id: Mapped[int | None] = mapped_column(
        ForeignKey(f"{INCIDENT_SCHEMA}.recovery_orchestrations.id", ondelete="RESTRICT")
    )
    action: Mapped[str] = mapped_column(String(100), nullable=False)
    action_type: Mapped[RecoveryActionType | None] = mapped_column(
        Enum(RecoveryActionType, native_enum=False, create_constraint=True)
    )
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[RecoveryStatus] = mapped_column(
        Enum(RecoveryStatus, native_enum=False, create_constraint=True), nullable=False
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    requested_by: Mapped[str | None] = mapped_column(String(100))
    approved_by: Mapped[str | None] = mapped_column(String(100))
    precheck_result: Mapped[dict[str, Any]] = mapped_column(
        JSON_DOCUMENT, default=dict, nullable=False
    )
    execution_result: Mapped[dict[str, Any]] = mapped_column(
        JSON_DOCUMENT, default=dict, nullable=False
    )
    postcheck_result: Mapped[dict[str, Any]] = mapped_column(
        JSON_DOCUMENT, default=dict, nullable=False
    )
    failure_reason: Mapped[str | None] = mapped_column(String(1000))
    request_id: Mapped[str | None] = mapped_column(String(128))
    idempotency_key: Mapped[str | None] = mapped_column(String(128))
    output_summary: Mapped[str | None] = mapped_column(String(1000))
    verification_result: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    incident: Mapped[Incident] = relationship(back_populates="recovery_attempts")
    policy: Mapped["RecoveryPolicy | None"] = relationship(back_populates="recovery_attempts")
    diagnostic_run: Mapped["DiagnosticRun | None"] = relationship(
        back_populates="recovery_attempts"
    )
    orchestration: Mapped["RecoveryOrchestration | None"] = relationship(
        back_populates="recovery_attempts"
    )


class DiagnosticRun(Base):
    __tablename__ = "diagnostic_runs"
    __table_args__ = (
        Index("ix_diagnostic_runs_incident_created", "incident_id", "created_at"),
        Index("ix_diagnostic_runs_probable_cause", "probable_cause"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    incident_id: Mapped[int] = mapped_column(
        ForeignKey(f"{INCIDENT_SCHEMA}.incidents.id", ondelete="RESTRICT"),
        nullable=False,
    )
    diagnostic_level: Mapped[DiagnosticLevel] = mapped_column(
        Enum(DiagnosticLevel, native_enum=False, create_constraint=True), nullable=False
    )
    trigger_type: Mapped[DiagnosticTriggerType] = mapped_column(
        Enum(DiagnosticTriggerType, native_enum=False, create_constraint=True), nullable=False
    )
    status: Mapped[DiagnosticRunStatus] = mapped_column(
        Enum(DiagnosticRunStatus, native_enum=False, create_constraint=True), nullable=False
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    probable_cause: Mapped[str | None] = mapped_column(String(100))
    confidence: Mapped[DiagnosticConfidence | None] = mapped_column(
        Enum(DiagnosticConfidence, native_enum=False, create_constraint=True)
    )
    summary: Mapped[str | None] = mapped_column(String(1000))
    evidence_json: Mapped[dict[str, Any]] = mapped_column(
        JSON_DOCUMENT, default=dict, nullable=False
    )
    recommendations_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON_DOCUMENT, default=list, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    incident: Mapped[Incident] = relationship(back_populates="diagnostic_runs")
    checks: Mapped[list["DiagnosticCheck"]] = relationship(
        back_populates="diagnostic_run", order_by="DiagnosticCheck.id"
    )
    recovery_attempts: Mapped[list[RecoveryAttempt]] = relationship(
        back_populates="diagnostic_run"
    )
    recovery_orchestrations: Mapped[list["RecoveryOrchestration"]] = relationship(
        back_populates="diagnostic_run"
    )


class DiagnosticCheck(Base):
    __tablename__ = "diagnostic_checks"
    __table_args__ = (
        Index("ix_diagnostic_checks_diagnostic_run_id", "diagnostic_run_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    diagnostic_run_id: Mapped[int] = mapped_column(
        ForeignKey(f"{INCIDENT_SCHEMA}.diagnostic_runs.id", ondelete="RESTRICT"),
        nullable=False,
    )
    check_name: Mapped[str] = mapped_column(String(100), nullable=False)
    check_category: Mapped[DiagnosticCheckCategory] = mapped_column(
        Enum(DiagnosticCheckCategory, native_enum=False, create_constraint=True),
        nullable=False,
    )
    status: Mapped[DiagnosticCheckStatus] = mapped_column(
        Enum(DiagnosticCheckStatus, native_enum=False, create_constraint=True),
        nullable=False,
    )
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    summary: Mapped[str] = mapped_column(String(1000), nullable=False)
    details_json: Mapped[dict[str, Any]] = mapped_column(
        JSON_DOCUMENT, default=dict, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    diagnostic_run: Mapped[DiagnosticRun] = relationship(back_populates="checks")


class RecoveryPolicy(Base):
    __tablename__ = "recovery_policies"
    __table_args__ = (
        UniqueConstraint("name"),
        Index("ix_recovery_policies_name", "name", unique=True),
        Index("ix_recovery_policies_incident_category", "incident_category"),
        Index("ix_recovery_policies_probable_cause", "probable_cause"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str] = mapped_column(String(1000), nullable=False)
    incident_category: Mapped[str] = mapped_column(String(50), nullable=False)
    probable_cause: Mapped[str] = mapped_column(String(100), nullable=False)
    action_type: Mapped[RecoveryActionType] = mapped_column(
        Enum(RecoveryActionType, native_enum=False, create_constraint=True), nullable=False
    )
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    risk_level: Mapped[RiskLevel] = mapped_column(
        Enum(RiskLevel, native_enum=False, create_constraint=True), nullable=False
    )
    requires_manual_approval: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )
    verification_profile: Mapped[str] = mapped_column(String(100), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    recovery_attempts: Mapped[list[RecoveryAttempt]] = relationship(back_populates="policy")
    recovery_orchestrations: Mapped[list["RecoveryOrchestration"]] = relationship(
        back_populates="policy"
    )


class RecoveryOrchestration(Base):
    __tablename__ = "recovery_orchestrations"
    __table_args__ = (
        CheckConstraint("retry_count >= 0", name="ck_orchestration_retry_count"),
        CheckConstraint("max_retries >= 0 AND max_retries <= 10", name="ck_orchestration_max_retries"),
        Index("ix_recovery_orchestrations_incident", "incident_id", "created_at"),
        Index("ix_recovery_orchestrations_retry", "current_state", "next_retry_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    incident_id: Mapped[int] = mapped_column(
        ForeignKey(f"{INCIDENT_SCHEMA}.incidents.id", ondelete="RESTRICT"), nullable=False
    )
    diagnostic_run_id: Mapped[int | None] = mapped_column(
        ForeignKey(f"{INCIDENT_SCHEMA}.diagnostic_runs.id", ondelete="RESTRICT")
    )
    policy_id: Mapped[int | None] = mapped_column(
        ForeignKey(f"{INCIDENT_SCHEMA}.recovery_policies.id", ondelete="RESTRICT")
    )
    current_state: Mapped[OrchestrationState] = mapped_column(
        Enum(OrchestrationState, native_enum=False, create_constraint=True), nullable=False
    )
    trigger_type: Mapped[OrchestrationTriggerType] = mapped_column(
        Enum(OrchestrationTriggerType, native_enum=False, create_constraint=True), nullable=False
    )
    eligibility_result: Mapped[bool | None] = mapped_column(Boolean)
    eligibility_reason: Mapped[str | None] = mapped_column(String(100))
    retry_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_retries: Mapped[int] = mapped_column(Integer, default=3, nullable=False)
    next_retry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cooldown_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lock_key: Mapped[str | None] = mapped_column(String(200))
    circuit_state: Mapped[CircuitState] = mapped_column(
        Enum(CircuitState, native_enum=False, create_constraint=True),
        default=CircuitState.closed,
        nullable=False,
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    escalation_required: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    escalation_reason: Mapped[str | None] = mapped_column(String(1000))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, server_default=func.now(), onupdate=utc_now, nullable=False
    )

    incident: Mapped[Incident] = relationship(back_populates="recovery_orchestrations")
    diagnostic_run: Mapped[DiagnosticRun | None] = relationship(
        back_populates="recovery_orchestrations"
    )
    policy: Mapped[RecoveryPolicy | None] = relationship(
        back_populates="recovery_orchestrations"
    )
    recovery_attempts: Mapped[list[RecoveryAttempt]] = relationship(
        back_populates="orchestration", order_by="RecoveryAttempt.created_at"
    )
    notifications: Mapped[list["Notification"]] = relationship(
        back_populates="recovery_orchestration", order_by="Notification.created_at"
    )


class ServiceRecoveryState(Base):
    __tablename__ = "service_recovery_state"
    __table_args__ = (
        UniqueConstraint("service_name", "environment", name="uq_service_recovery_state"),
        CheckConstraint("consecutive_failures >= 0", name="ck_service_consecutive_failures"),
        CheckConstraint("successful_recoveries >= 0", name="ck_service_successful_recoveries"),
        CheckConstraint("failed_recoveries >= 0", name="ck_service_failed_recoveries"),
        Index("ix_service_recovery_state_service", "service_name", "environment", unique=True),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    service_name: Mapped[str] = mapped_column(String(100), nullable=False)
    environment: Mapped[str] = mapped_column(String(50), nullable=False)
    consecutive_failures: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    successful_recoveries: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    failed_recoveries: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    circuit_state: Mapped[CircuitState] = mapped_column(
        Enum(CircuitState, native_enum=False, create_constraint=True),
        default=CircuitState.closed,
        nullable=False,
    )
    circuit_opened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    circuit_reset_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cooldown_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    maintenance_mode: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    maintenance_reason: Mapped[str | None] = mapped_column(String(1000))
    maintenance_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    maintenance_ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lock_owner: Mapped[str | None] = mapped_column(String(128))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, server_default=func.now(), onupdate=utc_now, nullable=False
    )


class Notification(Base):
    __tablename__ = "notifications"
    __table_args__ = (
        CheckConstraint("attempts >= 0 AND attempts <= 10", name="ck_notification_attempts"),
        Index("ix_notifications_incident", "incident_id", "created_at"),
        Index("ix_notifications_filters", "channel", "event_type", "delivery_status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    incident_id: Mapped[int] = mapped_column(
        ForeignKey(f"{INCIDENT_SCHEMA}.incidents.id", ondelete="RESTRICT"), nullable=False
    )
    recovery_orchestration_id: Mapped[int | None] = mapped_column(
        ForeignKey(f"{INCIDENT_SCHEMA}.recovery_orchestrations.id", ondelete="RESTRICT")
    )
    channel: Mapped[NotificationChannel] = mapped_column(
        Enum(NotificationChannel, native_enum=False, create_constraint=True), nullable=False
    )
    event_type: Mapped[str] = mapped_column(String(50), nullable=False)
    recipient: Mapped[str] = mapped_column(String(250), nullable=False)
    subject: Mapped[str] = mapped_column(String(250), nullable=False)
    message: Mapped[str] = mapped_column(String(2000), nullable=False)
    delivery_status: Mapped[NotificationDeliveryStatus] = mapped_column(
        Enum(NotificationDeliveryStatus, native_enum=False, create_constraint=True), nullable=False
    )
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failure_reason: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, server_default=func.now(), nullable=False
    )

    incident: Mapped[Incident] = relationship(back_populates="notifications")
    recovery_orchestration: Mapped[RecoveryOrchestration | None] = relationship(
        back_populates="notifications"
    )


class ReliabilityMeasurement(Base):
    __tablename__ = "reliability_measurements"
    __table_args__ = (
        UniqueConstraint("incident_id", name="uq_reliability_incident"),
        CheckConstraint("recovery_attempt_count >= 0", name="ck_reliability_attempt_count"),
        Index("ix_reliability_measurements_incident", "incident_id", unique=True),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    incident_id: Mapped[int] = mapped_column(
        ForeignKey(f"{INCIDENT_SCHEMA}.incidents.id", ondelete="RESTRICT"), nullable=False
    )
    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    recovery_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    recovered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    mttd_seconds: Mapped[float | None] = mapped_column(Float)
    mtta_seconds: Mapped[float | None] = mapped_column(Float)
    mttr_seconds: Mapped[float | None] = mapped_column(Float)
    total_recovery_duration_seconds: Mapped[float | None] = mapped_column(Float)
    recovery_attempt_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    recovery_success: Mapped[bool | None] = mapped_column(Boolean)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, server_default=func.now(), onupdate=utc_now, nullable=False
    )

    incident: Mapped[Incident] = relationship(back_populates="reliability_measurement")


class IncidentComment(Base):
    __tablename__ = "incident_comments"
    __table_args__ = (
        CheckConstraint("length(comment) <= 2000", name="ck_comment_length"),
        Index("ix_incident_comments_incident_id", "incident_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    incident_id: Mapped[int] = mapped_column(
        ForeignKey(f"{INCIDENT_SCHEMA}.incidents.id", ondelete="RESTRICT"),
        nullable=False,
    )
    author: Mapped[str] = mapped_column(String(100), nullable=False)
    comment: Mapped[str] = mapped_column(String(2000), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    incident: Mapped[Incident] = relationship(back_populates="comments")


def pending_incident_number() -> str:
    # The row must be flushed before its final sequence-based incident number can
    # be assigned. Keep this collision-resistant placeholder within VARCHAR(32).
    return f"PENDING-{uuid4().hex[:24]}"
