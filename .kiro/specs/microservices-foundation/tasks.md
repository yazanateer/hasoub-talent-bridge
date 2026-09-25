# Implementation Plan: Microservices Foundation

**Status:** approved (2026-09-24)

## Overview

This plan turns the approved design into an incremental, code-only implementation
of the microservices foundation: five independently runnable FastAPI services
under `backend/services/` (identity `:8001`, candidate `:8002`, job `:8003`,
application `:8004`, ai-matching `:8005`), each reproducing the legacy foundation
shape (`create_app()`, pydantic-settings config, async engine/session, health
endpoints, per-service Alembic, per-service Docker, tests), plus the reserved
`backend/shared/` placeholder, the local Docker Compose + Postgres bootstrap with
five isolated databases/roles, the frontend pnpm→npm migration with a path-based
Vite proxy, the restructured per-service CI and pre-commit, and the safe removal
of the legacy `backend/app/` tree only after verification.

The work is ordered so that the reusable per-service skeleton and the first
service (identity) exist first, the remaining four services are cloned from that
shape, and the cross-cutting infrastructure (Compose, CI, pre-commit, frontend)
builds on the existing service directories. Legacy removal is strictly last and
reversible via git. No product-domain functionality is added; the only HTTP
surface per service is `/health/live` and `/health/ready`. Each backend task is
verifiable via the Backend Check Chain (`uv run ruff check .`,
`uv run ruff format --check .`, `uv run mypy .`, `uv run pytest`) from the
affected service directory; frontend tasks are verifiable via the Frontend
Command Chain (`npm run lint && npm run format:check && npm run typecheck &&
npm run test && npm run build`).

## Tasks

- [x] 1. Establish the reusable identity-service skeleton (reference shape)
  - [x] 1.1 Create identity-service package layout and application factory
    - Create `backend/services/identity-service/app/` with `__init__.py`,
      `api/`, `core/`, `services/`, `clients/`, `models/`, `schemas/`, `db/`
      subpackages (each with `__init__.py`), mirroring the legacy `backend/app/`
      structure.
    - Implement `app/main.py` with mandatory `create_app() -> FastAPI` (service
      `title`/`version` set for identity) that mounts only the API router, plus
      module-level `app = create_app()` as the `uvicorn app.main:app` target.
    - Leave `services/`, `clients/`, `models/`, `schemas/` as empty packages
      (convention only; no concrete clients, no domain models/schemas).
    - _Requirements: 2.1, 2.3, 3.1, 3.3, 11.1, 11.2, 14.1, 14.2_

  - [x] 1.2 Implement pydantic-settings config with fail-fast on missing keys
    - Implement `app/core/config.py` with `Settings(BaseSettings)` exposing
      required `database_url: str` (NO default), `app_env: str = "dev"`,
      `service_name: str = "identity-service"`, plus `get_settings()` (lru_cache).
    - A missing `DATABASE_URL` must raise a Pydantic `ValidationError` at
      construction naming the missing field so startup fails identifying the key.
    - _Requirements: 4.1, 4.4, NFR 1.3_

  - [x] 1.3 Implement async DB base and session provider
    - Implement `app/db/base.py` with `Base(DeclarativeBase)` and
      `app/db/session.py` with `get_engine()` (lru_cache, `pool_pre_ping=True`),
      `get_sessionmaker()` (async_sessionmaker), and the
      `get_session() -> AsyncIterator[AsyncSession]` dependency, reading
      `Settings.database_url` via `get_settings()`.
    - _Requirements: 3.1, NFR 1.2_

  - [x] 1.4 Implement health router and API aggregation
    - Implement `app/api/health.py` with `router`: `GET /live` returns 200 with
      no dependency check; `GET /ready` depends on `get_session`, runs
      `SELECT 1`, returns 200 when the DB is reachable and 503 when it is not.
    - Implement `app/api/router.py` with `api_router` including the health router
      at prefix `/health` and nothing else, so public paths are
      `GET /health/live` and `GET /health/ready`.
    - _Requirements: 8.1, 8.2, 8.3, 8.4, 8.5, 14.3_

  - [x] 1.5 Add per-service tooling: pyproject.toml and .env.example
    - Create `backend/services/identity-service/pyproject.toml` (uv) with
      `name = "identity-service"`, `requires-python = ">=3.12,<3.13"`, runtime
      deps (`fastapi`, `uvicorn[standard]`, `pydantic>=2`, `pydantic-settings`,
      `sqlalchemy[asyncio]>=2`, `asyncpg`, `alembic`), dev group (`pytest`,
      `pytest-asyncio`, `httpx`, `ruff`, `mypy`, `asyncpg-stubs`),
      `[tool.uv] package = false`, ruff config, mypy strict config, and pytest
      `asyncio_mode = "auto"`. No AGPL dependencies and NO path dependency on
      `backend/shared/`.
    - Create `.env.example` documenting every key the service reads
      (`DATABASE_URL`, `APP_ENV`, `SERVICE_NAME`) with placeholder values only,
      no secrets.
    - _Requirements: 3.2, 4.2, 4.3, 4.5, NFR 1.1, NFR 1.3, NFR 2, NFR 3_

  - [x] 1.6 Add per-service Alembic setup with an empty foundation revision
    - Create `backend/services/identity-service/alembic.ini` and `alembic/`
      (`env.py` async, reading `Settings.database_url` and using `Base.metadata`;
      `script.py.mako`; `versions/`).
    - Add one empty foundation revision under `alembic/versions/` with no schema
      operations (upgrade/downgrade are no-ops) to establish `alembic_version`.
    - _Requirements: 6.1, 6.2, 6.3, NFR 1.2_

  - [x] 1.7 Add per-service Dockerfile scoped to the service directory
    - Create `backend/services/identity-service/Dockerfile` as a multi-stage
      build (uv builder → `python:3.12-slim` runtime) whose build context is the
      service's own directory only (no sibling services, no `shared/`), with
      `EXPOSE 8001` and runtime
      `CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8001"]`.
    - _Requirements: 3.2, 7.1, 7.2, NFR 1.3_

  - [x] 1.8 Add the test suite mirroring app/ with an ASGI fixture
    - Create `tests/` mirroring `app/` with `__init__.py`, `conftest.py`
      (ASGI-transport `AsyncClient` fixture over the app, integration marker,
      `skipif` on unset `DATABASE_URL`), `tests/api/`, `tests/core/`.
    - _Requirements: 5.1, 5.2, 5.4_

  - [x] 1.9 Write unit test for /health/live with no DB connection
    - In `tests/api/test_health.py`, supply a valid DUMMY `DATABASE_URL` via
      env/monkeypatch so `Settings` validation passes, assert `GET /health/live`
      returns 200, and ensure the test opens NO database connection.
    - _Requirements: 5.3, 8.1, 8.3_

  - [ ]* 1.10 Write unit test for config fail-fast
    - In `tests/core/test_config.py`, with `DATABASE_URL` unset, assert
      constructing `Settings` raises a `ValidationError` naming `database_url`.
    - _Requirements: 4.4_

  - [ ]* 1.11 Write integration test for /health/ready reachability
    - In `tests/api/test_health.py`, marked integration and skipped when
      `DATABASE_URL` is unset: assert `GET /health/ready` returns 200 against a
      reachable DB, and exercise the unreachable-DB → 503 case where feasible.
    - _Requirements: 5.4, 8.4, 8.5_

  - [ ]* 1.12 Write integration test for Alembic upgrade head
    - Marked integration and skipped when `DATABASE_URL` is unset: run
      `alembic upgrade head` against the service database and assert the empty
      foundation revision applies and `alembic_version` exists.
    - _Requirements: 5.4, 6.2_

- [x] 2. Clone the skeleton into candidate-service (:8002)
  - [x] 2.1 Create candidate-service from the reference shape
    - Reproduce the identity-service structure specialized for candidate:
      `app/` packages, `create_app()`, `core/config.py`
      (`service_name = "candidate-service"`), `db/base.py` + `db/session.py`,
      `api/health.py` + `api/router.py` (health only), empty
      `services/clients/models/schemas`, `pyproject.toml`
      (`name = "candidate-service"`, no `shared/` path dep), `.env.example`,
      `alembic.ini` + `alembic/` with an empty foundation revision, and a
      `Dockerfile` with `EXPOSE 8002` / `--port 8002`.
    - _Requirements: 2.1, 2.3, 3.1, 3.2, 3.3, 4.1, 4.2, 4.4, 6.1, 6.2, 7.1, 7.2, 8.1, 8.2, 8.3, 8.4, 8.5, 11.1, 11.2, 14.1, 14.3_

  - [x] 2.2 Add candidate-service tests
    - Add `tests/` mirroring `app/` with the ASGI conftest fixture, the
      `/health/live` unit test (dummy `DATABASE_URL`, no DB connection), the
      config fail-fast unit test, and integration tests (`/health/ready`, Alembic
      upgrade head) marked and skipped without `DATABASE_URL`.
    - _Requirements: 5.1, 5.2, 5.3, 5.4, 4.4, 8.1, 8.3, 8.4, 8.5, 6.2_

- [x] 3. Clone the skeleton into job-service (:8003)
  - [x] 3.1 Create job-service from the reference shape
    - Reproduce the reference structure specialized for job
      (`service_name = "job-service"`, `name = "job-service"`, EXPOSE/`--port`
      8003, empty foundation Alembic revision, no `shared/` path dep, health-only
      router).
    - _Requirements: 2.1, 2.3, 3.1, 3.2, 3.3, 4.1, 4.2, 4.4, 6.1, 6.2, 7.1, 7.2, 8.1, 8.2, 8.3, 8.4, 8.5, 11.1, 11.2, 14.1, 14.3_

  - [x] 3.2 Add job-service tests
    - Add `tests/` mirroring `app/` with the ASGI conftest fixture, the
      `/health/live` unit test (dummy `DATABASE_URL`, no DB connection), the
      config fail-fast unit test, and integration tests (`/health/ready`, Alembic
      upgrade head) marked and skipped without `DATABASE_URL`.
    - _Requirements: 5.1, 5.2, 5.3, 5.4, 4.4, 8.1, 8.3, 8.4, 8.5, 6.2_

- [x] 4. Clone the skeleton into application-service (:8004)
  - [x] 4.1 Create application-service from the reference shape
    - Reproduce the reference structure specialized for application
      (`service_name = "application-service"`, `name = "application-service"`,
      EXPOSE/`--port` 8004, empty foundation Alembic revision, no `shared/` path
      dep, health-only router).
    - _Requirements: 2.1, 2.3, 3.1, 3.2, 3.3, 4.1, 4.2, 4.4, 6.1, 6.2, 7.1, 7.2, 8.1, 8.2, 8.3, 8.4, 8.5, 11.1, 11.2, 14.1, 14.3_

  - [x] 4.2 Add application-service tests
    - Add `tests/` mirroring `app/` with the ASGI conftest fixture, the
      `/health/live` unit test (dummy `DATABASE_URL`, no DB connection), the
      config fail-fast unit test, and integration tests (`/health/ready`, Alembic
      upgrade head) marked and skipped without `DATABASE_URL`.
    - _Requirements: 5.1, 5.2, 5.3, 5.4, 4.4, 8.1, 8.3, 8.4, 8.5, 6.2_

- [x] 5. Clone the skeleton into ai-matching-service (:8005)
  - [x] 5.1 Create ai-matching-service from the reference shape
    - Reproduce the reference structure specialized for ai-matching
      (`service_name = "ai-matching-service"`, `name = "ai-matching-service"`,
      EXPOSE/`--port` 8005, no `shared/` path dep, health-only router).
    - Add the empty foundation Alembic revision that does NOT create the `vector`
      extension (extension ownership belongs to the local Postgres bootstrap).
    - _Requirements: 2.1, 2.3, 3.1, 3.2, 3.3, 4.1, 4.2, 4.4, 6.1, 6.2, 7.1, 7.2, 8.1, 8.2, 8.3, 8.4, 8.5, 11.1, 11.2, 14.1, 14.3_

  - [x] 5.2 Add ai-matching-service tests
    - Add `tests/` mirroring `app/` with the ASGI conftest fixture, the
      `/health/live` unit test (dummy `DATABASE_URL`, no DB connection), the
      config fail-fast unit test, and integration tests (`/health/ready`, Alembic
      upgrade head, with the foundation revision NOT creating the extension)
      marked and skipped without `DATABASE_URL`.
    - _Requirements: 5.1, 5.2, 5.3, 5.4, 4.4, 8.1, 8.3, 8.4, 8.5, 6.2_

- [x] 6. Document the typed-client convention in each service
  - Add a module docstring/README in each service's `app/clients/` documenting
    the rule: a later synchronous cross-service call MUST be a typed client here
    consuming the target service's OpenAPI contract; never inline HTTP in routers
    or business logic; a service never calls its own HTTP API. Create NO concrete
    clients.
  - _Requirements: 11.1, 11.2, 11.3, 11.4, 11.5_

- [x] 7. Add the reserved backend/shared/ placeholder
  - Create `backend/shared/` containing only a `README.md` that documents the
    boundary: genuinely cross-cutting technical utilities only, never another
    service's domain entities, ORM models, repositories, business logic or
    internal schemas; nothing depends on it and no service declares a uv path
    dependency on it.
  - _Requirements: 2.6, 14.1_

- [x] 8. Checkpoint - per-service checks green
  - Ensure the Backend Check Chain passes for all five services and all
    non-optional tests pass; ask the user if questions arise.

- [x] 9. Provision the local Docker Compose Postgres bootstrap
  - [x] 9.1 Configure docker-compose.yml for pgvector Postgres 17
    - Update root `docker-compose.yml` to run a single `pgvector/pgvector:pg17`
      service on `5432`, keeping the existing named volume and `pg_isready`
      healthcheck, and mount an init script into
      `/docker-entrypoint-initdb.d/`.
    - _Requirements: 9.1, 9.2_

  - [x] 9.2 Write the database/role bootstrap init script
    - Add an init script that, on first startup, creates the five databases
      (`identity`, `candidate`, `job`, `application`, `ai_matching`) and five
      restricted login roles (`identity_svc`, `candidate_svc`, `job_svc`,
      `application_svc`, `ai_matching_svc`), each `GRANT CONNECT` only on its own
      database with `CONNECT` `REVOKE`d from every other service's database and
      from `PUBLIC`. Create the `vector` extension ONLY in `ai_matching`. Emit
      clear success/failure log lines for each step.
    - _Requirements: 9.3, 9.4, 10.1, 10.2, 10.3, 10.4_

  - [ ]* 9.3 Write database-isolation integration test
    - Marked integration and skipped when the DB is unavailable: connecting with
      a service's `<service>_svc` credentials to its own database succeeds, while
      connecting to another service's database is denied by PostgreSQL.
    - _Requirements: 10.3, 10.4_

  - [ ]* 9.4 Write pgvector-presence integration test
    - Marked integration and skipped when the DB is unavailable: assert the
      `vector` extension exists in `ai_matching` and is absent from the other
      four databases.
    - _Requirements: 9.1_

- [x] 10. Migrate the frontend from pnpm to npm
  - [x] 10.1 Remove pnpm and make package-lock.json the source of truth
    - Delete `frontend/pnpm-lock.yaml`, remove the `packageManager` pnpm field
      from `frontend/package.json` (keep `engines.node >= 22`), and ensure the
      committed `frontend/package-lock.json` is present and authoritative.
    - _Requirements: 1.1, 1.2_

  - [x] 10.2 Configure the path-based Vite dev proxy
    - Update `frontend/vite.config.ts` `server.proxy` with five entries
      (`changeOrigin: true`): `/api/identity`→`http://localhost:8001`,
      `/api/candidates`→`8002`, `/api/jobs`→`8003`, `/api/applications`→`8004`,
      `/api/ai`→`8005`.
    - _Requirements: 1.1_

  - [ ]* 10.3 Verify the Frontend Command Chain under npm
    - Run `npm install` then `npm run lint && npm run format:check &&
      npm run typecheck && npm run test && npm run build` in `frontend/` and
      confirm every step passes in order.
    - _Requirements: 1.3, 1.5_

- [x] 11. Restructure CI for per-service backend and npm frontend
  - [x] 11.1 Add path-filtered change detection and per-service backend matrix
    - Restructure `.github/workflows/ci.yml` with a `changes` job (path filter
      per service directory plus `backend/shared/**` and repo-wide backend
      tooling) and a `backend` job that runs the Backend Check Chain per changed
      service from its own directory (setup-uv, per-service
      `cache-dependency-glob`). A change to `backend/shared/**` or repo-wide
      backend tooling fans the matrix out to all five services. Remove any single
      `backend/app` target. Any failing step fails CI.
    - _Requirements: 12.1, 12.2, 12.3, 12.6, 12.7_

  - [x] 11.2 Switch the frontend CI job to npm and keep the specs job
    - Update the `frontend` job to use `actions/setup-node` with npm cache keyed
      on `frontend/package-lock.json`, run `npm ci`, then the Frontend Command
      Chain; a failing step (including missing `package-lock.json` on `npm ci`)
      fails CI. Keep the existing `specs` job unchanged.
    - _Requirements: 1.4, 1.6, 12.4, 12.6_

- [x] 12. Update pre-commit for per-service ruff and npm frontend
  - Update `.pre-commit-config.yaml` to keep hygiene hooks, scope backend ruff
    hooks per changed service (via per-service `files:` patterns), switch
    frontend prettier/eslint hooks to npm, and drop `pnpm-lock.yaml` handling in
    favor of ignoring `package-lock.json` and `dist/`.
  - _Requirements: 1.2, 12.5_

- [x] 13. Checkpoint - foundation verification before legacy removal
  - Ensure all non-optional tests pass; confirm each service's Backend Check
    Chain is green, each Docker image builds from its own directory and serves
    `/health/live`, `/health/ready` passes against the local DB, database
    isolation holds, the Frontend Command Chain is green under npm, and CI is
    green. Ask the user if questions arise.

- [ ]* 14. Docker build-and-run smoke verification per service
  - For each of the five services, build the image from its own directory (no
    sibling or `shared/` path in context) and run it, asserting the container
    responds on `/health/live`.
  - _Requirements: 7.1, 7.2, 7.3_

- [x] 15. Remove the legacy backend scaffold after verification
  - [x] 15.1 Verify migrated foundation behavior across the five services
    - Confirm the verification gate holds (all five services' checks green,
      images build and serve `/health/live`, `/health/ready` green, isolation
      holds, frontend chain green, CI green) so the legacy tree is safe to
      remove; if verification fails, retain the legacy scaffold.
    - _Requirements: 13.1, 13.4_

  - [x] 15.2 Delete the legacy backend/app/ tree and its root-level scaffold
    - Only after 15.1 succeeds, remove `backend/app/`, `backend/pyproject.toml`,
      `backend/alembic/`, `backend/Dockerfile` and `backend/tests/`. No new
      product features are added to `backend/app/` at any point; the removal is
      reversible via git.
    - _Requirements: 13.2, 13.3_

## Notes

- Tasks marked with `*` are optional (integration/smoke tests and the frontend
  chain verification) and can be skipped for a faster MVP; core scaffolding and
  the unit `/health/live` test are not optional.
- Each task references the specific requirement clauses it satisfies for
  traceability.
- Property-based testing does not apply to this feature (the design includes no
  Correctness Properties section); verification is by unit, integration, smoke
  and build/CI checks.
- Ordering is deliberate: the identity-service reference skeleton (task 1) is
  built first, the other four services are cloned from it (tasks 2–5), then
  cross-cutting infrastructure (Compose, frontend, CI, pre-commit) builds on the
  existing service directories, and the legacy removal is strictly last and
  reversible via git.
- Hard constraints honored throughout: exactly five services (no sixth), no
  Kafka/broker, no direct cross-service DB access, no cross-service internal
  imports, concrete clients deferred, and no AWS/Terraform/ECS/RDS provisioning.

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1"] },
    { "id": 1, "tasks": ["1.2", "1.3"] },
    { "id": 2, "tasks": ["1.4", "1.5", "1.6", "1.7", "1.8"] },
    { "id": 3, "tasks": ["1.9", "1.10", "1.11", "1.12"] },
    { "id": 4, "tasks": ["2.1", "3.1", "4.1", "5.1"] },
    { "id": 5, "tasks": ["2.2", "3.2", "4.2", "5.2", "6", "7"] },
    { "id": 6, "tasks": ["9.1", "10.1", "10.2"] },
    { "id": 7, "tasks": ["9.2", "10.3", "11.1", "11.2", "12"] },
    { "id": 8, "tasks": ["9.3", "9.4", "14"] },
    { "id": 9, "tasks": ["15.1"] },
    { "id": 10, "tasks": ["15.2"] }
  ]
}
```
