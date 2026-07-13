import re

_SECRET = re.compile(
    r"(?i)(password|token|secret|authorization|credential|api[_-]?key)\s*[:=]\s*[^\s,;]+"
)


def redact_log_line(value: str) -> str:
    return _SECRET.sub(r"\1=[redacted]", value.replace("\x00", ""))[:500]
