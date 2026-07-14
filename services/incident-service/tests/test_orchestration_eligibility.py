from datetime import timedelta

import pytest

from app.core.config import Settings
from app.models.entities import (
    DiagnosticRun,
    Incident,
    RecoveryOrchestration,
    RecoveryPolicy,
    ServiceRecord,
    ServiceRecoveryState,
)
from app.models.enums import (
    BusinessCriticality,
    CircuitState,
    DiagnosticConfidence,
    DiagnosticLevel,
    DiagnosticRunStatus,
    DiagnosticTriggerType,
    IncidentSeverity,
    IncidentStatus,
    OrchestrationState,
    OrchestrationTriggerType,
    RecoveryActionType,
    RiskLevel,
)
from app.orchestration.eligibility import evaluate_eligibility
from app.orchestration.state import utc_now


def eligible_objects():
    now = utc_now()
    service = ServiceRecord(
        id=1,
        name="booking-service",
        environment="development",
        owner_team="travel-sre",
        business_criticality=BusinessCriticality.mission_critical,
        enabled=True,
    )
    incident = Incident(
        id=1,
        incident_number="INC-2026-000001",
        service=service,
        alert_name="BookingServiceDown",
        alert_fingerprint="eligibility",
        title="down",
        description="down",
        category="availability",
        severity=IncidentSeverity.critical,
        status=IncidentStatus.open,
        source="alertmanager",
        environment="development",
        starts_at=now,
        detected_at=now,
        last_alert_at=now,
        occurrence_count=1,
    )
    diagnostic = DiagnosticRun(
        id=1,
        incident=incident,
        diagnostic_level=DiagnosticLevel.combined,
        trigger_type=DiagnosticTriggerType.system,
        status=DiagnosticRunStatus.completed,
        probable_cause="booking_service_unavailable",
        confidence=DiagnosticConfidence.high,
        evidence_json={},
        recommendations_json=[],
    )
    policy = RecoveryPolicy(
        id=1,
        name="booking-service-unavailable-restart",
        description="restart",
        incident_category="availability",
        probable_cause="booking_service_unavailable",
        action_type=RecoveryActionType.restart_booking_service,
        enabled=True,
        risk_level=RiskLevel.low,
        requires_manual_approval=True,
        verification_profile="booking_service_standard",
    )
    state = ServiceRecoveryState(
        id=1,
        service_name="booking-service",
        environment="development",
        circuit_state=CircuitState.closed,
        consecutive_failures=0,
        successful_recoveries=0,
        failed_recoveries=0,
        maintenance_mode=False,
    )
    orchestration = RecoveryOrchestration(
        id=1,
        incident=incident,
        diagnostic_run=diagnostic,
        policy=policy,
        current_state=OrchestrationState.evaluating,
        trigger_type=OrchestrationTriggerType.manual,
        retry_count=0,
        max_retries=3,
        circuit_state=CircuitState.closed,
        escalation_required=False,
    )
    return incident, diagnostic, policy, state, orchestration


def evaluate(*, trigger=OrchestrationTriggerType.manual, settings=None, agent=True):
    incident, diagnostic, policy, state, orchestration = eligible_objects()
    return evaluate_eligibility(
        incident=incident,
        diagnostic_run=diagnostic,
        policy=policy,
        service_state=state,
        settings=settings or Settings(),
        trigger_type=trigger,
        orchestration=orchestration,
        recovery_agent_ready=agent,
    )


def test_eligible_booking_service_down_manual() -> None:
    result = evaluate()
    assert result.eligible is True
    assert result.reason_code == "ELIGIBLE"
    assert result.blocking_conditions == ()


def test_eligible_booking_service_down_automatic_when_enabled() -> None:
    settings = Settings(
        auto_recovery_enabled=True,
        booking_service_auto_recovery_enabled=True,
    )
    assert evaluate(trigger=OrchestrationTriggerType.alert, settings=settings).eligible


@pytest.mark.parametrize(
    ("mutator", "reason"),
    (
        (lambda i, d, p, s, o: setattr(d, "probable_cause", "database_dependency_failure"), "DATABASE_DEPENDENCY_FAILURE"),
        (lambda i, d, p, s, o: setattr(d, "probable_cause", "legitimate_high_load"), "ACTION_NOT_ALLOWLISTED"),
        (lambda i, d, p, s, o: setattr(d, "probable_cause", "resource_pressure_or_load"), "ACTION_NOT_ALLOWLISTED"),
        (lambda i, d, p, s, o: setattr(d, "probable_cause", "undetermined"), "CONFIDENCE_TOO_LOW"),
        (lambda i, d, p, s, o: setattr(s, "maintenance_mode", True), "MAINTENANCE_MODE"),
        (lambda i, d, p, s, o: setattr(s, "circuit_state", CircuitState.open), "CIRCUIT_OPEN"),
        (lambda i, d, p, s, o: setattr(s, "cooldown_until", utc_now() + timedelta(seconds=60)), "COOLDOWN_ACTIVE"),
        (lambda i, d, p, s, o: setattr(o, "retry_count", o.max_retries), "RETRIES_EXHAUSTED"),
        (lambda i, d, p, s, o: (setattr(s, "lock_owner", "other"), setattr(s, "locked_until", utc_now() + timedelta(seconds=60))), "LOCK_HELD"),
        (lambda i, d, p, s, o: setattr(p, "risk_level", RiskLevel.medium), "POLICY_RISK_TOO_HIGH"),
        (lambda i, d, p, s, o: setattr(p, "risk_level", RiskLevel.high), "POLICY_RISK_TOO_HIGH"),
        (lambda i, d, p, s, o: setattr(i, "occurrence_count", 3), "REPEATED_FAILURE_PATTERN"),
    ),
)
def test_ineligible_safety_matrix(mutator, reason: str) -> None:
    incident, diagnostic, policy, state, orchestration = eligible_objects()
    mutator(incident, diagnostic, policy, state, orchestration)
    if diagnostic.probable_cause in {"legitimate_high_load", "resource_pressure_or_load"}:
        incident.category = "latency"
        diagnostic.confidence = DiagnosticConfidence.medium
        policy.action_type = RecoveryActionType.collect_evidence
        policy.risk_level = RiskLevel.medium
    if diagnostic.probable_cause == "undetermined":
        diagnostic.confidence = DiagnosticConfidence.low
        policy = None
    result = evaluate_eligibility(
        incident=incident,
        diagnostic_run=diagnostic,
        policy=policy,
        service_state=state,
        settings=Settings(),
        trigger_type=OrchestrationTriggerType.manual,
        orchestration=orchestration,
        recovery_agent_ready=True,
    )
    assert result.eligible is False
    assert reason in result.blocking_conditions


def test_missing_diagnostic_and_agent_unavailable_are_blocked() -> None:
    incident, _, policy, state, orchestration = eligible_objects()
    missing = evaluate_eligibility(
        incident=incident,
        diagnostic_run=None,
        policy=policy,
        service_state=state,
        settings=Settings(),
        trigger_type=OrchestrationTriggerType.manual,
        orchestration=orchestration,
    )
    assert missing.reason_code == "DIAGNOSTIC_MISSING"
    assert evaluate(agent=False).reason_code == "RECOVERY_AGENT_UNAVAILABLE"


def test_automatic_flags_and_non_allowlisted_alert_block() -> None:
    result = evaluate(trigger=OrchestrationTriggerType.alert)
    assert "AUTO_RECOVERY_DISABLED" in result.blocking_conditions
    incident, diagnostic, policy, state, orchestration = eligible_objects()
    incident.alert_name = "BookingServiceHighErrorRate"
    blocked = evaluate_eligibility(
        incident=incident,
        diagnostic_run=diagnostic,
        policy=policy,
        service_state=state,
        settings=Settings(auto_recovery_enabled=True, booking_service_auto_recovery_enabled=True),
        trigger_type=OrchestrationTriggerType.alert,
        orchestration=orchestration,
    )
    assert "ALERT_NOT_ALLOWLISTED" in blocked.blocking_conditions


@pytest.mark.parametrize(
    "alert_name",
    (
        "CriticalIncidentNotRecovered",
        "IncidentServiceHighRecoveryFailureRate",
        "RecoveryAgentUnavailable",
        "RecoveryCircuitOpen",
        "RecoveryOrchestrationFailure",
        "RecoveryRetriesExhausted",
    ),
)
def test_recovery_system_alerts_are_blocked_even_for_manual_orchestration(
    alert_name: str,
) -> None:
    incident, diagnostic, policy, state, orchestration = eligible_objects()
    incident.alert_name = alert_name
    result = evaluate_eligibility(
        incident=incident,
        diagnostic_run=diagnostic,
        policy=policy,
        service_state=state,
        settings=Settings(
            auto_recovery_enabled=True,
            booking_service_auto_recovery_enabled=True,
        ),
        trigger_type=OrchestrationTriggerType.manual,
        orchestration=orchestration,
    )
    assert result.eligible is False
    assert "SYSTEM_ALERT_RECOVERY_BLOCKED" in result.blocking_conditions
