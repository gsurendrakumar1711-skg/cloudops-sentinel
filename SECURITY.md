# Security policy

## Supported version

This personal project supports the current `main` branch for local Docker Compose evaluation. It is not an internet-facing hosted service and does not currently publish long-term support releases.

## Reporting a vulnerability

Please report suspected vulnerabilities privately through the repository owner's GitHub security-advisory feature when available. If private reporting is not enabled, open a minimal issue asking for a private contact channel; do not include exploit details, credentials, tokens, personal data, or a working proof of concept in a public issue.

Include the affected component, observed behavior, safe reproduction conditions, impact, and a suggested remediation if known. The maintainer will acknowledge the report when available, validate it in the local threat model, and coordinate disclosure before publishing details.

## Credentials and sensitive data

Never submit real passwords, API keys, webhook secrets, private keys, passenger data, or production URLs. `.env` is intentionally ignored. `.env.example` contains placeholders only. Rotate any credential immediately if it is accidentally disclosed, even if a scanner later passes.

## Scope note

CloudOps Sentinel is a local learning and portfolio platform. Host-facing manual APIs do not implement production authentication, authorization, or TLS. Docker socket access remains a high-trust local boundary. See [docs/security.md](docs/security.md) for the complete threat model and required production controls.
