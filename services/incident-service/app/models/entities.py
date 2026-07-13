from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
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
    DiagnosticCheckCategory,
    DiagnosticCheckStatus,
    DiagnosticConfidence,
    DiagnosticLevel,
    DiagnosticRunStatus,
    DiagnosticTriggerType,
    IncidentSeverity,
    IncidentStatus,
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
