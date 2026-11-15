# backend/shared

Reserved for genuinely cross-cutting **technical** code used by more than one
service in `backend/services/`. It is the installable uv package
`hasoub-shared-notifications` (import root `shared`); today it holds only the
transactional-email capability, `shared.email` (transactional-email spec).

```sh
# checks, from backend/shared/
uv sync
uv run ruff check . && uv run ruff format --check . && uv run mypy . && uv run pytest
```

## What may go here (added by a later approved spec)

- Technical utilities with no domain meaning (e.g. logging setup, request-id
  propagation).
- Observability and testing helpers.
- Stable protocol / contract utilities (e.g. shared error envelope, pagination
  primitives).

## What must never go here

- Any service's domain entities, ORM models or repositories.
- Business logic or domain rules of any service.
- Any service's internal Pydantic schemas.

Services integrate through each other's published REST/OpenAPI contracts via
typed clients in their own `app/clients/`, never through shared domain code.

## Dependency rule

Wiring a service to this package requires an approved spec that names it. The
transactional-email spec names two consumers, `identity-service` and
`candidate-service`; applications-external-flow names `application-service` as a
third. Each declares an editable `[tool.uv.sources]` path
dependency on `../../shared` and builds its image with context `backend/`,
copying only `shared/` and its own directory. The package is a library vendored
into each image, not a running service. The other services declare no
dependency on it and keep their own-directory build context.
