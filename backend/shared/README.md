# backend/shared

Reserved for genuinely cross-cutting **technical** code used by more than one
service in `backend/services/`. It is a placeholder: nothing lives here yet and
nothing depends on it.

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

No service declares a uv path dependency on `backend/shared/`, and it is not
copied into any service's Docker build context. Each service must build, test
and deploy from its own directory alone. Wiring a service to this package
requires an approved spec that names it.
