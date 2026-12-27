# Security Policy

## Supported Versions

Security updates are applied to the latest release on the `main` branch.

| Version | Supported |
| :--- | :--- |
| `0.1.x` (`main`) | Yes |

If you build a production project from this template, consider watching releases and subscribing to Dependabot security alerts on your repository.

---

## Reporting a Vulnerability

Please **do not** report security vulnerabilities through public GitHub issues, pull requests, or discussions.

Instead, report them privately using one of these methods:

1. **GitHub Security Advisories (preferred)**: Open a private report at
   `https://github.com/Alhariri369/fastapi-backend-template/security/advisories/new`.
2. **Private maintainer contact**: If Security Advisories are unavailable on a fork or mirror, contact the repository maintainer (`Alhariri369`) privately via GitHub profile contact options.

When reporting, please include:
- A clear description of the vulnerability and potential impact
- Steps to reproduce (or a minimal proof of concept)
- The affected file, endpoint, or version
- Any suggested fix or mitigation, if you have one

We aim to acknowledge reports within **48 hours** and share a remediation plan or status update within **7 days**. We appreciate coordinated disclosure and will credit reporters in release notes if desired.

---

## Built-In Security Architecture

This template ships with sensible production security defaults out of the box:

- **Password Hashing**: Passwords are hashed using **Argon2** via `pwdlib[argon2]` in `src/app/core/security.py`. Plaintext passwords are never logged or stored.
- **Short-Lived JWT Access Tokens**: Access tokens default to `15` minutes (`ACCESS_TOKEN_EXPIRE_MINUTES=15`) and carry an explicit `type="access"` claim checked on decode.
- **DB-Backed Rotating Refresh Tokens with Reuse Detection**: Refresh tokens (`7` days default) are generated with `secrets.token_urlsafe(48)`, stored only as SHA-256 hashes in the `refresh_tokens` table, and rotated on every call to `POST /api/v1/auth/refresh`. Each login starts a token `family_id`. If a previously revoked or replaced token is reused, the entire family is revoked and committed immediately before returning `401 Unauthorized`—limiting the window of stolen token replay.
- **Single-Use Password Reset Tokens**: Reset tokens (`30` minutes default) embed a SHA-256 fingerprint of the user's current password hash (`type="password_reset"`). Once the password changes, old reset tokens automatically stop working. `POST /api/v1/auth/forgot-password` always returns `202 Accepted` to avoid leaking whether an email exists.
- **Role-Based Access Control & Ownership Checks**: Routes enforce `user`/`admin` roles via `require_roles` / `require_admin`, and task operations verify ownership (non-owners receive `403 Forbidden`; admins cannot delete their own account).
- **Safe RFC 7807 Errors**: Unhandled exceptions return a generic `500` `application/problem+json` response containing a `request_id` for log correlation—never stack traces, SQL queries, or secrets.
- **Fail-Fast Production Configuration**: `Settings` in `src/app/core/config.py` refuses to boot in `staging` or `production` if `SECRET_KEY` is shorter than 32 characters or still contains `"change-me"`.
- **HTTP Security Headers**: Pure ASGI `SecurityHeadersMiddleware` attaches `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, and `Permissions-Policy: camera=(), microphone=(), geolocation=()` to every response.
- **Non-Root Container**: The production stage of `Dockerfile` runs as an unprivileged `appuser` (UID/GID `1000`).
- **Dependency Hygiene**: `.github/dependabot.yml` checks `uv`, GitHub Actions, and Docker base images weekly.

---

## Production Hardening Checklist

Before exposing your deployed service to real users:

1. Set `ENVIRONMENT=production` and `DEBUG=false`.
2. Generate a strong, unique `SECRET_KEY` (e.g. `python -c "import secrets; print(secrets.token_urlsafe(48))"`).
3. Terminate **HTTPS / TLS** at your load balancer or reverse proxy and enable HSTS at the edge.
4. Set `CORS_ORIGINS` strictly to your trusted frontend origins (avoid `*` with credentials).
5. Consider setting `DOCS_ENABLED=false` if your API schema should not be publicly browsable.
6. Switch `DATABASE_URL` to PostgreSQL with strong credentials and automated backups.
7. Configure a real SMTP provider (`EMAIL_BACKEND=smtp`) instead of the default console logger.
8. Add **rate limiting** on auth endpoints (`/login`, `/token`, `/register`, `/forgot-password`, `/reset-password`)—see [docs/recipes/rate-limiting.md](docs/recipes/rate-limiting.md).
9. Rotate `FIRST_ADMIN_PASSWORD` or remove it from the environment after the initial seed runs.
