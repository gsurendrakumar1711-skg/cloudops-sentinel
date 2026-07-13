import httpx

from app.core.config import Settings


class RecoveryAgentUnavailable(Exception):
    pass


def _headers(settings: Settings, request_id: str, idempotency_key: str | None = None) -> dict[str, str]:
    headers = {
        "Authorization": "Bearer " + settings.recovery_agent_token.get_secret_value(),
        "X-Request-ID": request_id,
    }
    if idempotency_key is not None:
        headers["Idempotency-Key"] = idempotency_key
    return headers


def get_booking_container_evidence(
    settings: Settings, request_id: str
) -> dict[str, object]:
    try:
        response = httpx.get(
            f"{settings.recovery_agent_url.rstrip('/')}/api/v1/diagnostics/booking-service",
            headers=_headers(settings, request_id),
            timeout=settings.diagnostic_http_timeout_seconds,
        )
    except httpx.HTTPError as exc:
        raise RecoveryAgentUnavailable("Recovery agent is unavailable") from exc
    if response.status_code != 200:
        raise RecoveryAgentUnavailable(
            f"Recovery agent diagnostics returned HTTP {response.status_code}"
        )
    return response.json()


def restart_booking_service(
    settings: Settings, request_id: str, idempotency_key: str
) -> dict[str, object]:
    try:
        response = httpx.post(
            f"{settings.recovery_agent_url.rstrip('/')}/api/v1/actions/restart-booking-service",
            headers=_headers(settings, request_id, idempotency_key),
            timeout=max(15.0, settings.diagnostic_http_timeout_seconds),
        )
    except httpx.HTTPError as exc:
        raise RecoveryAgentUnavailable("Recovery agent is unavailable") from exc
    if response.status_code not in {200, 201}:
        raise RecoveryAgentUnavailable(
            f"Recovery agent restart returned HTTP {response.status_code}"
        )
    return response.json()
