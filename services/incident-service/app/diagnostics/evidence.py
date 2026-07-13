import re
from typing import Any

SENSITIVE_FRAGMENTS = (
    "authorization",
    "credential",
    "database_url",
    "password",
    "secret",
    "token",
)
_INLINE_SECRET = re.compile(
    r"(?i)(password|token|secret|authorization|credential)\s*[:=]\s*[^\s,;]+"
)


def redact_text(value: str, *, limit: int = 1000) -> str:
    return _INLINE_SECRET.sub(r"\1=[redacted]", value)[:limit]


def sanitize_evidence(value: Any, *, depth: int = 0) -> Any:
    if depth >= 5:
        return "[depth-limited]"
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, dict):
        result: dict[str, Any] = {}
        for key, item in list(value.items())[:32]:
            safe_key = str(key)[:100]
            is_presence_boolean = (
                isinstance(item, bool) and safe_key.lower().endswith("_configured")
            )
            if (
                not is_presence_boolean
                and any(
                    fragment in safe_key.lower()
                    for fragment in SENSITIVE_FRAGMENTS
                )
            ):
                result[safe_key] = "[redacted]"
            else:
                result[safe_key] = sanitize_evidence(item, depth=depth + 1)
        return result
    if isinstance(value, (list, tuple)):
        return [sanitize_evidence(item, depth=depth + 1) for item in list(value)[:50]]
    return redact_text(str(value))
