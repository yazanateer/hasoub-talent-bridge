# identity-service

Application user identity, roles, account metadata and Cognito integration for
Hasoub Talent Bridge. Independently runnable FastAPI service.

## Commands

Run from this directory (`backend/services/identity-service/`).

```bash
# install / resolve the environment
uv sync

# run the service locally (identity-service listens on :8001)
uv run uvicorn app.main:app --reload --port 8001

# Backend Check Chain (a task is done only when all four pass)
uv run ruff check .
uv run ruff format --check .
uv run mypy .
uv run pytest

# apply migrations
uv run alembic upgrade head

# provision the seed HL_Admin from SEED_ADMIN_EMAIL / SEED_ADMIN_PASSWORD (idempotent)
uv run python -m app.cli seed-admin

# include the database-backed integration tests (skipped when DATABASE_URL is unset)
DATABASE_URL=postgresql+asyncpg://identity_svc:changeme@localhost:5432/identity uv run pytest
```

## Authentication (auth-and-roles)

All credential and access-token mechanics go through the `AuthProvider`
interface in `app/services/auth_provider/`, selected once at startup by
`AUTH_PROVIDER`. `local` (the default) signs HS256 JWT access tokens and hashes
passwords with bcrypt entirely in-process; no AWS resource is needed. Cognito is
a reserved slot wired in by `infra-baseline`.

Endpoints: `/auth/register`, `/auth/verify-email`, `/auth/resend-verification`,
`/auth/login`, `/auth/refresh`, `/auth/logout`, `/auth/password-reset/request`,
`/auth/password-reset/confirm`, `/auth/me`, and `/accounts` (list with the
row-level rule; create, `/{id}/role` and `/{id}/state` for `HL_Admin` only).
Errors use one envelope: `{"error": {"code", "message", "field"}}`.

Until `transactional-email` (spec 3) delivers email, verification and reset
tokens are written to the service log when `APP_ENV=dev`.

## Configuration

Every setting the service reads is documented in `.env.example`; copy it to
`.env` and fill in local values. No secrets are committed to the repository.
