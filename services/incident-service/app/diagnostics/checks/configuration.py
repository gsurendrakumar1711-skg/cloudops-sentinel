from app.diagnostics.models import CheckContext, CheckResult
from app.models.enums import DiagnosticCheckCategory, DiagnosticCheckStatus


def safe_configuration_presence(context: CheckContext) -> CheckResult:
    presence = {
        "database_url_configured": bool(context.settings.incident_database_url),
        "webhook_token_configured": bool(
            context.settings.alert_webhook_token.get_secret_value()
        ),
        "recovery_agent_token_configured": bool(
            context.settings.recovery_agent_token.get_secret_value()
        ),
        "simulation_enabled": context.settings.booking_simulation_enabled,
    }
    passed = all(
        presence[key]
        for key in (
            "database_url_configured",
            "webhook_token_configured",
            "recovery_agent_token_configured",
        )
    )
    return CheckResult(
        "safe_configuration_presence",
        DiagnosticCheckCategory.configuration,
        DiagnosticCheckStatus.passed if passed else DiagnosticCheckStatus.failed,
        "Required configuration is present."
        if passed
        else "Required configuration is missing.",
        presence,
    )
