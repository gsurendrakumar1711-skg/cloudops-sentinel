from app.models.enums import IncidentSeverity

SEVERITY_BY_ALERT = {
    "BookingServiceDown": IncidentSeverity.critical,
    "BookingServiceReadinessFailed": IncidentSeverity.critical,
    "BookingServiceDatabaseErrors": IncidentSeverity.high,
    "BookingServiceHighErrorRate": IncidentSeverity.warning,
    "BookingServiceHighLatency": IncidentSeverity.warning,
}

CATEGORY_BY_ALERT = {
    "BookingServiceDown": "availability",
    "BookingServiceReadinessFailed": "dependency",
    "BookingServiceDatabaseErrors": "database",
    "BookingServiceHighErrorRate": "errors",
    "BookingServiceHighLatency": "latency",
}


def classify_severity(
    alert_name: str, severity_label: str | None, default_severity: str
) -> IncidentSeverity:
    if severity_label in IncidentSeverity._value2member_map_:
        return IncidentSeverity(severity_label)
    return SEVERITY_BY_ALERT.get(alert_name, IncidentSeverity(default_severity))


def classify_category(alert_name: str) -> str:
    return CATEGORY_BY_ALERT.get(alert_name, "unknown")
