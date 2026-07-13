from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    incident_service_name: str = "incident-service"
    incident_service_version: str = "0.5.0"
    incident_environment: str = "development"
    incident_database_url: str
    alert_webhook_token: SecretStr
    incident_dedup_window_seconds: int = 300
    incident_auto_resolve_enabled: bool = True
    incident_default_severity: Literal["critical", "high", "warning", "low", "info"] = (
        "warning"
    )
    booking_service_url: str = "http://booking-service:8000"
    prometheus_url: str = "http://prometheus:9090"
    recovery_agent_url: str = "http://recovery-agent:8200"
    recovery_agent_token: SecretStr
    diagnostic_http_timeout_seconds: float = Field(default=2.0, ge=0.2, le=10.0)
    diagnostic_tcp_timeout_seconds: float = Field(default=1.0, ge=0.1, le=5.0)
    recovery_verification_delay_seconds: float = Field(default=5.0, ge=0.0, le=15.0)
    auto_recovery_enabled: bool = False
    booking_service_auto_recovery_enabled: bool = False
    recovery_allow_medium_confidence: bool = False
    recovery_lock_ttl_seconds: int = Field(default=60, ge=5, le=600)
    recovery_lock_wait_seconds: float = Field(default=2.0, ge=0.0, le=10.0)
    recovery_cooldown_seconds: int = Field(default=60, ge=1, le=3600)
    recovery_max_retries: int = Field(default=3, ge=0, le=5)
    recovery_retry_backoff_seconds: int = Field(default=30, ge=1, le=3600)
    recovery_circuit_failure_threshold: int = Field(default=3, ge=1, le=10)
    recovery_circuit_reset_seconds: int = Field(default=300, ge=5, le=86400)
    recovery_orchestration_timeout_seconds: int = Field(default=600, ge=30, le=86400)
    notification_webhook_url: str | None = None
    notifications_enabled: bool = True
    notification_webhook_timeout_seconds: float = Field(default=2.0, ge=0.2, le=10.0)
    notification_webhook_max_attempts: int = Field(default=1, ge=1, le=3)
    notification_email_recipient: str = Field(default="travel-sre-local", max_length=250)
    synthetic_booking_verification_enabled: bool = False
    booking_simulation_enabled: bool = True
    log_level: str = "INFO"


@lru_cache
def get_settings() -> Settings:
    return Settings()
