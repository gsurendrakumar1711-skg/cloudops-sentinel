from app.diagnostics.models import CheckContext, CheckResult
from app.models.enums import DiagnosticCheckCategory, DiagnosticCheckStatus


def recent_incident_context(context: CheckContext) -> CheckResult:
    incident = context.incident
    events = incident.alert_events[-10:]
    transitions = incident.audit_logs[-10:]
    return CheckResult(
        "recent_incident_context",
        DiagnosticCheckCategory.business,
        DiagnosticCheckStatus.passed,
        "Bounded recent incident context collected.",
        {
            "alert_name": incident.alert_name,
            "category": incident.category,
            "severity": incident.severity.value,
            "incident_status": incident.status.value,
            "occurrence_count": incident.occurrence_count,
            "recent_alert_events": [
                {"status": event.alert_status.value, "received_at": event.received_at.isoformat()}
                for event in events
            ],
            "recent_lifecycle_transitions": [
                {
                    "action": entry.action,
                    "previous_state": entry.previous_state,
                    "new_state": entry.new_state,
                    "created_at": entry.created_at.isoformat(),
                }
                for entry in transitions
            ],
        },
    )
