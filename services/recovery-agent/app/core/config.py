from functools import lru_cache

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    recovery_agent_service_name: str = "recovery-agent"
    recovery_agent_version: str = "0.4.0"
    recovery_agent_environment: str = "development"
    recovery_agent_token: SecretStr
    recovery_agent_compose_project: str = "cloudops-sentinel"
    recovery_agent_max_log_lines: int = Field(default=50, ge=1, le=50)
    recovery_agent_docker_timeout_seconds: int = Field(default=15, ge=5, le=30)
    recovery_agent_docker_api_version: str = Field(default="1.41", pattern=r"^1\.\d{2}$")
    recovery_agent_restart_timeout_seconds: int = Field(default=10, ge=1, le=15)
    log_level: str = "INFO"


@lru_cache
def get_settings() -> Settings:
    return Settings()
