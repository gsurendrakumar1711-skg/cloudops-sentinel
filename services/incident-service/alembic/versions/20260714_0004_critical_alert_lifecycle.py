"""Add the active alert lifecycle correlation index.

Revision ID: 20260714_0004
Revises: 20260713_0003
Create Date: 2026-07-14
"""

from collections.abc import Sequence

from alembic import op

revision: str = "20260714_0004"
down_revision: str | None = "20260713_0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCHEMA = "incident_management"


def upgrade() -> None:
    op.create_index(
        "ix_incidents_active_alert_correlation",
        "incidents",
        [
            "alert_fingerprint",
            "alert_name",
            "service_id",
            "environment",
            "source",
            "status",
            "created_at",
        ],
        schema=SCHEMA,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_incidents_active_alert_correlation",
        table_name="incidents",
        schema=SCHEMA,
    )
