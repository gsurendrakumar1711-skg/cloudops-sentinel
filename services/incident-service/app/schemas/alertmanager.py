import re
from datetime import datetime
from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

_LABEL_KEY = re.compile(r"^[A-Za-z_][A-Za-z0-9_:.\-]{0,127}$")
_FINGERPRINT = re.compile(r"^[A-Za-z0-9:_\-]{1,128}$")


def _bounded_mapping(value: dict[str, str], value_limit: int) -> dict[str, str]:
    if len(value) > 64:
        raise ValueError("mapping contains too many entries")
    for key, item in value.items():
        if not _LABEL_KEY.fullmatch(key):
            raise ValueError("mapping contains an invalid key")
        if len(item) > value_limit:
            raise ValueError("mapping value exceeds maximum length")
    return value


class AlertmanagerAlert(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    status: Literal["firing", "resolved"]
    labels: dict[str, str]
    annotations: dict[str, str] = Field(default_factory=dict)
    starts_at: datetime = Field(alias="startsAt")
    ends_at: datetime = Field(alias="endsAt")
    generator_url: str = Field(alias="generatorURL", max_length=2048)
    fingerprint: str = Field(min_length=1, max_length=128)

    @field_validator("labels")
    @classmethod
    def validate_labels(cls, value: dict[str, str]) -> dict[str, str]:
        return _bounded_mapping(value, 250)

    @field_validator("annotations")
    @classmethod
    def validate_annotations(cls, value: dict[str, str]) -> dict[str, str]:
        return _bounded_mapping(value, 4000)

    @field_validator("fingerprint")
    @classmethod
    def validate_fingerprint(cls, value: str) -> str:
        if not _FINGERPRINT.fullmatch(value):
            raise ValueError("invalid alert fingerprint")
        return value


class AlertmanagerWebhook(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    version: Literal["4"]
    group_key: str = Field(alias="groupKey", min_length=1, max_length=500)
    truncated_alerts: int = Field(alias="truncatedAlerts", ge=0)
    status: Literal["firing", "resolved"]
    receiver: str = Field(min_length=1, max_length=150)
    group_labels: dict[str, str] = Field(alias="groupLabels")
    common_labels: dict[str, str] = Field(alias="commonLabels")
    common_annotations: dict[str, str] = Field(alias="commonAnnotations")
    external_url: str = Field(alias="externalURL", max_length=2048)
    notification_reason: str | None = Field(default=None, max_length=100)
    alerts: list[AlertmanagerAlert] = Field(min_length=1, max_length=100)

    @field_validator("group_labels", "common_labels")
    @classmethod
    def validate_labels(cls, value: dict[str, str]) -> dict[str, str]:
        return _bounded_mapping(value, 250)

    @field_validator("common_annotations")
    @classmethod
    def validate_annotations(cls, value: dict[str, str]) -> dict[str, str]:
        return _bounded_mapping(value, 4000)

    @model_validator(mode="after")
    def alerts_have_required_labels(self) -> Self:
        for alert in self.alerts:
            labels = {**self.common_labels, **alert.labels}
            if not labels.get("alertname"):
                raise ValueError("each alert requires alertname")
            if len(labels["alertname"]) > 150:
                raise ValueError("alertname exceeds maximum length")
        return self

    def safe_payload_for(self, alert: AlertmanagerAlert) -> dict[str, Any]:
        sensitive_fragments = ("token", "password", "secret", "authorization", "credential", "api_key")

        def safe_map(mapping: dict[str, str]) -> dict[str, str]:
            return {
                key: value
                for key, value in mapping.items()
                if not any(fragment in key.lower() for fragment in sensitive_fragments)
            }

        return {
            "version": self.version,
            "status": self.status,
            "receiver": self.receiver,
            "groupLabels": safe_map(self.group_labels),
            "commonLabels": safe_map(self.common_labels),
            "commonAnnotations": safe_map(self.common_annotations),
            "notification_reason": self.notification_reason,
            "alert": {
                "status": alert.status,
                "labels": safe_map(alert.labels),
                "annotations": safe_map(alert.annotations),
                "startsAt": alert.starts_at.isoformat(),
                "endsAt": alert.ends_at.isoformat(),
                "fingerprint": alert.fingerprint,
            },
        }
