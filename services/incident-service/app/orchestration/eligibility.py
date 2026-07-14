from dataclasses import dataclass
from datetime import datetime

from app.core.config import Settings
from app.models.entities import (
    DiagnosticRun,
    Incident,
    RecoveryOrchestration,
    RecoveryPolicy,
    ServiceRecoveryState,
)
from app.models.enums import (
    CircuitState,
    DiagnosticConfidence,
    IncidentSeverity,
    IncidentStatus,
    OrchestrationTriggerType,
    RecoveryActionType,
    RiskLevel,
)
from app.observability.metrics import RECOVERY_ELIGIBILITY
from app.orchestration.cooldown import cooldown_active
from app.orchestration.state import VERIFICATION_PROFILES, as_utc, utc_now
from app.policies.alerts import is_recovery_system_alert

ACTIVE_INCIDENT_STATES = frozenset(
    {
        IncidentStatus.open,
        IncidentStatus.acknowledged,
        IncidentStatus.investigating,
        IncidentStatus.mitigation_in_progress,
    }
)

REASON_EXPLANATIONS: dict[str, tuple[str, str]] = {
    "ELIGIBLE": ("All deterministic safety checks passed.", "Execute the allowlisted recovery."),
    "INCIDENT_NOT_FOUND": ("The incident does not exist.", "Verify the incident identifier."),
    "INCIDENT_NOT_ACTIVE": ("The incident lifecycle is not active.", "Do not execute recovery."),
    "DIAGNOSTIC_MISSING": ("No completed diagnostic evidence is available.", "Run combined diagnostics."),
    "CONFIDENCE_TOO_LOW": ("Diagnostic confidence is below the configured threshold.", "Gather more evidence and investigate manually."),
    "POLICY_MISSING": ("No matching enabled recovery policy exists.", "Escalate for policy review."),
    "POLICY_DISABLED": ("The matched recovery policy is disabled.", "Escalate for policy review."),
    "ACTION_NOT_ALLOWLISTED": ("The policy is not the fixed booking restart action.", "Follow the non-restart recommendation."),
    "POLICY_RISK_TOO_HIGH": ("Only a low-risk policy can orchestrate a restart.", "Require human investigation."),
    "AUTO_RECOVERY_DISABLED": ("Global automatic recovery is disabled.", "Use the explicit manual workflow or enable local demo mode."),
    "SERVICE_AUTO_RECOVERY_DISABLED": ("Booking-service automatic recovery is disabled.", "Use the explicit manual workflow."),
    "MAINTENANCE_MODE": ("Service maintenance mode blocks all recovery.", "Coordinate with the maintenance owner."),
    "CIRCUIT_OPEN": ("The service recovery circuit is open.", "Escalate and investigate repeated failures."),
    "COOLDOWN_ACTIVE": ("A restart cooldown is active.", "Wait until the persisted cooldown expires."),
    "RETRIES_EXHAUSTED": ("The orchestration exhausted its bounded retries.", "Escalate to a human owner."),
    "LOCK_HELD": ("Another service recovery owns the persistent lock.", "Wait for release or stale-lock expiry."),
    "REPEATED_FAILURE_PATTERN": ("Recent evidence shows a repeated application failure pattern.", "Stop restarting and escalate."),
    "DATABASE_DEPENDENCY_FAILURE": ("Evidence indicates a database dependency failure.", "Escalate the dependency; do not restart booking-service."),
    "CATEGORY_NOT_AVAILABILITY": ("Only an availability incident can use this restart policy.", "Use the matching non-restart runbook."),
    "SYSTEM_ALERT_RECOVERY_BLOCKED": ("Recovery-system alerts cannot trigger booking recovery.", "Investigate the monitoring or recovery control without restarting booking-service."),
    "IDEMPOTENCY_BLOCKED": ("An active or successful orchestration already covers this incident.", "Inspect the existing orchestration."),
    "RECOVERY_AGENT_UNAVAILABLE": ("The internal recovery-agent is not ready.", "Restore the recovery boundary and escalate."),
    "VERIFICATION_PROFILE_MISSING": ("The policy has no supported verification profile.", "Fix the policy before recovery."),
    "ALERT_NOT_ALLOWLISTED": ("Automatic recovery is limited to critical BookingServiceDown alerts.", "Continue normal incident triage."),
}

REASON_PRIORITY = tuple(REASON_EXPLANATIONS)  # stable, controlled public reason order


@dataclass(frozen=True)
class EligibilityResult:
    eligible: bool
    reason_code: str
    explanation: str
    blocking_conditions: tuple[str, ...]
    recommended_next_action: str

    def as_dict(self) -> dict[str, object]:
        return {
            "eligible": self.eligible,
            "reason_code": self.reason_code,
            "explanation": self.explanation,
            "blocking_conditions": list(self.blocking_conditions),
            "recommended_next_action": self.recommended_next_action,
        }


def evaluate_eligibility(
    *,
    incident: Incident | None,
    diagnostic_run: DiagnosticRun | None,
    policy: RecoveryPolicy | None,
    service_state: ServiceRecoveryState,
    settings: Settings,
    trigger_type: OrchestrationTriggerType,
    orchestration: RecoveryOrchestration | None = None,
    recovery_agent_ready: bool = True,
    idempotency_permitted: bool = True,
    now: datetime | None = None,
) -> EligibilityResult:
    current = now or utc_now()
    blockers: list[str] = []

    if incident is None:
        blockers.append("INCIDENT_NOT_FOUND")
    else:
        if incident.status not in ACTIVE_INCIDENT_STATES:
            blockers.append("INCIDENT_NOT_ACTIVE")
        if is_recovery_system_alert(incident.alert_name):
            blockers.append("SYSTEM_ALERT_RECOVERY_BLOCKED")
        if incident.category != "availability":
            blockers.append("CATEGORY_NOT_AVAILABILITY")
        if (
            trigger_type == OrchestrationTriggerType.alert
            and (
                incident.alert_name != "BookingServiceDown"
                or incident.severity != IncidentSeverity.critical
                or incident.service.name != "booking-service"
            )
        ):
            blockers.append("ALERT_NOT_ALLOWLISTED")

    if diagnostic_run is None:
        blockers.append("DIAGNOSTIC_MISSING")
    else:
        if diagnostic_run.probable_cause == "database_dependency_failure":
            blockers.append("DATABASE_DEPENDENCY_FAILURE")
        if diagnostic_run.probable_cause == "repeated_application_failure":
            blockers.append("REPEATED_FAILURE_PATTERN")
        confidence_allowed = diagnostic_run.confidence == DiagnosticConfidence.high or (
            settings.recovery_allow_medium_confidence
            and diagnostic_run.confidence == DiagnosticConfidence.medium
        )
        if not confidence_allowed:
            blockers.append("CONFIDENCE_TOO_LOW")

    if incident is not None and incident.occurrence_count >= 3:
        blockers.append("REPEATED_FAILURE_PATTERN")

    if policy is None:
        blockers.append("POLICY_MISSING")
    else:
        if not policy.enabled:
            blockers.append("POLICY_DISABLED")
        if policy.action_type != RecoveryActionType.restart_booking_service:
            blockers.append("ACTION_NOT_ALLOWLISTED")
        if policy.risk_level != RiskLevel.low:
            blockers.append("POLICY_RISK_TOO_HIGH")
        if policy.verification_profile not in VERIFICATION_PROFILES:
            blockers.append("VERIFICATION_PROFILE_MISSING")

    if trigger_type != OrchestrationTriggerType.manual:
        if not settings.auto_recovery_enabled:
            blockers.append("AUTO_RECOVERY_DISABLED")
        if not settings.booking_service_auto_recovery_enabled:
            blockers.append("SERVICE_AUTO_RECOVERY_DISABLED")

    if service_state.maintenance_mode:
        blockers.append("MAINTENANCE_MODE")
    if service_state.circuit_state == CircuitState.open:
        blockers.append("CIRCUIT_OPEN")
    if cooldown_active(service_state, now=current):
        blockers.append("COOLDOWN_ACTIVE")
    if orchestration is not None and orchestration.retry_count >= orchestration.max_retries:
        blockers.append("RETRIES_EXHAUSTED")
    lock_until = as_utc(service_state.locked_until)
    if service_state.lock_owner and lock_until and lock_until > current:
        blockers.append("LOCK_HELD")
    if not idempotency_permitted:
        blockers.append("IDEMPOTENCY_BLOCKED")
    if not recovery_agent_ready:
        blockers.append("RECOVERY_AGENT_UNAVAILABLE")

    unique_blockers = tuple(dict.fromkeys(blockers))
    reason = next(
        (candidate for candidate in REASON_PRIORITY if candidate in unique_blockers),
        "ELIGIBLE",
    )
    explanation, next_action = REASON_EXPLANATIONS[reason]
    result = EligibilityResult(
        eligible=not unique_blockers,
        reason_code=reason,
        explanation=explanation,
        blocking_conditions=unique_blockers,
        recommended_next_action=next_action,
    )
    RECOVERY_ELIGIBILITY.labels(
        eligible="true" if result.eligible else "false", reason_code=reason
    ).inc()
    return result
