"""Add persistent recovery orchestration and reliability controls.

Revision ID: 20260713_0003
Revises: 20260713_0002
Create Date: 2026-07-13
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20260713_0003"
down_revision: str | None = "20260713_0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCHEMA = "incident_management"


def _enum(name: str, *values: str) -> sa.Enum:
    return sa.Enum(*values, name=name, native_enum=False, create_constraint=True)


def upgrade() -> None:
    op.create_table(
        "recovery_orchestrations",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("incident_id", sa.Integer(), nullable=False),
        sa.Column("diagnostic_run_id", sa.Integer(), nullable=True),
        sa.Column("policy_id", sa.Integer(), nullable=True),
        sa.Column(
            "current_state",
            _enum(
                "orchestrationstate",
                "pending",
                "evaluating",
                "blocked",
                "eligible",
                "waiting_for_lock",
                "executing",
                "verifying",
                "succeeded",
                "failed",
                "escalated",
                "cancelled",
            ),
            nullable=False,
        ),
        sa.Column(
            "trigger_type",
            _enum("orchestrationtriggertype", "manual", "alert", "system"),
            nullable=False,
        ),
        sa.Column("eligibility_result", sa.Boolean(), nullable=True),
        sa.Column("eligibility_reason", sa.String(length=100), nullable=True),
        sa.Column("retry_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("max_retries", sa.Integer(), server_default="3", nullable=False),
        sa.Column("next_retry_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cooldown_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("lock_key", sa.String(length=200), nullable=True),
        sa.Column(
            "circuit_state",
            _enum("orchestrationcircuitstate", "closed", "open", "half_open"),
            server_default="closed",
            nullable=False,
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_attempt_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("escalation_required", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("escalation_reason", sa.String(length=1000), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("retry_count >= 0", name="ck_orchestration_retry_count"),
        sa.CheckConstraint("max_retries >= 0 AND max_retries <= 10", name="ck_orchestration_max_retries"),
        sa.ForeignKeyConstraint(["incident_id"], [f"{SCHEMA}.incidents.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["diagnostic_run_id"], [f"{SCHEMA}.diagnostic_runs.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["policy_id"], [f"{SCHEMA}.recovery_policies.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_recovery_orchestrations_incident",
        "recovery_orchestrations",
        ["incident_id", "created_at"],
        schema=SCHEMA,
    )
    op.create_index(
        "ix_recovery_orchestrations_retry",
        "recovery_orchestrations",
        ["current_state", "next_retry_at"],
        schema=SCHEMA,
    )

    op.create_table(
        "service_recovery_state",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("service_name", sa.String(length=100), nullable=False),
        sa.Column("environment", sa.String(length=50), nullable=False),
        sa.Column("consecutive_failures", sa.Integer(), server_default="0", nullable=False),
        sa.Column("successful_recoveries", sa.Integer(), server_default="0", nullable=False),
        sa.Column("failed_recoveries", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "circuit_state",
            _enum("servicerecoverycircuitstate", "closed", "open", "half_open"),
            server_default="closed",
            nullable=False,
        ),
        sa.Column("circuit_opened_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("circuit_reset_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cooldown_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("maintenance_mode", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("maintenance_reason", sa.String(length=1000), nullable=True),
        sa.Column("maintenance_started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("maintenance_ends_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("lock_owner", sa.String(length=128), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("consecutive_failures >= 0", name="ck_service_consecutive_failures"),
        sa.CheckConstraint("successful_recoveries >= 0", name="ck_service_successful_recoveries"),
        sa.CheckConstraint("failed_recoveries >= 0", name="ck_service_failed_recoveries"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("service_name", "environment", name="uq_service_recovery_state"),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_service_recovery_state_service",
        "service_recovery_state",
        ["service_name", "environment"],
        unique=True,
        schema=SCHEMA,
    )

    op.create_table(
        "notifications",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("incident_id", sa.Integer(), nullable=False),
        sa.Column("recovery_orchestration_id", sa.Integer(), nullable=True),
        sa.Column("channel", _enum("notificationchannel", "log", "webhook", "email_stub"), nullable=False),
        sa.Column("event_type", sa.String(length=50), nullable=False),
        sa.Column("recipient", sa.String(length=250), nullable=False),
        sa.Column("subject", sa.String(length=250), nullable=False),
        sa.Column("message", sa.String(length=2000), nullable=False),
        sa.Column(
            "delivery_status",
            _enum("notificationdeliverystatus", "pending", "sent", "failed", "skipped"),
            nullable=False,
        ),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("failure_reason", sa.String(length=500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("attempts >= 0 AND attempts <= 10", name="ck_notification_attempts"),
        sa.ForeignKeyConstraint(["incident_id"], [f"{SCHEMA}.incidents.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["recovery_orchestration_id"],
            [f"{SCHEMA}.recovery_orchestrations.id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        schema=SCHEMA,
    )
    op.create_index("ix_notifications_incident", "notifications", ["incident_id", "created_at"], schema=SCHEMA)
    op.create_index(
        "ix_notifications_filters",
        "notifications",
        ["channel", "event_type", "delivery_status"],
        schema=SCHEMA,
    )

    op.create_table(
        "reliability_measurements",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("incident_id", sa.Integer(), nullable=False),
        sa.Column("detected_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("recovery_started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("recovered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("mttd_seconds", sa.Float(), nullable=True),
        sa.Column("mtta_seconds", sa.Float(), nullable=True),
        sa.Column("mttr_seconds", sa.Float(), nullable=True),
        sa.Column("total_recovery_duration_seconds", sa.Float(), nullable=True),
        sa.Column("recovery_attempt_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("recovery_success", sa.Boolean(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("recovery_attempt_count >= 0", name="ck_reliability_attempt_count"),
        sa.ForeignKeyConstraint(["incident_id"], [f"{SCHEMA}.incidents.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("incident_id", name="uq_reliability_incident"),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_reliability_measurements_incident",
        "reliability_measurements",
        ["incident_id"],
        unique=True,
        schema=SCHEMA,
    )

    op.add_column(
        "recovery_attempts",
        sa.Column("orchestration_id", sa.Integer(), nullable=True),
        schema=SCHEMA,
    )
    op.create_foreign_key(
        "fk_recovery_attempts_orchestration_id",
        "recovery_attempts",
        "recovery_orchestrations",
        ["orchestration_id"],
        ["id"],
        source_schema=SCHEMA,
        referent_schema=SCHEMA,
        ondelete="RESTRICT",
    )
    op.create_index(
        "ix_recovery_attempts_orchestration_id",
        "recovery_attempts",
        ["orchestration_id"],
        schema=SCHEMA,
    )


def downgrade() -> None:
    op.drop_index("ix_recovery_attempts_orchestration_id", table_name="recovery_attempts", schema=SCHEMA)
    op.drop_constraint(
        "fk_recovery_attempts_orchestration_id",
        "recovery_attempts",
        schema=SCHEMA,
        type_="foreignkey",
    )
    op.drop_column("recovery_attempts", "orchestration_id", schema=SCHEMA)
    op.drop_index("ix_reliability_measurements_incident", table_name="reliability_measurements", schema=SCHEMA)
    op.drop_table("reliability_measurements", schema=SCHEMA)
    op.drop_index("ix_notifications_filters", table_name="notifications", schema=SCHEMA)
    op.drop_index("ix_notifications_incident", table_name="notifications", schema=SCHEMA)
    op.drop_table("notifications", schema=SCHEMA)
    op.drop_index("ix_service_recovery_state_service", table_name="service_recovery_state", schema=SCHEMA)
    op.drop_table("service_recovery_state", schema=SCHEMA)
    op.drop_index("ix_recovery_orchestrations_retry", table_name="recovery_orchestrations", schema=SCHEMA)
    op.drop_index("ix_recovery_orchestrations_incident", table_name="recovery_orchestrations", schema=SCHEMA)
    op.drop_table("recovery_orchestrations", schema=SCHEMA)
