from app.models.enums import IncidentStatus

ALLOWED_TRANSITIONS: dict[IncidentStatus, frozenset[IncidentStatus]] = {
    IncidentStatus.open: frozenset(
        {IncidentStatus.acknowledged, IncidentStatus.escalated, IncidentStatus.suppressed}
    ),
    IncidentStatus.acknowledged: frozenset(
        {IncidentStatus.investigating, IncidentStatus.escalated}
    ),
    IncidentStatus.investigating: frozenset(
        {IncidentStatus.mitigation_in_progress, IncidentStatus.escalated}
    ),
    IncidentStatus.mitigation_in_progress: frozenset(
        {IncidentStatus.recovered, IncidentStatus.escalated}
    ),
    IncidentStatus.recovered: frozenset({IncidentStatus.resolved}),
    IncidentStatus.escalated: frozenset({IncidentStatus.resolved}),
    IncidentStatus.resolved: frozenset(),
    IncidentStatus.suppressed: frozenset(),
}


def transition_is_allowed(current: IncidentStatus, target: IncidentStatus) -> bool:
    return target in ALLOWED_TRANSITIONS[current]


def alert_resolution_is_allowed(current: IncidentStatus) -> bool:
    return current in {
        IncidentStatus.open,
        IncidentStatus.acknowledged,
        IncidentStatus.investigating,
        IncidentStatus.mitigation_in_progress,
        IncidentStatus.escalated,
        IncidentStatus.recovered,
    }
