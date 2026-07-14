RECOVERY_SYSTEM_ALERT_NAMES = frozenset(
    {
        "CriticalIncidentNotRecovered",
        "IncidentServiceHighRecoveryFailureRate",
        "RecoveryAgentUnavailable",
        "RecoveryCircuitOpen",
        "RecoveryOrchestrationFailure",
        "RecoveryRetriesExhausted",
    }
)


def is_recovery_system_alert(alert_name: str) -> bool:
    return alert_name in RECOVERY_SYSTEM_ALERT_NAMES
