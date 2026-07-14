#!/usr/bin/env python3
"""Validate Prometheus, Alertmanager, and Grafana repository assets."""

from __future__ import annotations

import ast
from contextlib import suppress
import json
import re
import sys
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
OBSERVABILITY = ROOT / "observability"
RULES = OBSERVABILITY / "prometheus" / "rules"
DASHBOARDS = OBSERVABILITY / "grafana" / "dashboards"
PROVISIONING = OBSERVABILITY / "grafana" / "provisioning"
REQUIRED_ALERT_LABELS = {"severity", "service", "category"}
REQUIRED_ALERT_ANNOTATIONS = {"summary", "description", "runbook_url"}
FORBIDDEN_METRIC_LABELS = {
    "alert_fingerprint",
    "authorization",
    "database_url",
    "exception",
    "fingerprint",
    "incident_id",
    "request_id",
    "secret",
    "token",
    "url",
}
SECRET_ASSIGNMENT = re.compile(
    r"(?i)(password|secret|authorization|credential|api[_-]?key|token)\s*[:=]\s*[^\s,$}]+"
)


class Validation:
    def __init__(self) -> None:
        self.passes: list[str] = []
        self.failures: list[str] = []

    def check(self, condition: bool, success: str, failure: str) -> None:
        (self.passes if condition else self.failures).append(success if condition else failure)


def load_yaml(path: Path) -> Any:
    with path.open(encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def validate_prometheus(validation: Validation) -> None:
    config_path = OBSERVABILITY / "prometheus" / "prometheus.yml"
    config = load_yaml(config_path)
    jobs = {
        item.get("job_name") for item in config.get("scrape_configs", []) if isinstance(item, dict)
    }
    validation.check(
        {"booking-service", "incident-service", "recovery-agent"}.issubset(jobs),
        "Prometheus scrapes all three application services",
        "Prometheus must scrape booking-service, incident-service, and recovery-agent",
    )
    alert_names: set[str] = set()
    duplicates: set[str] = set()
    failures: list[str] = []
    rule_count = 0
    for path in sorted(RULES.glob("*.y*ml")):
        document = load_yaml(path) or {}
        for group in document.get("groups", []):
            for rule in group.get("rules", []):
                if "alert" not in rule:
                    continue
                rule_count += 1
                name = str(rule.get("alert", ""))
                if name in alert_names:
                    duplicates.add(name)
                alert_names.add(name)
                labels = rule.get("labels") or {}
                annotations = rule.get("annotations") or {}
                missing_labels = REQUIRED_ALERT_LABELS - set(labels)
                missing_annotations = REQUIRED_ALERT_ANNOTATIONS - set(annotations)
                expression = rule.get("expr")
                if missing_labels:
                    failures.append(f"{name}: missing labels {sorted(missing_labels)}")
                if missing_annotations:
                    failures.append(f"{name}: missing annotations {sorted(missing_annotations)}")
                if not isinstance(expression, str) or not expression.strip():
                    failures.append(f"{name}: PromQL expression is empty")
                runbook = annotations.get("runbook_url")
                if not isinstance(runbook, str) or not (ROOT / runbook).is_file():
                    failures.append(f"{name}: runbook does not exist: {runbook!r}")
    if duplicates:
        failures.append("duplicate alert names: " + ", ".join(sorted(duplicates)))
    validation.check(
        not failures and rule_count > 0,
        f"validated {rule_count} alert rules, required metadata, and runbook links",
        "Prometheus rule validation failed: " + "; ".join(failures),
    )


def metric_label_names(path: Path) -> list[tuple[str, tuple[str, ...]]]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    results: list[tuple[str, tuple[str, ...]]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        function_name = getattr(node.func, "id", None)
        if function_name not in {"Counter", "Gauge", "Histogram", "Summary"}:
            continue
        metric_name = "unknown"
        label_node: ast.AST | None = None
        if node.args:
            with suppress(ValueError, TypeError):
                metric_name = str(ast.literal_eval(node.args[0]))
        if len(node.args) >= 3:
            label_node = node.args[2]
        for keyword in node.keywords:
            if keyword.arg == "labelnames":
                label_node = keyword.value
        labels: tuple[str, ...] = ()
        if label_node is not None:
            try:
                value = ast.literal_eval(label_node)
                labels = tuple(value) if isinstance(value, (tuple, list)) else ()
            except (ValueError, TypeError):
                labels = ()
        results.append((metric_name, labels))
    return results


def validate_metric_labels(validation: Validation) -> None:
    failures: list[str] = []
    count = 0
    for path in sorted((ROOT / "services").glob("*/app/observability/metrics.py")):
        for metric_name, labels in metric_label_names(path):
            count += 1
            forbidden = set(labels) & FORBIDDEN_METRIC_LABELS
            if forbidden:
                failures.append(
                    f"{metric_name} uses forbidden high-cardinality/sensitive labels {sorted(forbidden)}"
                )
    validation.check(
        not failures,
        f"validated controlled labels for {count} application metrics",
        "Metric label validation failed: " + "; ".join(failures),
    )


def validate_alertmanager(validation: Validation) -> None:
    path = OBSERVABILITY / "alertmanager" / "alertmanager.yml"
    config = load_yaml(path) or {}
    receivers = config.get("receivers") or []
    webhook_urls = [
        item.get("url")
        for receiver in receivers
        for item in (receiver.get("webhook_configs") or [])
        if isinstance(item, dict)
    ]
    rendered = path.read_text(encoding="utf-8")
    validation.check(
        "http://incident-service:8100/api/v1/alerts/alertmanager" in webhook_urls,
        "Alertmanager routes to the internal incident-service webhook",
        "Alertmanager internal incident-service receiver is missing",
    )
    validation.check(
        "credentials_file" in rendered and "ALERT_WEBHOOK_TOKEN" not in rendered,
        "Alertmanager uses a credentials file and contains no embedded token",
        "Alertmanager must use credentials_file without embedding a token",
    )


def strings(value: Any):
    if isinstance(value, dict):
        for key, nested in value.items():
            yield str(key)
            yield from strings(nested)
    elif isinstance(value, list):
        for nested in value:
            yield from strings(nested)
    elif isinstance(value, str):
        yield value


def validate_grafana(validation: Validation) -> None:
    failures: list[str] = []
    dashboard_uids: set[str] = set()
    dashboard_count = 0
    for path in sorted(DASHBOARDS.glob("*.json")):
        dashboard_count += 1
        with path.open(encoding="utf-8") as handle:
            dashboard = json.load(handle)
        uid = dashboard.get("uid")
        if not isinstance(uid, str) or not uid:
            failures.append(f"{path.name}: missing uid")
        elif uid in dashboard_uids:
            failures.append(f"{path.name}: duplicate uid {uid}")
        dashboard_uids.add(uid)
        panel_ids = [panel.get("id") for panel in dashboard.get("panels", [])]
        if len(panel_ids) != len(set(panel_ids)):
            failures.append(f"{path.name}: duplicate panel ids")
        for value in strings(dashboard):
            if SECRET_ASSIGNMENT.search(value):
                failures.append(f"{path.name}: possible embedded secret in dashboard content")
                break

    provisioning_files = sorted(PROVISIONING.rglob("*.y*ml"))
    for path in provisioning_files:
        load_yaml(path)
    validation.check(
        not failures and dashboard_count >= 2 and bool(provisioning_files),
        f"validated {dashboard_count} Grafana dashboards and {len(provisioning_files)} provisioning files",
        "Grafana validation failed: " + "; ".join(failures),
    )


def main() -> int:
    validation = Validation()
    try:
        validate_prometheus(validation)
        validate_metric_labels(validation)
        validate_alertmanager(validation)
        validate_grafana(validation)
    except (OSError, json.JSONDecodeError, yaml.YAMLError, SyntaxError) as exc:
        validation.failures.append(f"observability parse failure: {exc}")

    for message in validation.passes:
        print(f"PASS: {message}")
    for message in validation.failures:
        print(f"FAIL: {message}", file=sys.stderr)
    print(
        json.dumps(
            {
                "validator": "observability",
                "status": "PASS" if not validation.failures else "FAIL",
                "passed_checks": len(validation.passes),
                "failed_checks": len(validation.failures),
            },
            sort_keys=True,
        )
    )
    return 1 if validation.failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
