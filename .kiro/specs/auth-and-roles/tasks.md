# Implementation Plan

**Status:** approved (2026-10-17)

## Overview

This plan implements authentication and authorization for Hasoub Talent Bridge
entirely inside `backend/services/identity-service/`, with the frontend auth
plumbing in `frontend/`. It follows the approved design: a single
`AuthProvider` interface resolved from one config value at startup, an
in-process `LocalAuthProvider` (PyJWT HS256 + bcrypt), server-side revocable
refresh/verification/reset tokens, two-layer RBAC (router dependency +
service-layer row rule), non-disclosing responses, an append-only audit log,
and an idempotent seed admin. No AWS/Cognito/Terraform/ECS/S3/SQS is
provisioned or contacted here — the Cognito provider is a documented slot only,
deferred to `infra-baseline` (spec 12).

Backend language is Python 3.12 (uv); frontend is TypeScript/React (npm), per
the design and steering. Each task builds on the prior ones and ends wired into
the app. Property-based tests use Hypothesis (`@settings(max_examples=100)`);
pure properties run with no database, persistence-spanning properties and
end-to-end flows are marked `integration` and skipped when `DATABASE_URL` is
unset, following the existing `requires_db` pattern in `tests/conftest.py`.

Backend task completion criteria (run from
`backend/services/identity-service/`): `uv run ruff check .`,
`uv run ruff format --check .`, `uv run mypy .`, `uv run pytest` all pass.
Frontend task completion (run from `frontend/`):
`npm run lint && npm run format:check && npm run typecheck && npm run test && npm run build`.

## Tasks

- [x] 1. Add auth dependencies and configuration settings
  - [x] 1.1 Add auth dependencies to `pyproject.toml`
    - Add `PyJWT`, `passlib[bcrypt]`, and `pydantic[email]` (email-validator) to
      `backend/services/identity-service/pyproject.toml`; run `uv sync`
    - Add Hypothesis to the dev/test dependency group
    - _Requirements: 10.1_
  - [x] 1.2 Extend `app/core/config.py` with the auth settings
    - Add the `AUTH_*` and `SEED_ADMIN_*` keys from the design to the
      pydantic-settings model: `AUTH_PROVIDER` (default `local`),
      `AUTH_JWT_SECRET`, `AUTH_JWT_ISSUER`, `AUTH_ACCESS_TOKEN_TTL_SECONDS`,
      `AUTH_REFRESH_TOKEN_ENABLED`, `AUTH_REFRESH_TOKEN_TTL_SECONDS`,
      `AUTH_VERIFICATION_TOKEN_TTL_SECONDS`, `AUTH_RESET_TOKEN_TTL_SECONDS`,
      `AUTH_PASSWORD_MIN_LENGTH`, `SEED_ADMIN_EMAIL`, `SEED_ADMIN_PASSWORD`
    - Ensure no key's absence blocks local startup (`local` default; no AWS key)
    - _Requirements: 10.2, 10.7_
  - [x] 1.3 Document all new keys in `.env.example`
    - Add every `AUTH_*`/`SEED_ADMIN_*` key with a non-secret placeholder; commit
      no secret values
    - _Requirements: 10.8_
  - [x]* 1.4 Smoke test for config/env coverage
    - Assert every `AUTH_*`/`SEED_ADMIN_*` setting has a matching key in
      `.env.example` and that no secret value is committed
    - _Requirements: 10.8_

- [x] 2. Define the Role/AccountState enums and the role→group mapping
  - [x] 2.1 Create the `Role` and `AccountState` enums and `ROLE_GROUP_MAP`
    - Add `Role` (`HL_Admin`, `Candidate`, `Referrer`) and `AccountState`
      (`Unverified`, `Active`, `Disabled`) enums plus the config-driven
      `ROLE_GROUP_MAP` identity mapping in a shared module (e.g.
      `app/models/enums.py`)
    - _Requirements: 6.1, 6.6, 10.6_
  - [x]* 2.2 Unit + structural test for the enum and mapping
    - **Property 14: Every account has exactly one valid role**
    - **Property 20: Role-to-group mapping is a bijection stable under provider swap**
    - Assert `Role` equals exactly the three values; assert
      `group_to_role(role_to_group(r)) == r` for all roles
    - _Requirements: 6.1, 6.6, 10.6_

- [x] 3. Create the data models and the Alembic migration
  - [x] 3.1 Define the SQLAlchemy models on the existing `Base`
    - Add `Account` (`app/models/account.py`) with `email`, `email_normalized`
      (unique on `lower(email)`), `hashed_password`, `role`, `account_state`,
      timestamps; `RefreshToken`, `VerificationToken`, `ResetToken` (each with
      `token_hash` unique, `expires_at`, consumed/revoked marker); and an
      append-only `AuditLog` (`actor_account_id`, `action`, `target_account_id`,
      `before`/`after` JSONB, `created_at`), per the design Data Models
    - _Requirements: 1.4, 6.6, 1.7_
  - [x] 3.2 Generate the Alembic revision for the auth tables
    - Run `uv run alembic revision --autogenerate -m "auth and roles tables"`;
      hand-review the single revision; `uv run alembic upgrade head`
    - _Requirements: 1.4, 6.6_

- [x] 4. Build the AuthProvider interface and LocalAuthProvider
  - [x] 4.1 Define the `AuthProvider` protocol and token/error types
    - Create `app/services/auth_provider/base.py` with the `AuthProvider`
      protocol (`hash_password`, `verify_password`, `issue_access_token`,
      `verify_access_token`, `role_to_group`, `group_to_role`), the
      `TokenClaims` protocol, and an `InvalidTokenError`
    - _Requirements: 10.1_
  - [x] 4.2 Implement `LocalAuthProvider`
    - Create `app/services/auth_provider/local.py`: bcrypt via passlib
      `CryptContext`; PyJWT HS256 access tokens carrying `sub`, `role`, `iss`,
      `exp = iat + access_token_ttl`; verification checks signature/issuer/expiry
      and raises `InvalidTokenError`; role↔group from `ROLE_GROUP_MAP`; purely
      in-process, no network call to any AWS endpoint
    - _Requirements: 10.3, 3.1, 3.6, 4.4, 1.7_
  - [x]* 4.3 Property tests for the local provider (no DB)
    - **Property 5: Passwords are stored non-reversibly and never exposed**
    - **Property 6: Access-token issue/verify round-trip with configured lifetime and expiry**
    - **Property 20: Role-to-group mapping is a bijection stable under provider swap**
    - Use an injected clock for expiry; assert invalid/expired/bad-issuer tokens
      are rejected
    - _Requirements: 1.7, 3.1, 3.6, 4.4, 10.6_
  - [x] 4.4 Create the provider factory and startup wiring
    - Create `app/services/auth_provider/__init__.py` with
      `build_auth_provider(settings)` returning exactly one instance for the
      process; document a `CognitoAuthProvider` slot (not implemented); wire the
      factory into `create_app()` via a startup hook that fails fast with an
      error naming `AUTH_PROVIDER` when the value is absent-but-invalid or
      unknown, leaving no interface operation reachable
    - _Requirements: 10.2, 10.4_
  - [x]* 4.5 Tests for provider selection and fail-fast
    - **Property 21: Provider implementations satisfy the same interface contract**
    - Assert `build_auth_provider` returns a single instance; assert an invalid
      `AUTH_PROVIDER` raises a startup error naming the key; structural test that
      no provider SDK is imported outside `app/services/auth_provider/`
    - _Requirements: 10.1, 10.2, 10.4, 10.5_

- [x] 5. Checkpoint - provider and models in place
  - Ensure all tests pass, ask the user if questions arise.

- [x] 6. Implement the TokenService (refresh, verification, reset tokens)
  - [x] 6.1 Implement opaque-token lifecycle in `app/services/tokens.py`
    - `issue_refresh_token` (gated by `refresh_token_enabled`),
      `rotate_refresh_token`, `revoke_refresh_tokens`,
      `issue_verification_token` (invalidates prior unconsumed),
      `consume_verification_token`, `issue_reset_token`, `consume_reset_token`;
      generate with `secrets.token_urlsafe`, store SHA-256 hashes, enforce
      single-use/expiry/revocation with an injectable clock
    - _Requirements: 1.8, 2.4, 2.7, 3.5, 4.1, 4.2, 4.3, 5.1, 5.4, 5.6_
  - [x]* 6.2 Property tests for the token lifecycle
    - **Property 7: Single-use and superseded tokens cannot be reused**
    - **Property 11: Refresh round-trip issues new access tokens until revoked**
    - Marked `integration` (persistence-spanning); skipped when `DATABASE_URL`
      is unset
    - _Requirements: 2.4, 2.7, 3.5, 4.1, 4.2, 4.3, 5.4, 5.6_

- [x] 7. Implement the AuditService
  - [x] 7.1 Implement append-only audit writes in `app/services/audit.py`
    - Write one `AuditLog` entry per transition (account.created,
      account.verified, role.changed with before/after, state.changed,
      seed-provision, login.failed); carry actor + timestamp; never store a
      plaintext password; no update/delete path
    - _Requirements: 1.9, 2.5, 3.7, 6.5, 7.5, 7.6_

- [x] 8. Implement registration, verification, and shared validation
  - [x] 8.1 Create request/response schemas and password/email validation
    - Add Pydantic schemas in `app/schemas/` using `EmailStr` + 254-char length
      bound; a password-policy check against `AUTH_PASSWORD_MIN_LENGTH`; role
      field validated against the three `Role` values; non-disclosing response
      shapes
    - _Requirements: 1.3, 1.5, 1.6, 6.2_
  - [x] 8.2 Implement `AuthService.register` and `verify_email`
    - `register`: creates exactly one `Unverified` account with the requested
      `Candidate`/`Referrer` role; rejects `HL_Admin` with a non-disclosing
      forbidden result; case-insensitive duplicate → conflict; hashes password
      via the provider; issues a verification token; writes an audit entry whose
      actor is the created account. `verify_email`: consumes a valid unexpired
      token to set `Active`, leaves state unchanged otherwise, writes an audit
      entry; resend issues a new token and invalidates the prior one
    - _Requirements: 1.1, 1.2, 1.4, 1.7, 1.8, 1.9, 2.1, 2.2, 2.3, 2.4, 2.5, 2.7_
  - [x]* 8.3 Property tests for registration and verification
    - **Property 1: Registration creates exactly one Unverified account with the requested role**
    - **Property 2: Case-insensitive email uniqueness**
    - **Property 3: Role values outside the three are always rejected**
    - **Property 4: Invalid emails and non-compliant passwords are rejected with the offending field**
    - **Property 8: Verification transitions Unverified to Active only while valid**
    - Pure properties (3, 4) run without a DB; persistence-spanning ones (1, 2,
      8) are marked `integration`
    - _Requirements: 1.1, 1.3, 1.4, 1.5, 1.6, 2.1, 2.2, 6.2_

- [x] 9. Implement login, session, refresh, logout, and password reset
  - [x] 9.1 Implement `authenticate`, `refresh`, and `logout`
    - `authenticate`: on `Active` + match issues an access token (and refresh
      token when enabled) carrying account id + role; uniform auth-failure for
      unknown email / wrong password; denies `Unverified` (verification-required)
      and `Disabled`; writes a `login.failed` audit entry on failure.
      `refresh`: rotates a valid unexpired refresh token into a new access token
      without a password; rejects expired/unknown. `logout`: revokes the
      session's refresh token(s)
    - _Requirements: 2.6, 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7, 4.1, 4.2, 4.3, 4.4_
  - [x] 9.2 Implement `request_password_reset` and `reset_password`
    - `request_password_reset`: issues a single-use reset token for a matching
      account; returns the same acknowledgement when no account matches.
      `reset_password`: with a valid unexpired token + policy-compliant password
      updates the stored credential, invalidates the token, and revokes existing
      refresh tokens; rejects expired/unknown/consumed tokens and
      policy-violating passwords, leaving the credential unchanged
    - _Requirements: 5.1, 5.2, 5.3, 5.4, 5.5, 5.6_
  - [x]* 9.3 Property tests for login, refresh, reset, and non-disclosure
    - **Property 9: Unverified and Disabled accounts cannot log in**
    - **Property 10: No account-existence disclosure**
    - **Property 12: Password reset round-trip updates the credential and invalidates the token**
    - Pure property (10) runs without a DB; properties 9 and 12 are marked
      `integration`
    - _Requirements: 1.2, 2.6, 3.2, 3.3, 3.4, 5.1, 5.2, 5.3_

- [x] 10. Implement role/state administration and the row-level rule
  - [x] 10.1 Implement `admin_create_account`, `change_role`, `set_account_state`
    - Each requires `actor.role == HL_Admin` at the service layer; `change_role`
      and `set_account_state` validate the target role/state against the three
      values and current state; every transition writes an audit entry with
      before/after, actor and timestamp
    - _Requirements: 6.2, 7.1, 7.2, 7.3, 7.4, 7.5, 7.6_
  - [x] 10.2 Implement `visible_accounts` row-level ownership filtering
    - In the service layer: `HL_Admin` sessions see all matching records;
      non-admin sessions see only records owned by the session account,
      independently of the router check
    - _Requirements: 8.7, 8.8_
  - [x]* 10.3 Property tests for admin operations and ownership
    - **Property 15: Admin-only operations are allowed iff the actor is HL_Admin**
    - **Property 18: Row-level ownership rule**
    - **Property 19: Every state and role transition produces an audit entry**
    - _Requirements: 1.9, 2.5, 3.7, 6.5, 7.1, 7.2, 7.3, 7.4, 7.5, 7.6, 8.7, 8.8_

- [x] 11. Implement the RBAC dependencies
  - [x] 11.1 Implement `get_current_session` and `require_role` in `app/api/deps.py`
    - `get_current_session` verifies the bearer token via the provider, loads the
      account, and returns 401 on missing/malformed header, bad
      signature/issuer, expired token, missing account, or `Disabled` account.
      `require_role(*allowed)` depends on `get_current_session` so authentication
      (401) is always evaluated before authorization (403)
    - _Requirements: 8.1, 8.2, 8.3, 8.4, 8.5, 8.6_
  - [x]* 11.2 Property tests for RBAC ordering and role checks
    - **Property 16: Authentication is evaluated before authorization**
    - **Property 17: RBAC allows a request iff the session role is permitted**
    - Use a fake provider and in-memory accounts; assert 401-before-403 ordering
      and that protected logic does not run on rejection
    - _Requirements: 8.1, 8.2, 8.3, 8.4, 8.5, 8.6_

- [x] 12. Build the auth API routers and wire them into the app
  - [x] 12.1 Implement the auth and account routers
    - Create thin routers in `app/api/` (e.g. `auth.py`, `accounts.py`) for
      register, verify-email, resend-verification, login, refresh, logout,
      request-password-reset, reset-password, admin create-account, change-role,
      set-account-state, and an account-scoped listing endpoint that applies
      `visible_accounts`; apply `require_role` on admin endpoints; return the
      shared error envelope with distinct 401/403/409/422 statuses; include every
      router in `app/api/router.py`
    - _Requirements: 8.1, 8.2, 8.3, 8.4, 8.5, 8.6, 8.9, 1.2, 1.3, 1.4, 7.1, 7.2, 7.3, 7.4_
  - [x]* 12.2 Integration tests for the endpoint flows and RBAC matrix
    - End-to-end via `httpx.AsyncClient`: register → verify → login → refresh →
      logout → reset, resend-verification, and admin role/state administration;
      the full 401-vs-403 matrix across protected endpoints and roles including
      authentication-before-authorization ordering; marked `integration`,
      skipped when `DATABASE_URL` is unset
    - _Requirements: 8.1, 8.2, 8.3, 8.4, 8.5, 8.6, 8.9, 9.3, 9.4_

- [x] 13. Implement the idempotent seed-admin bootstrap
  - [x] 13.1 Implement `app/services/seed.py` and a CLI entry
    - Look up the configured seed email case-insensitively; if an account exists,
      no-op (no duplicate, no second audit entry); otherwise create an `Active`
      `HL_Admin` with a hashed password and write one account-creation audit
      entry whose actor is the seed admin itself; expose via
      `python -m app.cli seed-admin`
    - _Requirements: 6.3, 6.4, 6.5_
  - [x]* 13.2 Tests for seed-admin idempotence
    - **Property 13: Seed-admin provisioning is idempotent**
    - Marked `integration`; assert exactly one seed `HL_Admin` and exactly one
      account-creation audit entry after repeated invocations
    - _Requirements: 6.3, 6.4, 6.5_

- [x] 14. Checkpoint - backend auth complete and locally green with no AWS
  - Ensure all tests pass with no AWS credentials or AWS environment present,
    ask the user if questions arise.

- [x] 15. Frontend: API client, session hook, and route guards
  - [x] 15.1 Create the axios instance and interceptors in `frontend/src/lib/api.ts`
    - One axios instance with `baseURL = import.meta.env.VITE_API_ORIGIN` (single
      public API origin, no internal address); request interceptor attaches
      `Authorization: Bearer <accessToken>`; response interceptor: 401 clears the
      session and redirects to sign-in, 403 surfaces not-authorized without
      clearing
    - _Requirements: 9.3, 9.4, 9.5, 9.6_
  - [x] 15.2 Implement the `useSession` hook
    - Create `frontend/src/lib/auth/useSession.ts` (TanStack Query) exposing
      `session`, `signIn`, `signOut`, `isLoading`; `signOut` clears stored
      credentials and returns the app to an unauthenticated state
    - _Requirements: 4.5_
  - [x] 15.3 Implement `RouteGuard`, sign-in and not-authorized pages, and routes
    - `frontend/src/components/RouteGuard.tsx` redirects unauthenticated users to
      sign-in and renders the not-authorized view for disallowed roles;
      `SignInPage.tsx` and `NotAuthorizedPage.tsx`; wire guarded routes in
      `frontend/src/App.tsx`; all strings via i18n keys added to `en.json`,
      `ar.json` and `he.json`; layout works under `dir="rtl"`
    - _Requirements: 9.1, 9.2_
  - [x]* 15.4 Component tests for guards, interceptors, and i18n/RTL
    - Vitest + Testing Library: unauthenticated redirect, disallowed-role
      not-authorized view, token-attach interceptor, 401 clears + redirects, 403
      shows not-authorized without clearing, single-origin wiring, logout clears
      session; assert strings resolve from all three locale files and render
      under RTL
    - _Requirements: 4.5, 9.1, 9.2, 9.3, 9.4, 9.5, 9.6_

- [x] 16. Final checkpoint - full stack green, local provider, no AWS
  - Ensure the backend suite (`uv run ruff check .`, `uv run ruff format
    --check .`, `uv run mypy .`, `uv run pytest`) and the frontend suite
    (`npm run lint && npm run format:check && npm run typecheck && npm run test
    && npm run build`) all pass with no AWS environment present. Ask the user if
    questions arise.
    - _Requirements: 10.7, 10.9_

## Notes

- Tasks marked with `*` are optional (tests) and can be skipped for a faster
  MVP, but the security invariants (401-before-403 ordering, non-disclosure,
  single-use tokens, no plaintext passwords, audit on every transition,
  row-level ownership, idempotent seed, no-AWS pass) are validated by these
  property and integration tests and should not be skipped for production.
- Each task references the specific acceptance criteria it implements for
  traceability; property sub-tasks additionally name the design property and the
  requirements it validates.
- Pure properties (3, 4, 5, 6, 7*, 10, 14, 15, 16, 17, 20, 21) run without a
  database; persistence-spanning properties (1, 2, 8, 9, 11, 12, 13, 18, 19) and
  end-to-end flows are marked `integration` and skipped when `DATABASE_URL` is
  unset, per the existing `requires_db` pattern.
- No AWS/Cognito/Terraform/ECS/S3/SQS provisioning appears here; the
  `CognitoAuthProvider` is a documented slot only, deferred to `infra-baseline`
  (spec 12).

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "1.2", "1.3", "1.4"] },
    { "id": 1, "tasks": ["2.1", "2.2"] },
    { "id": 2, "tasks": ["3.1"] },
    { "id": 3, "tasks": ["3.2", "4.1"] },
    { "id": 4, "tasks": ["4.2"] },
    { "id": 5, "tasks": ["4.3", "4.4"] },
    { "id": 6, "tasks": ["4.5", "6.1", "7.1"] },
    { "id": 7, "tasks": ["6.2", "8.1"] },
    { "id": 8, "tasks": ["8.2"] },
    { "id": 9, "tasks": ["8.3", "9.1", "9.2"] },
    { "id": 10, "tasks": ["9.3", "10.1", "10.2"] },
    { "id": 11, "tasks": ["10.3", "11.1"] },
    { "id": 12, "tasks": ["11.2", "12.1"] },
    { "id": 13, "tasks": ["12.2", "13.1"] },
    { "id": 14, "tasks": ["13.2", "15.1"] },
    { "id": 15, "tasks": ["15.2", "15.3"] },
    { "id": 16, "tasks": ["15.4"] }
  ]
}
```
