#!/usr/bin/env python3
"""Run pip-audit against every service runtime dependency file."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def requirement_files() -> list[Path]:
    return sorted(ROOT.glob("services/*/requirements.txt"))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-dir",
        type=Path,
        help="Write one pip-audit JSON report per service.",
    )
    args = parser.parse_args()
    requirements = requirement_files()
    if not requirements:
        print("FAIL: no service requirements files found", file=sys.stderr)
        return 1
    if args.output_dir:
        args.output_dir.mkdir(parents=True, exist_ok=True)
    cache_dir = ROOT / "artifacts" / ".pip-audit-cache"
    cache_dir.mkdir(parents=True, exist_ok=True)

    failures: list[str] = []
    for requirement in requirements:
        service = requirement.parent.name
        command = [
            sys.executable,
            "-m",
            "pip_audit",
            "--requirement",
            str(requirement),
            "--progress-spinner",
            "off",
            "--cache-dir",
            str(cache_dir),
        ]
        report_path: Path | None = None
        if args.output_dir:
            report_path = args.output_dir / f"{service}-pip-audit.json"
            command.extend(["--format", "json", "--output", str(report_path)])
        print(f"AUDIT: {requirement.relative_to(ROOT).as_posix()}")
        result = subprocess.run(command, cwd=ROOT, check=False)
        if result.returncode != 0:
            failures.append(service)
        elif report_path is not None:
            report = json.loads(report_path.read_text(encoding="utf-8"))
            vulnerabilities = sum(
                len(dependency.get("vulns", [])) for dependency in report.get("dependencies", [])
            )
            print(f"PASS: {service} has {vulnerabilities} known vulnerabilities")
        else:
            print(f"PASS: {service} dependency audit passed")

    summary = {
        "validator": "dependency-audit",
        "status": "PASS" if not failures else "FAIL",
        "files_scanned": len(requirements),
        "failed_services": failures,
    }
    print(json.dumps(summary, sort_keys=True))
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
