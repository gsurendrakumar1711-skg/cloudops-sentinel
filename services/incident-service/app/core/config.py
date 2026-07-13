from functools import lru_cache
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    incident_service_name: str = "incident-service"
    incident_service_version: str = "0.3.0"
    incident_environment: str = "development"
    incident_database_url: str
    alert_webhook_token: SecretStr
    incident_dedup_window_seconds: int = 300
    incident_auto_resolve_enabled: bool = True
    incident_default_severity: Literal["critical", "high", "warning", "low", "info"] = (
        "warning"
    )
    log_level: str = "INFO"


@lru_cache
def get_settings() -> Settings:
    return Settings()
