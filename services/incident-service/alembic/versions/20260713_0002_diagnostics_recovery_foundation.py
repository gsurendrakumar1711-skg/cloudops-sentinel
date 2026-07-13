"""Add deterministic diagnostics and manual recovery-policy foundation.

Revision ID: 20260713_0002
Revises: 20260713_0001
Create Date: 2026-07-13
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20260713_0002"
down_revision: str | None = "20260713_0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCHEMA = "incident_management"


def _enum(name: str, *values: str) -> sa.Enum:
    return sa.Enum(*values, name=name, native_enum=False, create_constraint=True)


def upgrade() -> None:
    op.create_table(
        "diagnostic_runs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("incident_id", sa.Integer(), nullable=False),
        sa.Column("diagnostic_level", _enum("diagnosticlevel", "l1", "l2", "combined"), nullable=False),
        sa.Column("trigger_type", _enum("diagnostictriggertype", "manual", "api", "system"), nullable=False),
        sa.Column(
            "status",
            _enum("diagnosticrunstatus", "pending", "running", "completed", "failed", "partial"),
            nullable=False,
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("probable_cause", sa.String(length=100), nullable=True),
        sa.Column(
            "confidence",
            _enum("diagnosticconfidence", "low", "medium", "high"),
            nullable=True,
        ),
        sa.Column("summary", sa.String(length=1000), nullable=True),
        sa.Column(
            "evidence_json",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "recommendations_json",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["incident_id"], [f"{SCHEMA}.incidents.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_diagnostic_runs_incident_created",
        "diagnostic_runs",
        ["incident_id", "created_at"],
        schema=SCHEMA,
    )
    op.create_index(
        "ix_diagnostic_runs_probable_cause",
        "diagnostic_runs",
        ["probable_cause"],
        schema=SCHEMA,
    )

    op.create_table(
        "diagnostic_checks",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("diagnostic_run_id", sa.Integer(), nullable=False),
        sa.Column("check_name", sa.String(length=100), nullable=False),
        sa.Column(
            "check_category",
            _enum(
                "diagnosticcheckcategory",
                "application",
                "container",
                "network",
                "database",
                "resource",
                "dependency",
                "configuration",
                "business",
            ),
            nullable=False,
        ),
        sa.Column(
            "status",
            _enum("diagnosticcheckstatus", "passed", "failed", "warning", "skipped", "error"),
            nullable=False,
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("summary", sa.String(length=1000), nullable=False),
        sa.Column(
            "details_json",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["diagnostic_run_id"], [f"{SCHEMA}.diagnostic_runs.id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id"),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_diagnostic_checks_diagnostic_run_id",
        "diagnostic_checks",
        ["diagnostic_run_id"],
        schema=SCHEMA,
    )

    op.create_table(
        "recovery_policies",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("description", sa.String(length=1000), nullable=False),
        sa.Column("incident_category", sa.String(length=50), nullable=False),
        sa.Column("probable_cause", sa.String(length=100), nullable=False),
        sa.Column(
            "action_type",
            _enum(
                "recoveryactiontype",
                "restart_booking_service",
                "verify_only",
                "no_action",
                "escalate",
                "collect_evidence",
            ),
            nullable=False,
        ),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("risk_level", _enum("risklevel", "low", "medium", "high"), nullable=False),
        sa.Column("requires_manual_approval", sa.Boolean(), nullable=False),
        sa.Column("verification_profile", sa.String(length=100), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name"),
        schema=SCHEMA,
    )
    op.create_index("ix_recovery_policies_name", "recovery_policies", ["name"], unique=True, schema=SCHEMA)
    op.create_index(
        "ix_recovery_policies_incident_category",
        "recovery_policies",
        ["incident_category"],
        schema=SCHEMA,
    )
    op.create_index(
        "ix_recovery_policies_probable_cause",
        "recovery_policies",
        ["probable_cause"],
        schema=SCHEMA,
    )

    op.add_column("recovery_attempts", sa.Column("policy_id", sa.Integer(), nullable=True), schema=SCHEMA)
    op.add_column("recovery_attempts", sa.Column("diagnostic_run_id", sa.Integer(), nullable=True), schema=SCHEMA)
    op.add_column(
        "recovery_attempts",
        sa.Column(
            "action_type",
            _enum(
                "recovery_attempt_action_type",
                "restart_booking_service",
                "verify_only",
                "no_action",
                "escalate",
                "collect_evidence",
            ),
            nullable=True,
        ),
        schema=SCHEMA,
    )
    op.add_column("recovery_attempts", sa.Column("requested_by", sa.String(length=100), nullable=True), schema=SCHEMA)
    op.add_column("recovery_attempts", sa.Column("approved_by", sa.String(length=100), nullable=True), schema=SCHEMA)
    for column_name in ("precheck_result", "execution_result", "postcheck_result"):
        op.add_column(
            "recovery_attempts",
            sa.Column(
                column_name,
                postgresql.JSONB(astext_type=sa.Text()),
                server_default=sa.text("'{}'::jsonb"),
                nullable=False,
            ),
            schema=SCHEMA,
        )
    op.add_column("recovery_attempts", sa.Column("failure_reason", sa.String(length=1000), nullable=True), schema=SCHEMA)
    op.add_column("recovery_attempts", sa.Column("request_id", sa.String(length=128), nullable=True), schema=SCHEMA)
    op.add_column("recovery_attempts", sa.Column("idempotency_key", sa.String(length=128), nullable=True), schema=SCHEMA)
    op.create_foreign_key(
        "fk_recovery_attempts_policy_id",
        "recovery_attempts",
        "recovery_policies",
        ["policy_id"],
        ["id"],
        source_schema=SCHEMA,
        referent_schema=SCHEMA,
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_recovery_attempts_diagnostic_run_id",
        "recovery_attempts",
        "diagnostic_runs",
        ["diagnostic_run_id"],
        ["id"],
        source_schema=SCHEMA,
        referent_schema=SCHEMA,
        ondelete="RESTRICT",
    )
    op.create_index("ix_recovery_attempts_policy_id", "recovery_attempts", ["policy_id"], schema=SCHEMA)
    op.create_index(
        "ix_recovery_attempts_diagnostic_run_id",
        "recovery_attempts",
        ["diagnostic_run_id"],
        schema=SCHEMA,
    )
    op.create_unique_constraint(
        "uq_recovery_idempotency_key",
        "recovery_attempts",
        ["idempotency_key"],
        schema=SCHEMA,
    )

    policies = sa.table(
        "recovery_policies",
        sa.column("name", sa.String),
        sa.column("description", sa.String),
        sa.column("incident_category", sa.String),
        sa.column("probable_cause", sa.String),
        sa.column("action_type", sa.String),
        sa.column("enabled", sa.Boolean),
        sa.column("risk_level", sa.String),
        sa.column("requires_manual_approval", sa.Boolean),
        sa.column("verification_profile", sa.String),
        schema=SCHEMA,
    )
    op.bulk_insert(
        policies,
        [
            {
                "name": "booking-service-unavailable-restart",
                "description": "One manually approved local restart after container-unavailable evidence.",
                "incident_category": "availability",
                "probable_cause": "booking_service_unavailable",
                "action_type": "restart_booking_service",
                "enabled": True,
                "risk_level": "low",
                "requires_manual_approval": True,
                "verification_profile": "booking_service_standard",
            },
            {
                "name": "database-dependency-escalation",
                "description": "Do not restart booking-service for database failure; escalate the dependency.",
                "incident_category": "dependency",
                "probable_cause": "database_dependency_failure",
                "action_type": "no_action",
                "enabled": True,
                "risk_level": "high",
                "requires_manual_approval": False,
                "verification_profile": "database_dependency",
            },
            {
                "name": "legitimate-high-load-evidence",
                "description": "Collect bounded evidence and recommend scaling; do not restart healthy traffic.",
                "incident_category": "latency",
                "probable_cause": "legitimate_high_load",
                "action_type": "collect_evidence",
                "enabled": True,
                "risk_level": "medium",
                "requires_manual_approval": False,
                "verification_profile": "booking_service_standard",
            },
            {
                "name": "high-latency-evidence",
                "description": "Collect dependency and resource evidence for latency investigation.",
                "incident_category": "latency",
                "probable_cause": "resource_pressure_or_load",
                "action_type": "collect_evidence",
                "enabled": True,
                "risk_level": "medium",
                "requires_manual_approval": False,
                "verification_profile": "booking_service_standard",
            },
            {
                "name": "repeated-application-failure-escalate",
                "description": "Escalate repeated failure; Sprint 4 never loops restarts.",
                "incident_category": "any",
                "probable_cause": "repeated_application_failure",
                "action_type": "escalate",
                "enabled": True,
                "risk_level": "high",
                "requires_manual_approval": False,
                "verification_profile": "booking_service_standard",
            },
        ],
    )


def downgrade() -> None:
    op.drop_constraint("uq_recovery_idempotency_key", "recovery_attempts", schema=SCHEMA, type_="unique")
    op.drop_index("ix_recovery_attempts_diagnostic_run_id", table_name="recovery_attempts", schema=SCHEMA)
    op.drop_index("ix_recovery_attempts_policy_id", table_name="recovery_attempts", schema=SCHEMA)
    op.drop_constraint(
        "fk_recovery_attempts_diagnostic_run_id", "recovery_attempts", schema=SCHEMA, type_="foreignkey"
    )
    op.drop_constraint(
        "fk_recovery_attempts_policy_id", "recovery_attempts", schema=SCHEMA, type_="foreignkey"
    )
    for column_name in (
        "idempotency_key",
        "request_id",
        "failure_reason",
        "postcheck_result",
        "execution_result",
        "precheck_result",
        "approved_by",
        "requested_by",
        "action_type",
        "diagnostic_run_id",
        "policy_id",
    ):
        op.drop_column("recovery_attempts", column_name, schema=SCHEMA)

    op.drop_index("ix_recovery_policies_probable_cause", table_name="recovery_policies", schema=SCHEMA)
    op.drop_index("ix_recovery_policies_incident_category", table_name="recovery_policies", schema=SCHEMA)
    op.drop_index("ix_recovery_policies_name", table_name="recovery_policies", schema=SCHEMA)
    op.drop_table("recovery_policies", schema=SCHEMA)
    op.drop_index("ix_diagnostic_checks_diagnostic_run_id", table_name="diagnostic_checks", schema=SCHEMA)
    op.drop_table("diagnostic_checks", schema=SCHEMA)
    op.drop_index("ix_diagnostic_runs_probable_cause", table_name="diagnostic_runs", schema=SCHEMA)
    op.drop_index("ix_diagnostic_runs_incident_created", table_name="diagnostic_runs", schema=SCHEMA)
    op.drop_table("diagnostic_runs", schema=SCHEMA)
