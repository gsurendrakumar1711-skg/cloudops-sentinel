# Reliability measurements

`reliability_measurements` stores one updatable row per incident:

- MTTD = `detected_at - starts_at`
- MTTA = `acknowledged_at - detected_at`
- MTTR = `recovered_at - detected_at`
- resolution time = `resolved_at - detected_at`
- recovery duration = completion minus first recovery start
- attempt count and recovery success

Calculations are UTC-aware, non-negative, and null-safe. Summary APIs calculate recovery success, automatic success, escalation rate, and averages without inventing zero durations for incomplete incidents.

Prometheus exposes bounded service/environment/severity/result labels only; incident IDs are never labels. Dashboard panels use seconds and ratio units.

