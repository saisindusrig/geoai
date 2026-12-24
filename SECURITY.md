# Security Policy

## Reporting a Vulnerability

Please do **not** open public GitHub issues for suspected security vulnerabilities, exposed credentials, or private project data concerns.

- Report issues privately through GitHub's **Security** tab (if enabled on the repository) or directly to your StruvoCivil deployment administrator.
- Include reproduction steps, the affected route or component, and any relevant logs with sensitive values removed.

## Never Commit Secrets or Local Databases

Before pushing changes, run the repository's read-only security check:

```powershell
.\github-update.bat --security-check
```

Do not commit `.env` files, API keys, service-account JSON files, private keys, or local SQLite database files (`*.db`, `*.db-shm`, `*.db-wal`, `*.sqlite*`).
