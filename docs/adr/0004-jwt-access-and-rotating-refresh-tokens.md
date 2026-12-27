# ADR-0004: JWT Access Tokens and Rotating Refresh Tokens

- **Status**: Accepted
- **Date**: 2026-12-27

## Context

Most starter templates either skip authentication or issue a single long-lived JWT with no revocation strategy. If a long-lived JWT leaks, there is no way to log the user out or revoke stolen credentials until expiration. Conversely, pure server-side sessions add extra database lookups on every API request and complicate mobile/CLI clients.

## Decision

We implement a hybrid approach using **Argon2** password hashing (`pwdlib[argon2]`), **short-lived stateless JWT access tokens**, and **DB-backed rotating refresh tokens with reuse detection**:

1. **Access tokens**: Signed HS256 JWTs (`type="access"`) expiring in **15 minutes** (`ACCESS_TOKEN_EXPIRE_MINUTES=15`). Fast to verify without hitting the token table on every request.
2. **Refresh tokens**: Cryptographically random opaque strings (`secrets.token_urlsafe(48)`) expiring in **7 days** (`REFRESH_TOKEN_EXPIRE_DAYS=7`). Only their **SHA-256 hash** (`token_hash`) is persisted in the `refresh_tokens` table.
3. **Token families & reuse detection**:
   - Each login creates a new `family_id`.
   - `POST /api/v1/auth/refresh` revokes the submitted token, issues a replacement in the same `family_id`, and links `replaced_by_id`.
   - If an already-revoked or already-replaced token is ever presented again, **every active token in that `family_id` is revoked immediately and committed** before raising `401 Unauthorized`.
4. **Password reset & logout-all**: Changing or resetting a password, or calling `POST /api/v1/auth/logout-all`, revokes all active refresh tokens for that user. Reset JWTs embed a SHA-256 fingerprint of the current password hash so they self-invalidate after a password change.
5. **Dual login endpoints**: `POST /api/v1/auth/login` accepts JSON for apps/CLIs; `POST /api/v1/auth/token` accepts OAuth2 form data so Swagger UI's **Authorize** button works natively.

## Consequences

### Positive
- Leaked access tokens expire quickly (15m).
- Refresh token leaks are bounded and detected via family revocation—and raw refresh tokens are never stored in the database.
- Users can log out cleanly on one device (`/logout`) or every device (`/logout-all`).
- Zero extra Redis dependency required to support revocation.

### Negative / Tradeoffs
- Access tokens remain valid until their 15-minute expiration if revoked mid-flight (though inactive/deleted users are still rejected because `get_current_user` loads the user row).
- Concurrent refresh calls from two browser tabs using the same stale refresh token will trigger reuse detection; frontend clients should serialize refresh requests.
- `refresh_tokens` grows over time; production deployments should periodically prune expired/revoked rows.

## Alternatives Considered

- **Long-lived JWTs only**: Simpler, but cannot revoke compromised tokens or implement real logout.
- **Database/Redis session cookies only**: Great for browser-only monoliths, but adds extra friction for mobile apps, third-party API consumers, and zero-Redis local dev.
