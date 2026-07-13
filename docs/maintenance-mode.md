# Recovery maintenance mode

Maintenance is limited to `booking-service` and persisted in `service_recovery_state`. Enabling requires actor, reason, and optional timezone-aware end time. It blocks automatic orchestration and the legacy manual restart. Critical incidents escalate instead of bypassing the change boundary.

An expired end time clears safely on the next state/evaluation read; API-driven expiry and every explicit change write audit history. Disabling also requires actor/reason. Sprint 5 has no unsafe override.

```text
POST /api/v1/recovery-state/booking-service/maintenance
GET  /api/v1/recovery-state/booking-service/maintenance
```

