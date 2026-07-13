from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator


class OrchestrateRequest(BaseModel):
    actor: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9 ._@:-]+$")
    trigger_type: Literal["manual"] = "manual"


class RetryProcessRequest(BaseModel):
    actor: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9 ._@:-]+$")


class CircuitResetRequest(BaseModel):
    actor: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9 ._@:-]+$")
    reason: str = Field(min_length=3, max_length=1000)


class MaintenanceRequest(BaseModel):
    enabled: bool
    actor: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9 ._@:-]+$")
    reason: str = Field(min_length=3, max_length=1000)
    ends_at: datetime | None = None

    @field_validator("ends_at")
    @classmethod
    def require_timezone(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.tzinfo is None:
            raise ValueError("ends_at must include a timezone")
        return value

    @model_validator(mode="after")
    def validate_window(self) -> "MaintenanceRequest":
        if self.enabled and self.ends_at is not None and self.ends_at <= datetime.now(UTC):
            raise ValueError("ends_at must be in the future when maintenance is enabled")
        return self

