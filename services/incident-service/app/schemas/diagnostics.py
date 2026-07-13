from pydantic import BaseModel, Field

from app.models.enums import DiagnosticLevel


class DiagnosticRequest(BaseModel):
    level: DiagnosticLevel
    actor: str = Field(min_length=1, max_length=100)
