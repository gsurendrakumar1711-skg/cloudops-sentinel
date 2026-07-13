from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "CloudOps Sentinel Booking Service"
    database_url: str
    log_level: str = "INFO"
    service_name: str = "booking-service"
    service_version: str = "0.2.0"
    environment: str = "development"
    simulation_enabled: bool = True


@lru_cache
def get_settings() -> Settings:
    return Settings()
