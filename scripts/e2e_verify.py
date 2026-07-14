#!/usr/bin/env python3
"""Run guarded, non-destructive smoke or full verification for the local stack."""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
EXPECTED_PROJECT = "cloudops-sentinel"
EXPECTED_SERVICES = (
    "postgres",
    "booking-service",
    "recovery-agent",
    "incident-service",
    "alertmanager",
    "prometheus",
    "grafana",
)
APPLICATION_TARGETS = {"booking-service", "incident-service", "recovery-agent"}
LOCAL_HTTP_HOSTS = {"127.0.0.1", "localhost", "::1"}


@dataclass
class Check:
    name: str
    status: str
    detail: str
    duration_seconds: float


class VerificationError(RuntimeError):
    pass


class Verifier:
    def __init__(self, mode: str, timeout: int) -> None:
        self.mode = mode
        self.timeout = timeout
        self.checks: list[Check] = []
        self.compose_config: dict[str, Any] = {}
        self.expected_volumes: set[str] = set()
        self.stack_started = False
        self.environment = os.environ.copy()
        self.dotenv = self._read_dotenv()
        for name, value in self.dotenv.items():
            self.environment.setdefault(name, value)

    def _read_dotenv(self) -> dict[str, str]:
        path = ROOT / ".env"
        if not path.is_file():
            raise VerificationError(
                ".env is required for local E2E verification; copy .env.example and replace placeholders"
            )
        values: dict[str, str] = {}
        for line in path.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or "=" not in stripped:
                continue
            name, value = stripped.split("=", 1)
            values[name.strip()] = value.strip().strip('"').strip("'")
        return values

    def run(
        self,
        command: list[str],
        *,
        timeout: int | None = None,
        capture: bool = True,
    ) -> subprocess.CompletedProcess[str]:
        result = subprocess.run(
            command,
            cwd=ROOT,
            env=self.environment,
            capture_output=capture,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout or self.timeout,
            check=False,
        )
        if result.returncode != 0:
            detail = (result.stderr or result.stdout or "command failed").strip()
            raise VerificationError(f"{' '.join(command)} failed: {detail[-2000:]}")
        return result

    def compose(
        self, *arguments: str, timeout: int | None = None
    ) -> subprocess.CompletedProcess[str]:
        return self.run(["docker", "compose", *arguments], timeout=timeout)

    def record(self, name: str, function: Callable[[], str | None]) -> bool:
        started = time.monotonic()
        try:
            detail = function() or "verified"
        except Exception as exc:  # each check must be represented in the final summary
            elapsed = round(time.monotonic() - started, 3)
            self.checks.append(Check(name, "FAIL", str(exc), elapsed))
            print(f"FAIL: {name}: {exc}", file=sys.stderr)
            return False
        elapsed = round(time.monotonic() - started, 3)
        self.checks.append(Check(name, "PASS", detail, elapsed))
        print(f"PASS: {name}: {detail}")
        return True

    def http_json(
        self,
        url: str,
        *,
        method: str = "GET",
        payload: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        expected: tuple[int, ...] = (200,),
        timeout: int = 10,
    ) -> Any:
        body = json.dumps(payload).encode() if payload is not None else None
        request_headers = {"Accept": "application/json", **(headers or {})}
        if payload is not None:
            request_headers["Content-Type"] = "application/json"
        request = urllib.request.Request(
            url,
            data=body,
            headers=request_headers,
            method=method,
        )
        try:
            with self.open_local_http(request, timeout=timeout) as response:
                if response.status not in expected:
                    raise VerificationError(f"{url} returned HTTP {response.status}")
                content = response.read()
                return json.loads(content) if content else {}
        except urllib.error.HTTPError as exc:
            raise VerificationError(f"{url} returned HTTP {exc.code}") from exc
        except urllib.error.URLError as exc:
            raise VerificationError(f"{url} is unavailable: {type(exc.reason).__name__}") from exc

    @staticmethod
    def open_local_http(request: urllib.request.Request, *, timeout: int) -> Any:
        parsed = urllib.parse.urlsplit(request.full_url)
        if parsed.scheme != "http" or parsed.hostname not in LOCAL_HTTP_HOSTS:
            raise VerificationError(
                f"E2E HTTP request is outside the local guard: {request.full_url}"
            )
        # The explicit scheme/host guard rejects file, custom, and remote URLs.
        return urllib.request.urlopen(request, timeout=timeout)  # nosec B310

    def safety_guard(self) -> str:
        if ROOT.name.lower() != EXPECTED_PROJECT:
            raise VerificationError(f"unexpected repository directory: {ROOT}")
        if not (ROOT / ".git").exists() or not (ROOT / "docker-compose.yml").is_file():
            raise VerificationError("repository markers .git and docker-compose.yml are required")
        top_level = Path(self.run(["git", "rev-parse", "--show-toplevel"]).stdout.strip()).resolve()
        if top_level != ROOT.resolve():
            raise VerificationError(f"Git top level {top_level} does not match {ROOT.resolve()}")
        config_result = self.compose("config", "--format", "json")
        self.compose_config = json.loads(config_result.stdout)
        project_name = str(self.compose_config.get("name", ""))
        if project_name != EXPECTED_PROJECT:
            raise VerificationError(
                f"Compose project must be {EXPECTED_PROJECT!r}, found {project_name!r}"
            )
        services = set(self.compose_config.get("services", {}))
        if services != set(EXPECTED_SERVICES):
            raise VerificationError(f"unexpected Compose services: {sorted(services)}")
        for service_name, service in self.compose_config["services"].items():
            ports = service.get("ports") or []
            if service_name in {"postgres", "recovery-agent"} and ports:
                raise VerificationError(f"{service_name} must not publish a host port")
            for port in ports:
                host_ip = port.get("host_ip") if isinstance(port, dict) else None
                if host_ip not in {"127.0.0.1", "::1"}:
                    raise VerificationError(
                        f"{service_name} publishes a non-loopback binding: {host_ip!r}"
                    )
            for volume in service.get("volumes") or []:
                source = volume.get("source") if isinstance(volume, dict) else ""
                if source == "/var/run/docker.sock" and service_name != "recovery-agent":
                    raise VerificationError(
                        f"Docker socket is mounted outside recovery-agent: {service_name}"
                    )
        self.expected_volumes = {
            str(volume.get("name") or name)
            for name, volume in (self.compose_config.get("volumes") or {}).items()
        }
        return "repository, project name, loopback ports, services, and Docker-socket boundary verified"

    def start_stack(self) -> str:
        self.compose("up", "-d", "--build", timeout=max(self.timeout, 600))
        self.stack_started = True
        return "docker compose up -d --build completed"

    def wait_for_health(self) -> str:
        deadline = time.monotonic() + self.timeout
        last_states: dict[str, str] = {}
        while time.monotonic() < deadline:
            all_healthy = True
            for service in EXPECTED_SERVICES:
                container_id = self.compose("ps", "-q", service).stdout.strip()
                if not container_id:
                    last_states[service] = "missing"
                    all_healthy = False
                    continue
                inspection = self.run(
                    ["docker", "inspect", "--format", "{{json .State}}", container_id]
                )
                state = json.loads(inspection.stdout)
                health = (state.get("Health") or {}).get("Status")
                status = health or ("running" if state.get("Running") else state.get("Status"))
                last_states[service] = str(status)
                if status != "healthy":
                    all_healthy = False
            if all_healthy:
                return "all seven services report healthy"
            time.sleep(3)
        raise VerificationError(f"services did not become healthy: {last_states}")

    def run_migrations(self) -> str:
        self.compose("exec", "-T", "booking-service", "alembic", "upgrade", "head")
        self.compose("exec", "-T", "incident-service", "alembic", "upgrade", "head")
        return "booking and incident Alembic migrations are at head"

    def check_service_endpoints(self) -> str:
        expected_status = {
            "http://127.0.0.1:8000/health/ready": "ready",
            "http://127.0.0.1:8100/health/ready": "ready",
        }
        for url, status in expected_status.items():
            response = self.http_json(url)
            if response.get("status") != status:
                raise VerificationError(f"unexpected health response from {url}")
        self.http_json("http://127.0.0.1:3000/api/health")
        for url in (
            "http://127.0.0.1:9090/-/ready",
            "http://127.0.0.1:9093/-/ready",
        ):
            request = urllib.request.Request(url)
            with self.open_local_http(request, timeout=10) as response:
                if response.status != 200:
                    raise VerificationError(f"{url} returned HTTP {response.status}")
        self.compose(
            "exec",
            "-T",
            "postgres",
            "sh",
            "-c",
            'pg_isready -U "$POSTGRES_USER" -d "$POSTGRES_DB"',
        )
        self.compose(
            "exec",
            "-T",
            "recovery-agent",
            "python",
            "-c",
            (
                "import urllib.request; "
                "r=urllib.request.urlopen('http://localhost:8200/health/ready', timeout=3); "
                "assert r.status == 200"
            ),
        )
        return "PostgreSQL, application, Prometheus, Alertmanager, Grafana, and internal agent checks passed"

    def check_prometheus_targets(self) -> str:
        response = self.http_json("http://127.0.0.1:9090/api/v1/targets")
        active = response.get("data", {}).get("activeTargets", [])
        health = {target.get("labels", {}).get("job"): target.get("health") for target in active}
        failed = sorted(job for job in APPLICATION_TARGETS if health.get(job) != "up")
        if failed:
            raise VerificationError(f"Prometheus targets are not up: {failed}; observed={health}")
        return "booking-service, incident-service, and recovery-agent targets are up"

    def booking_api_scenario(self) -> str:
        suffix = str(int(time.time()))[-6:]
        booking = {
            "passenger_name": "CloudOps E2E",
            "flight_number": f"CS{suffix}",
            "origin": "DEL",
            "destination": "LHR",
            "booking_status": "confirmed",
        }
        created = self.http_json(
            "http://127.0.0.1:8000/api/bookings",
            method="POST",
            payload=booking,
            expected=(201,),
        )
        bookings = self.http_json("http://127.0.0.1:8000/api/bookings")
        if not any(item.get("id") == created.get("id") for item in bookings):
            raise VerificationError("created booking was not returned by the list endpoint")
        return f"created and read booking id {created.get('id')}"

    def incident_scenario(self) -> str:
        token = self.environment.get("ALERT_WEBHOOK_TOKEN")
        if not token:
            raise VerificationError("ALERT_WEBHOOK_TOKEN is not configured")
        now = datetime.now(UTC)
        fingerprint = hashlib.sha256(now.isoformat().encode()).hexdigest()[:24]
        timestamp = now.isoformat().replace("+00:00", "Z")
        payload = {
            "version": "4",
            "groupKey": "{}:Sprint6SyntheticVerification",
            "truncatedAlerts": 0,
            "status": "firing",
            "receiver": "incident-service-webhook",
            "groupLabels": {"alertname": "Sprint6SyntheticVerification"},
            "commonLabels": {},
            "commonAnnotations": {},
            "externalURL": "http://alertmanager:9093",
            "alerts": [
                {
                    "status": "firing",
                    "labels": {
                        "alertname": "Sprint6SyntheticVerification",
                        "service": "booking-service",
                        "environment": "development",
                        "category": "verification",
                        "severity": "warning",
                    },
                    "annotations": {
                        "summary": "Sprint 6 synthetic verification",
                        "description": "Non-destructive E2E incident ingestion evidence.",
                    },
                    "startsAt": timestamp,
                    "endsAt": "0001-01-01T00:00:00Z",
                    "generatorURL": "http://prometheus:9090/graph",
                    "fingerprint": fingerprint,
                }
            ],
        }
        headers = {"Authorization": f"Bearer {token}"}
        endpoint = "http://127.0.0.1:8100/api/v1/alerts/alertmanager"
        first = self.http_json(
            endpoint,
            method="POST",
            payload=payload,
            headers=headers,
            expected=(202,),
        )
        second = self.http_json(
            endpoint,
            method="POST",
            payload=payload,
            headers=headers,
            expected=(202,),
        )
        incident_id = first.get("results", [{}])[0].get("incident_id")
        if not incident_id or second.get("results", [{}])[0].get("action") != "deduplicated":
            raise VerificationError("incident creation or deduplication did not match expectations")
        detail = self.http_json(f"http://127.0.0.1:8100/api/v1/incidents/{incident_id}")
        if detail.get("occurrence_count", 0) < 2:
            raise VerificationError("incident occurrence count did not increment")
        diagnostic = self.http_json(
            f"http://127.0.0.1:8100/api/v1/incidents/{incident_id}/diagnostics",
            method="POST",
            payload={"level": "combined", "actor": "sprint6-e2e"},
            expected=(201,),
            timeout=30,
        )
        if diagnostic.get("status") not in {"completed", "partial"} or not diagnostic.get("checks"):
            raise VerificationError("combined diagnostics did not persist check evidence")
        return (
            f"incident {incident_id} created, deduplicated, and diagnosed as "
            f"{diagnostic.get('probable_cause')}"
        )

    def controlled_recovery_scenarios(self) -> str:
        image = "cloudops-sentinel-incident-service-test:e2e"
        self.run(
            [
                "docker",
                "build",
                "--target",
                "test",
                "--tag",
                image,
                "services/incident-service",
            ],
            timeout=max(self.timeout, 600),
        )
        selected_tests = [
            "tests/test_recovery.py",
            "tests/test_automatic_orchestration.py",
            "tests/test_orchestration_eligibility.py",
            "tests/test_orchestration_controls.py",
            "tests/test_orchestration_api.py",
            "tests/test_notifications_reliability.py",
            "tests/test_classifiers.py",
        ]
        # This is a Docker tmpfs mount specification, not a host temporary path.
        container_tmpfs = "/tmp:rw,noexec,nosuid,size=128m"  # nosec B108
        self.run(
            [
                "docker",
                "run",
                "--rm",
                "--read-only",
                "--tmpfs",
                container_tmpfs,
                "--cap-drop",
                "ALL",
                "--security-opt",
                "no-new-privileges:true",
                image,
                "python",
                "-m",
                "pytest",
                "-q",
                "--disable-warnings",
                *selected_tests,
            ],
            timeout=max(self.timeout, 300),
        )
        return (
            "deterministic test-backed scenarios passed for policy selection, manual/automatic "
            "recovery, idempotency, locks, cooldown, retries, circuit breaking, maintenance, "
            "high-load/database no-restart decisions, escalation, notifications, and reliability"
        )

    def grafana_provisioning(self) -> str:
        grafana_environment = self.compose_config["services"]["grafana"].get("environment", {})
        user = grafana_environment.get("GF_SECURITY_ADMIN_USER", "admin")
        password = grafana_environment.get("GF_SECURITY_ADMIN_PASSWORD")
        if not password:
            raise VerificationError("effective Grafana admin password is not configured")
        encoded = base64.b64encode(f"{user}:{password}".encode()).decode()
        dashboards = self.http_json(
            "http://127.0.0.1:3000/api/search?" + urllib.parse.urlencode({"query": "CloudOps"}),
            headers={"Authorization": f"Basic {encoded}"},
        )
        uids = {item.get("uid") for item in dashboards}
        expected = {"cloudops-booking-overview", "cloudops-incident-recovery"}
        if not expected.issubset(uids):
            raise VerificationError(
                f"provisioned dashboard UIDs missing: {sorted(expected - uids)}"
            )
        return "both provisioned Grafana dashboards are discoverable through the API"

    def safe_shutdown(self) -> str:
        self.compose("down", timeout=max(self.timeout, 180))
        remaining = self.compose("ps", "--all", "--services").stdout.split()
        if remaining:
            raise VerificationError(f"Compose containers remain after shutdown: {remaining}")
        return "docker compose down completed and no project containers remain"

    def volume_preservation(self) -> str:
        volumes = set(
            self.run(["docker", "volume", "ls", "--format", "{{.Name}}"]).stdout.splitlines()
        )
        missing = sorted(self.expected_volumes - volumes)
        if missing:
            raise VerificationError(f"named volumes are missing after shutdown: {missing}")
        return "all four configured named volumes remain after safe shutdown"

    def execute(self) -> int:
        self.record("local_safety_guard", self.safety_guard)
        if self.checks[-1].status == "FAIL":
            return self.finish()
        try:
            startup_ok = self.record("compose_startup", self.start_stack)
            if startup_ok:
                self.record("seven_service_health", self.wait_for_health)
                self.record("migrations", self.run_migrations)
                self.record("core_endpoints", self.check_service_endpoints)
                self.record("prometheus_targets", self.check_prometheus_targets)
                if self.mode == "full":
                    self.record("booking_api", self.booking_api_scenario)
                    self.record("incident_dedup_diagnostics", self.incident_scenario)
                    self.record("controlled_recovery_matrix", self.controlled_recovery_scenarios)
                    self.record("grafana_provisioning", self.grafana_provisioning)
        finally:
            self.record("safe_shutdown", self.safe_shutdown)
            self.record("volume_preservation", self.volume_preservation)
        return self.finish()

    def finish(self) -> int:
        failed = [check for check in self.checks if check.status == "FAIL"]
        summary = {
            "mode": self.mode,
            "status": "FAIL" if failed else "PASS",
            "passed": len(self.checks) - len(failed),
            "failed": len(failed),
            "checks": [asdict(check) for check in self.checks],
            "cleanup": "docker compose down (volumes preserved)",
        }
        print(json.dumps(summary, indent=2, sort_keys=True))
        return 1 if failed else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--smoke", action="store_true", help="Run startup and core health checks.")
    mode.add_argument(
        "--full",
        action="store_true",
        help="Add live booking/incident checks and deterministic recovery safety scenarios.",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=180,
        help="Bounded service-health timeout in seconds (default: 180).",
    )
    args = parser.parse_args()
    try:
        verifier = Verifier("full" if args.full else "smoke", args.timeout)
    except VerificationError as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    return verifier.execute()


if __name__ == "__main__":
    raise SystemExit(main())
