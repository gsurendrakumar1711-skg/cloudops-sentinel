from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models.entities import Incident
from app.models.enums import (
    DiagnosticCheckCategory,
    DiagnosticCheckStatus,
    DiagnosticConfidence,
)


@dataclass(slots=True)
class CheckContext:
    db: Session
    incident: Incident
    settings: Settings


@dataclass(slots=True)
class CheckResult:
    name: str
    category: DiagnosticCheckCategory
    status: DiagnosticCheckStatus
    summary: str
    details: dict[str, Any] = field(default_factory=dict)


DiagnosticCheckFunction = Callable[[CheckContext], CheckResult]


@dataclass(frozen=True, slots=True)
class Classification:
    probable_cause: str
    confidence: DiagnosticConfidence
    summary: str
    recommendations: list[dict[str, str]]
