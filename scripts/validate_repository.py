#!/usr/bin/env python3
"""Validate repository structure and parseable source without changing files."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tokenize
from pathlib import Path, PurePosixPath

import yaml

ROOT = Path(__file__).resolve().parents[1]
EXPECTED_SERVICES = {
    "postgres",
    "booking-service",
    "incident-service",
    "recovery-agent",
    "prometheus",
    "alertmanager",
    "grafana",
}
EXPECTED_CI_JOBS = {
    "booking-service-tests",
    "compose-validation",
    "container-scan",
    "dependency-scan",
    "final-ci-summary",
    "incident-service-tests",
    "observability-validation",
    "recovery-agent-tests",
    "repository-validation",
    "secret-scan",
    "security-static-analysis",
}
REQUIRED_FILES = {
    ".env.example",
    ".github/workflows/ci.yml",
    ".gitignore",
    "Makefile",
    "README.md",
    "SECURITY.md",
    "docker-compose.yml",
    "docs/architecture.md",
    "docs/demo-guide.md",
    "docs/final-verification-matrix.md",
    "docs/final-validation-evidence.md",
    "docs/production-readiness.md",
    "docs/release-checklist.md",
    "docs/resume-and-interview.md",
    "docs/screenshots-checklist.md",
    "docs/security.md",
    "pyproject.toml",
    "requirements-ci.txt",
    "scripts/audit_dependencies.py",
    "scripts/e2e_verify.py",
    "scripts/validate_observability.py",
    "scripts/validate_repository.py",
    "services/booking-service/Dockerfile",
    "services/booking-service/requirements-test.lock",
    "services/booking-service/requirements-test.txt",
    "services/booking-service/requirements.lock",
    "services/booking-service/requirements.txt",
    "services/incident-service/Dockerfile",
    "services/incident-service/requirements-test.lock",
    "services/incident-service/requirements-test.txt",
    "services/incident-service/requirements.lock",
    "services/incident-service/requirements.txt",
    "services/recovery-agent/Dockerfile",
    "services/recovery-agent/requirements-test.lock",
    "services/recovery-agent/requirements-test.txt",
    "services/recovery-agent/requirements.lock",
    "services/recovery-agent/requirements.txt",
}
FORBIDDEN_DIRS = {
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".tox",
    ".venv",
    "__pycache__",
    "htmlcov",
    "node_modules",
}
FORBIDDEN_SUFFIXES = {
    ".coverage",
    ".db",
    ".key",
    ".p12",
    ".pem",
    ".pfx",
    ".pyc",
    ".pyo",
    ".sqlite",
    ".sqlite3",
}
VOLUME_DIR_NAMES = {
    "alertmanager_data",
    "docker-volumes",
    "grafana_data",
    "postgres_data",
    "prometheus_data",
}


class Validation:
    def __init__(self) -> None:
        self.failures: list[str] = []
        self.passes: list[str] = []

    def check(self, condition: bool, success: str, failure: str) -> None:
        if condition:
            self.passes.append(success)
        else:
            self.failures.append(failure)

    def fail(self, message: str) -> None:
        self.failures.append(message)


def run(
    command: list[str], *, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )


def candidate_files() -> list[str]:
    result = run(
        [
            "git",
            "ls-files",
            "--cached",
            "--others",
            "--exclude-standard",
            "-z",
        ]
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or "git ls-files failed")
    return sorted(path for path in result.stdout.split("\0") if path)


def validate_required_files(validation: Validation) -> None:
    missing = sorted(path for path in REQUIRED_FILES if not (ROOT / path).is_file())
    validation.check(
        not missing,
        f"all {len(REQUIRED_FILES)} required files are present",
        "required files are missing: " + ", ".join(missing),
    )


def validate_forbidden_files(validation: Validation, files: list[str]) -> None:
    violations: list[str] = []
    for raw_path in files:
        path = PurePosixPath(raw_path.replace("\\", "/"))
        lowered_parts = {part.lower() for part in path.parts}
        lowered_name = path.name.lower()
        lowered_path = path.as_posix().lower()
        if lowered_parts & FORBIDDEN_DIRS:
            violations.append(raw_path)
            continue
        if lowered_parts & VOLUME_DIR_NAMES:
            violations.append(raw_path)
            continue
        if lowered_name == ".env" or (
            lowered_name.startswith(".env.") and lowered_name != ".env.example"
        ):
            violations.append(raw_path)
            continue
        if any(lowered_name.endswith(suffix) for suffix in FORBIDDEN_SUFFIXES):
            violations.append(raw_path)
            continue
        if lowered_path.endswith("coverage.xml") or lowered_path.endswith("junit.xml"):
            violations.append(raw_path)
    validation.check(
        not violations,
        "no secret files, runtime databases, caches, coverage artifacts, or volume data are tracked",
        "forbidden repository artifacts found: " + ", ".join(sorted(violations)),
    )


def validate_git_ignore(validation: Validation) -> None:
    result = run(["git", "check-ignore", "-q", ".env"])
    validation.check(
        result.returncode == 0,
        ".env is ignored",
        ".env must be excluded by .gitignore",
    )
    tracked = run(["git", "ls-files", "--error-unmatch", ".env"])
    validation.check(
        tracked.returncode != 0,
        ".env is not tracked",
        ".env is tracked; remove it from the Git index without deleting the local file",
    )


def validate_python(validation: Validation, files: list[str]) -> None:
    failures: list[str] = []
    python_files = [path for path in files if path.endswith(".py")]
    for relative in python_files:
        try:
            with tokenize.open(ROOT / relative) as source_file:
                compile(source_file.read(), relative, "exec")
        except (OSError, SyntaxError, UnicodeError) as exc:
            failures.append(f"{relative}: {exc}")
    validation.check(
        not failures,
        f"Python syntax compiled for {len(python_files)} files without creating cache files",
        "Python syntax errors:\n  " + "\n  ".join(failures),
    )


def validate_structured_files(validation: Validation, files: list[str]) -> None:
    yaml_failures: list[str] = []
    json_failures: list[str] = []
    yaml_files = [path for path in files if Path(path).suffix.lower() in {".yaml", ".yml"}]
    json_files = [path for path in files if Path(path).suffix.lower() == ".json"]
    for relative in yaml_files:
        try:
            with (ROOT / relative).open(encoding="utf-8") as handle:
                yaml.safe_load(handle)
        except (OSError, yaml.YAMLError) as exc:
            yaml_failures.append(f"{relative}: {exc}")
    for relative in json_files:
        try:
            with (ROOT / relative).open(encoding="utf-8") as handle:
                json.load(handle)
        except (OSError, json.JSONDecodeError) as exc:
            json_failures.append(f"{relative}: {exc}")
    validation.check(
        not yaml_failures,
        f"parsed {len(yaml_files)} YAML files",
        "YAML parse errors:\n  " + "\n  ".join(yaml_failures),
    )
    validation.check(
        not json_failures,
        f"parsed {len(json_files)} JSON files",
        "JSON parse errors:\n  " + "\n  ".join(json_failures),
    )


def validate_whitespace(validation: Validation) -> None:
    commands = [
        ["git", "diff", "--check"],
        ["git", "diff", "--cached", "--check"],
    ]
    base_ref = os.environ.get("GITHUB_BASE_REF")
    if base_ref:
        commands.append(["git", "diff", "--check", f"origin/{base_ref}...HEAD"])
    failures: list[str] = []
    for command in commands:
        result = run(command)
        if result.returncode != 0:
            failures.append(result.stdout.strip() or result.stderr.strip())
    validation.check(
        not failures,
        "Git whitespace checks passed for working/staged changes and the pull-request diff when available",
        "Git whitespace validation failed:\n  " + "\n  ".join(failures),
    )


def validate_delivery_safety(validation: Validation) -> None:
    workflow_path = ROOT / ".github/workflows/ci.yml"
    workflow_text = workflow_path.read_text(encoding="utf-8")
    workflow = yaml.safe_load(workflow_text)
    jobs = set(workflow.get("jobs", {})) if isinstance(workflow, dict) else set()
    validation.check(
        jobs == EXPECTED_CI_JOBS,
        "CI declares the eleven required validation jobs",
        "CI jobs differ from the required set: " + ", ".join(sorted(jobs)),
    )

    triggers = {"pull_request:", "push:", "workflow_dispatch:"}
    validation.check(
        all(trigger in workflow_text for trigger in triggers),
        "CI runs for pull requests, main pushes, and manual dispatch",
        "CI trigger coverage is incomplete",
    )

    action_refs = re.findall(r"uses:\s*([^#\s]+)", workflow_text)
    unpinned_actions = [
        ref for ref in action_refs if re.fullmatch(r"[^@]+@[0-9a-f]{40}", ref) is None
    ]
    validation.check(
        bool(action_refs) and not unpinned_actions,
        f"all {len(action_refs)} GitHub Actions references use immutable commit SHAs",
        "unpinned GitHub Actions references: " + ", ".join(unpinned_actions),
    )

    forbidden_delivery = re.compile(
        r"\b(?:docker\s+push|git\s+push|kubectl|helm|terraform\s+apply)\b",
        re.IGNORECASE,
    )
    validation.check(
        forbidden_delivery.search(workflow_text) is None,
        "CI contains no image publishing, deployment, or external delivery command",
        "CI contains a publishing or deployment command",
    )

    compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
    external_images = [
        service["image"]
        for service in compose.get("services", {}).values()
        if isinstance(service, dict) and "image" in service
    ]
    unpinned_images = [image for image in external_images if "@sha256:" not in image]
    validation.check(
        bool(external_images) and not unpinned_images,
        f"all {len(external_images)} third-party Compose images are digest-pinned",
        "Compose images without digests: " + ", ".join(unpinned_images),
    )

    dockerfiles = sorted(ROOT.glob("services/*/Dockerfile"))
    unpinned_bases = []
    for dockerfile in dockerfiles:
        first_line = dockerfile.read_text(encoding="utf-8").splitlines()[0]
        if re.fullmatch(r"FROM\s+\S+@sha256:[0-9a-f]{64}\s+AS\s+base", first_line) is None:
            unpinned_bases.append(dockerfile.relative_to(ROOT).as_posix())
    validation.check(
        len(dockerfiles) == 3 and not unpinned_bases,
        "all three custom Docker base images are digest-pinned",
        "Dockerfiles with unpinned bases: " + ", ".join(unpinned_bases),
    )

    makefile_text = (ROOT / "Makefile").read_text(encoding="utf-8")
    destructive_patterns = [
        r"docker\s+compose\s+down\s+-v",
        r"docker\s+volume\s+rm",
        r"docker\s+system\s+prune",
        r"git\s+clean",
        r"git\s+reset\s+--hard",
        r"rm\s+-rf",
    ]
    unsafe_make = [
        pattern
        for pattern in destructive_patterns
        if re.search(pattern, makefile_text, re.IGNORECASE)
    ]
    validation.check(
        not unsafe_make,
        "Make targets contain no volume deletion, prune, hard reset, or recursive delete",
        "unsafe Make target patterns found: " + ", ".join(unsafe_make),
    )


def compose_environment() -> dict[str, str]:
    environment = os.environ.copy()
    placeholders = {
        "POSTGRES_DB": "cloudops_sentinel_validation",
        "POSTGRES_USER": "cloudops_validation",
        "POSTGRES_PASSWORD": "validation-placeholder-only",
        "ALERT_WEBHOOK_TOKEN": "validation-placeholder-only",
        "RECOVERY_AGENT_TOKEN": "validation-placeholder-only",
    }
    for name, value in placeholders.items():
        environment.setdefault(name, value)
    return environment


def validate_compose(validation: Validation) -> None:
    if shutil.which("docker") is None:
        validation.fail("Docker is required for 'docker compose config --quiet'")
        return
    environment = compose_environment()
    config = run(["docker", "compose", "config", "--quiet"], env=environment)
    validation.check(
        config.returncode == 0,
        "Docker Compose configuration is valid",
        "Docker Compose validation failed: "
        + (config.stderr.strip() or config.stdout.strip() or "unknown error"),
    )
    services = run(["docker", "compose", "config", "--services"], env=environment)
    actual = {line.strip() for line in services.stdout.splitlines() if line.strip()}
    validation.check(
        services.returncode == 0 and actual == EXPECTED_SERVICES,
        "Compose declares exactly the seven expected services",
        "Compose services differ from the expected seven: " + ", ".join(sorted(actual)),
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--skip-compose",
        action="store_true",
        help="Skip Docker Compose validation only when Docker is intentionally unavailable.",
    )
    args = parser.parse_args()
    validation = Validation()
    try:
        files = candidate_files()
    except RuntimeError as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1

    validate_required_files(validation)
    validate_forbidden_files(validation, files)
    validate_git_ignore(validation)
    validate_python(validation, files)
    validate_structured_files(validation, files)
    validate_whitespace(validation)
    validate_delivery_safety(validation)
    if not args.skip_compose:
        validate_compose(validation)

    for message in validation.passes:
        print(f"PASS: {message}")
    for message in validation.failures:
        print(f"FAIL: {message}", file=sys.stderr)
    print(
        json.dumps(
            {
                "validator": "repository",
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
