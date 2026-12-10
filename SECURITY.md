# Security policy

## Supported code

Security fixes are applied to the current `main` branch. This repository does not yet publish versioned releases with separate support windows.

## Reporting a vulnerability

Do not open a public issue for suspected vulnerabilities, exposed credentials, tenant-isolation failures, payment-verification problems, or customer-data exposure. Use the repository's private GitHub Security Advisory flow and include:

- affected commit or deployment;
- reproduction steps and impact;
- whether credentials or customer data may be exposed;
- any logs or payloads after removing secrets and personal data.

If a secret may be exposed, rotate or revoke it immediately; do not wait for code remediation.

## Security-sensitive areas

Changes to authentication, refresh tokens, tenant-scoped queries, PostgreSQL row-level security, uploads, object storage, Zoho OAuth, Razorpay callbacks, or production headers require focused regression tests and a security-impact note in the pull request.

Production operators own secret management, backups, restore drills, monitoring, incident response, and access reviews. The repository examples contain development placeholders only and are not production credentials.

## Administrator bootstrap

Bootstrap is creation-only: existing accounts are never reactivated, promoted, renamed or reset by startup configuration. Remove the bootstrap password from the deployment environment after initial provisioning. Manage existing accounts through the authorized account-management process.
