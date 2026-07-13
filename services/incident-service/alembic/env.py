from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool, text

from app.core.config import get_settings
from app.db.base import Base, INCIDENT_SCHEMA
from app.models import (  # noqa: F401
    AlertEvent,
    AuditLog,
    DiagnosticCheck,
    DiagnosticRun,
    Incident,
    IncidentComment,
    Notification,
    RecoveryOrchestration,
    RecoveryAttempt,
    RecoveryPolicy,
    ReliabilityMeasurement,
    ServiceRecoveryState,
    ServiceRecord,
)

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

config.set_main_option("sqlalchemy.url", get_settings().incident_database_url)
target_metadata = Base.metadata


def include_name(
    name: str | None, type_: str, parent_names: dict[str, str | None]
) -> bool:
    """Keep autogenerate checks inside the incident-service-owned schema."""
    if type_ == "schema":
        return name == INCIDENT_SCHEMA
    if type_ == "table":
        return parent_names.get("schema_name") == INCIDENT_SCHEMA
    return True


def run_migrations_offline() -> None:
    context.configure(
        url=config.get_main_option("sqlalchemy.url"),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        include_schemas=True,
        version_table_schema=INCIDENT_SCHEMA,
        compare_type=True,
        include_name=include_name,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        if connection.dialect.name == "postgresql":
            connection.execute(text(f"CREATE SCHEMA IF NOT EXISTS {INCIDENT_SCHEMA}"))
            connection.commit()
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            include_schemas=True,
            version_table_schema=INCIDENT_SCHEMA,
            compare_type=True,
            include_name=include_name,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
