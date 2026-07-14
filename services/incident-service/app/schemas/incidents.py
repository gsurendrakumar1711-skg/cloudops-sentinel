from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ActorNoteRequest(BaseModel):
    actor: str = Field(min_length=1, max_length=100)
    note: str | None = Field(default=None, max_length=1000)


class ResolveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    actor: str = Field(min_length=1, max_length=100)
    resolution_summary: str = Field(min_length=3, max_length=1000)


class EscalateRequest(BaseModel):
    actor: str = Field(min_length=1, max_length=100)
    reason: str = Field(min_length=3, max_length=1000)


class CommentRequest(BaseModel):
    author: str = Field(min_length=1, max_length=100)
    comment: str = Field(min_length=1, max_length=2000)

    @field_validator("comment")
    @classmethod
    def reject_executable_html(cls, value: str) -> str:
        lowered = value.lower()
        if "<script" in lowered or "javascript:" in lowered:
            raise ValueError("executable HTML is not allowed")
        return value


class IncidentFilters(BaseModel):
    created_from: datetime | None = None
    created_to: datetime | None = None
