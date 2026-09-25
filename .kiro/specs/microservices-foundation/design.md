# Design Document

**Status:** approved (2026-09-24)

## Overview

This design establishes the architectural and repository foundation for Hasoub
Talent Bridge: a domain-oriented monorepo of five independently runnable
FastAPI microservices under `backend/services/`, a frontend migrated from pnpm
to npm, per-service tooling and Docker, standard health endpoints, service-owned
database and schema isolation, per-service Alembic conventions, the typed
`app/clients/` cross-service convention, and updated CI and pre-commit. It
delivers **no product-domain functionality** (Requirement 14): the only HTTP
surface any service exposes at foundation is `GET /health/live` and
`GET /health/ready`.

The design reuses the concrete, working patterns already present in the legacy
`backend/app/` scaffold — `create_app()` factory
(`backend/app/main.py`), `pydantic-settings` config (`backend/app/core/config.py`),
async engine/session factory (`backend/app/db/session.py`), the async Alembic
`env.py` that reads `Settings.database_url` (`backend/alembic/env.py`), the
multi-stage uv Dockerfile (`backend/Dockerfile`), and the ASGI-transport pytest
fixture (`backend/tests/conftest.py`). Rather than inventing new patterns, each
of the five services is a copy of that shape, specialized to its own name, port,
database and credentials. The legacy tree is retained until the five services
verifiably reproduce its foundation behavior, then removed (Requirement 13).

The five services are, and remain, exactly: `identity-service`,
`candidate-service`, `job-service`, `application-service`, `ai-matching-service`
(Requirements 2.1, 2.2, 14). No sixth service, no message broker (Requirement
14.4), no direct cross-service database access (Requirement 10.4), and no
service imports another service's internals (Requirement 2.6).

### Decisions made between alternatives

- **Database isolation: separate logical databases (not shared-instance schemas).**
  Options were (a) one database with a schema per service and (b) one PostgreSQL
  instance with a separate database per service. Requirement 10.4 demands that a
  connection using one service's credentials be *denied* access to another
  service's owned data. Separate databases plus `REVOKE CONNECT` gives a hard,
  connection-level boundary enforced by PostgreSQL itself, which is simpler to
  reason about and to reproduce later on RDS than schema-level `search_path` and
  per-schema grants. Chosen: one shared local instance, five databases
  (`identity`, `candidate`, `job`, `application`, `ai_matching`), each with its
  own restricted login role. Each database carries its own `alembic_version`
  table, which also satisfies migration-history isolation (Requirement 6.3).

- **Per-service ports: service N → 800N.** `identity 8001, candidate 8002,
  job 8003, application 8004, ai-matching 8005`. Leaves `8000` (legacy default)
  and `5173` (Vite) free during the migration window. Simple, memorable, no
  collisions (Requirements 2.5, 9.2).

- **Local frontend routing: path-based Vite dev proxy (not a single-target
  proxy).** The frontend keeps one local origin and routes stable `/api/<domain>`
  prefixes to each service port. This preserves the single-public-origin contract
  from steering while letting the SPA call all five services locally. It is a
  **local-development convention only** and does not decide production ingress
  (ALB path routing vs API gateway), which stays deferred to `infra-baseline`.

- **`backend/shared/` is reserved and unused.** No service declares a uv path
  dependency on it and nothing depends on it at runtime. This keeps every service
  Docker build context self-contained (Requirement 7.2) and avoids coupling
  services through shared domain code. It exists as a near-empty placeholder for
  genuinely cross-cutting *technical* code introduced by later specs.

- **pgvector extension ownership: local Postgres bootstrap owns it, in the
  `ai_matching` database only.** The container init script creates the `vector`
  extension in `ai_matching`. The ai-matching-service foundation Alembic
  migration stays empty and does **not** create the extension. Production
  extension provisioning belongs to `infra-baseline`.

## Architecture

```mermaid
graph TD
    subgraph Frontend["frontend/ (React 19 + Vite, npm)"]
        SPA[SPA code calls /api/&lt;domain&gt;]
        Proxy[Vite dev proxy - path-based]
        SPA --> Proxy
    end

    subgraph Services["backend/services/ (five independent FastAPI apps)"]
        ID[identity-service :8001]
        CA[candidate-service :8002]
        JO[job-service :8003]
        AP[application-service :8004]
        AI[ai-matching-service :8005]
    end

    Shared[backend/shared/ - reserved, empty, nothing depends on it]

    subgraph DB["PostgreSQL 17 + pgvector :5432 (docker compose)"]
        DID[(identity)]
        DCA[(candidate)]
        DJO[(job)]
        DAP[(application)]
        DAI[(ai_matching + vector ext)]
    end

    Proxy -->|/api/identity| ID
    Proxy -->|/api/candidates| CA
    Proxy -->|/api/jobs| JO
    Proxy -->|/api/applications| AP
    Proxy -->|/api/ai| AI

    ID -->|role identity_svc| DID
    CA -->|role candidate_svc| DCA
    JO -->|role job_svc| DJO
    AP -->|role application_svc| DAP
    AI -->|role ai_matching_svc| DAI
```

Each service is a self-contained FastAPI application with its own dependencies,
migrations, tests, Dockerfile and configuration. Services do not talk to each
other at foundation; the typed-client convention (`app/clients/`) is established
as a directory and a documented pattern, with **no concrete clients created**
(Requirement 11.2). Cross-service synchronous calls, when a later spec needs
them, go through a typed client consuming the target's published REST/OpenAPI
contract (Requirement 11.3); asynchronous work uses SQS where a spec specifies
it; Kafka and other brokers are excluded (Requirement 14.4).

### Repository layout

```
hasoub-talent-bridge/
├── docker-compose.yml            # Postgres 17 + pgvector, five databases, five roles
├── .pre-commit-config.yaml       # frontend (npm) + per-service backend hooks
├── .github/workflows/ci.yml      # path-filtered matrix over five services + npm frontend
├── frontend/                     # npm; package-lock.json; path-based Vite proxy
└── backend/
    ├── shared/                   # RESERVED, empty placeholder; nothing depends on it
    │   └── README.md             # documents the boundary
    └── services/
        ├── identity-service/
        ├── candidate-service/
        ├── job-service/
        ├── application-service/
        └── ai-matching-service/
```

### Per-service internal structure (identical for all five)

```
backend/services/<service>/
├── app/
│   ├── __init__.py
│   ├── main.py                   # create_app() -> FastAPI; mounts health router only
│   ├── api/
│   │   ├── __init__.py
│   │   ├── router.py             # aggregates routers; foundation = health only
│   │   └── health.py             # /health/live and /health/ready
│   ├── core/
│   │   ├── __init__.py
│   │   └── config.py             # pydantic-settings Settings + get_settings()
│   ├── services/                 # business logic (empty at foundation; no FastAPI imports)
│   │   └── __init__.py
│   ├── clients/                  # typed outbound clients (empty at foundation)
│   │   └── __init__.py
│   ├── models/                   # SQLAlchemy models (empty at foundation)
│   │   └── __init__.py
│   ├── schemas/                  # Pydantic schemas (empty at foundation)
│   │   └── __init__.py
│   └── db/
│       ├── __init__.py
│       ├── base.py               # DeclarativeBase
│       └── session.py            # async engine + sessionmaker + get_session
├── alembic/
│   ├── env.py                    # async, reads Settings.database_url
│   ├── script.py.mako
│   └── versions/
│       └── <ts>_foundation.py    # empty foundation revision (no schema ops)
├── alembic.ini
├── tests/
│   ├── __init__.py
│   ├── conftest.py               # ASGI-transport AsyncClient fixture
│   ├── api/
│   │   └── test_health.py        # live (unit) + ready (integration)
│   └── core/
│       └── test_config.py        # missing-key fail-fast (unit)
├── pyproject.toml                # this service's deps (uv), package = false
├── Dockerfile                    # multi-stage uv builder -> python:3.12-slim runtime
├── .env.example                  # documents every key this service reads
└── README.md
```

This satisfies Requirements 3.1, 3.2 (structure), 5.1 (tests mirror `app/`),
6.1 (own Alembic history + `alembic.ini`), 7.1 (own Dockerfile), and keeps the
service self-contained for independent build (Requirement 7.2).

## Components and Interfaces

### Application factory — `app/main.py`

- **Responsibility:** build and return the FastAPI app; mount only the health router.
- **Location:** `backend/services/<service>/app/main.py`
- **Interface:**

```python
def create_app() -> FastAPI: ...
app = create_app()   # module-level ASGI target for `uvicorn app.main:app`
```

- **Depends on:** `app.api.router`, `app.core.config`.
- **Notes:** `create_app()` is mandatory in every service (Requirement 2.3). App
  `title`/`version` differ per service; foundation mounts the health router at
  prefix `/health` and nothing else (Requirement 14.3). Reuses the legacy
  `create_app()` shape verbatim in structure.

### API router — `app/api/router.py`

- **Responsibility:** aggregate this service's routers; at foundation, only health.
- **Location:** `backend/services/<service>/app/api/router.py`
- **Interface:**

```python
api_router: APIRouter          # includes health.router at prefix "/health"
```

- **Depends on:** `app.api.health`.

### Health router — `app/api/health.py`

- **Responsibility:** expose liveness and readiness (Requirement 8).
- **Location:** `backend/services/<service>/app/api/health.py`
- **Interface:**

```python
router: APIRouter

@router.get("/live")
async def live() -> dict[str, str]: ...          # always 200 while process up; NO dependency check

@router.get("/ready")
async def ready(session: AsyncSession = Depends(get_session)) -> Response: ...
    # runs `SELECT 1`; 200 when DB reachable, 503 when not
```

- **Depends on:** `app.db.session.get_session` (for `/ready` only).
- **Notes (Requirement 8):** `/health/live` performs no dependency checks and
  returns 200 whenever the process is running (8.1, 8.3). `/health/ready`
  executes `SELECT 1` and returns 200 when the database is reachable (8.2, 8.4)
  and a non-2xx status (503) when it is not (8.5). Mounted under `/health`, so the
  public paths are `GET /health/live` and `GET /health/ready`.

### Settings — `app/core/config.py`

- **Responsibility:** load configuration from environment; fail fast when a
  required key is missing (Requirement 4).
- **Location:** `backend/services/<service>/app/core/config.py`
- **Interface:**

```python
class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")
    database_url: str            # REQUIRED — no default (fail-fast)
    app_env: str = "dev"
    service_name: str = "<service>"

def get_settings() -> Settings: ...   # lru_cache
```

- **Notes:** Unlike the legacy config, `database_url` has **no default**. A
  missing value raises a Pydantic `ValidationError` at construction that names
  the missing field, so startup fails identifying the key (Requirement 4.4).
  Every key here appears in that service's `.env.example` (Requirements 4.2, 4.5).

### Database session — `app/db/session.py` and `app/db/base.py`

- **Responsibility:** provide the async engine, sessionmaker, `get_session`
  dependency, and the declarative `Base` for models/migrations.
- **Location:** `backend/services/<service>/app/db/`
- **Interface:**

```python
# base.py
class Base(DeclarativeBase): ...

# session.py
def get_engine() -> AsyncEngine: ...                       # lru_cache, pool_pre_ping=True
def get_sessionmaker() -> async_sessionmaker[AsyncSession]: ...
async def get_session() -> AsyncIterator[AsyncSession]: ...
```

- **Depends on:** `app.core.config.get_settings`. Reuses the legacy pattern.

### Typed client convention — `app/clients/`

- **Responsibility:** hold typed outbound HTTP clients for cross-service and
  external calls (Requirement 11).
- **Location:** `backend/services/<service>/app/clients/`
- **Interface at foundation:** empty package (`__init__.py` only). **No concrete
  clients** are created because no real cross-service dependency exists yet
  (Requirement 11.2). The `README`/module docstring documents the rule: a later
  synchronous cross-service call MUST be a typed client here consuming the target
  service's OpenAPI contract (11.3), never inline HTTP in routers or business
  logic (11.4), and a service never calls its own HTTP API (11.5).

### Alembic — `alembic/` + `alembic.ini`

- **Responsibility:** per-service migration history against that service's own
  database (Requirement 6).
- **Location:** `backend/services/<service>/alembic/`, `.../alembic.ini`
- **Interface:** `uv run alembic upgrade head` applies only this service's
  revisions to this service's database. `env.py` reuses the legacy async pattern
  and sets `sqlalchemy.url` from `Settings.database_url`. The foundation revision
  is **empty** (no `create_table`, and — for ai-matching-service — no
  `CREATE EXTENSION`); it exists only to establish `alembic_version` and prove the
  chain runs (Requirements 6.2, and Correction 3).

### Frontend — Vite dev proxy (`frontend/vite.config.ts`)

- **Responsibility:** route stable `/api/<domain>` prefixes to the five local
  service ports while presenting one origin to SPA code.
- **Location:** `frontend/vite.config.ts` (`server.proxy`)
- **Interface (local development only):**

| Path prefix          | Target                   | Service              |
|----------------------|--------------------------|----------------------|
| `/api/identity`      | `http://localhost:8001`  | identity-service     |
| `/api/candidates`    | `http://localhost:8002`  | candidate-service    |
| `/api/jobs`          | `http://localhost:8003`  | job-service          |
| `/api/applications`  | `http://localhost:8004`  | application-service  |
| `/api/ai`            | `http://localhost:8005`  | ai-matching-service  |

- **Notes:** Each is a distinct `server.proxy` entry with `changeOrigin: true`
  and a `rewrite` that strips the `/api/<domain>` prefix, so
  `/api/candidates/health/live` reaches candidate-service as `/health/live`
  (services mount their routes at the root). *Clarified during task 10.2
  (2026-09-26): the prefix strip was implied by the sequence diagram below but
  not stated; production ingress must strip the prefix the same way.*
  This is a **local-development routing convention only**; it does not choose
  production ingress (ALB path routing vs API gateway), which remains deferred to
  `infra-baseline`. SPA code calls `/api/<domain>` paths in every environment, so
  the single-public-origin contract holds.

## Data Models

At foundation there are **no application data models** (Requirement 14.2): no
tables, no ORM models, no Pydantic domain schemas. The only "data models" are the
runtime configuration model and the database/credential topology.

### Configuration model (per service)

```python
class Settings(BaseSettings):
    database_url: str            # required; asyncpg URL to THIS service's database
    app_env: str = "dev"
    service_name: str = "<service>"
```

Validation/invariants: `database_url` must be present or construction fails with
the key named (Requirement 4.4). No secret values are committed; `.env.example`
documents keys with placeholder values only (Requirements 4.3, NFR 3).

### Database and credential topology (local, one shared instance)

| Service              | Database      | Login role         | pgvector |
|----------------------|---------------|--------------------|----------|
| identity-service     | `identity`    | `identity_svc`     | no       |
| candidate-service    | `candidate`   | `candidate_svc`    | no       |
| job-service          | `job`         | `job_svc`          | no       |
| application-service  | `application` | `application_svc`  | no       |
| ai-matching-service  | `ai_matching` | `ai_matching_svc`  | yes      |

Isolation invariants (Requirement 10):

- Each service owns exactly one logical database and one restricted login role
  (10.1, 10.2).
- Each role is `GRANT`ed `CONNECT` only on its own database; `CONNECT` is
  `REVOKE`d from every other service's database (and from `PUBLIC`). A connection
  with one service's role therefore cannot even connect to another service's
  database, so it cannot read or write that data (10.3, 10.4).
- Each database has its own `alembic_version` table, isolating migration history
  (Requirement 6.3).

### Local Postgres bootstrap (`docker compose` init)

The `pgvector/pgvector:pg17` container runs an init script (mounted into
`/docker-entrypoint-initdb.d/`) that, on first startup with an empty data volume:

1. Creates the five databases and five login roles with restricted grants as above.
2. Creates the `vector` extension **only** in the `ai_matching` database
   (Correction 3). No other database gets the extension; no application migration
   creates it.
3. Emits clear log lines for each step so a failure to enable `vector` surfaces
   in the container startup logs (Requirement 9.4).

```mermaid
graph LR
    Init[init script] --> R[create 5 roles + 5 databases + restricted grants]
    Init --> V["CREATE EXTENSION vector in ai_matching only"]
    V --> Log[log success/failure to container stdout]
```

Production database, roles and extension provisioning are out of scope here and
belong to `infra-baseline`.

## Sequence / Data Flow

### Readiness check

```mermaid
sequenceDiagram
    participant O as Orchestrator/LB
    participant S as Service
    participant D as Service DB
    O->>S: GET /health/ready
    S->>D: SELECT 1
    alt DB reachable
        D-->>S: 1
        S-->>O: 200
    else DB unavailable
        S-->>O: 503
    end
```

### Local frontend call routing

```mermaid
sequenceDiagram
    participant B as Browser (SPA)
    participant V as Vite dev server (5173)
    participant C as candidate-service (8002)
    B->>V: GET /api/candidates/...
    V->>C: proxied to http://localhost:8002/...
    C-->>V: response
    V-->>B: response
```

## Error Handling

| Situation | Detection | Response | Requirement |
|-----------|-----------|----------|-------------|
| Required env var (`DATABASE_URL`) missing at startup | Pydantic `Settings()` construction | Process fails to start; `ValidationError` names the missing field | 4.4 |
| Service DB unreachable | `SELECT 1` in `/health/ready` raises | `/health/ready` returns 503 (non-2xx) | 8.5 |
| Liveness while process up | n/a (no dependency call) | `/health/live` returns 200 | 8.1, 8.3 |
| `frontend/package-lock.json` absent when `npm ci` runs | `npm ci` exits non-zero | CI frontend job fails | 1.6 |
| Backend Check Chain step fails for an affected service | Non-zero exit of ruff/mypy/pytest | CI matrix job for that service fails | 12.6 |
| pgvector extension cannot be enabled locally | init script step fails | Failure written to container startup logs | 9.4 |
| A migration/query touches another service's data | Role lacks `CONNECT` on that database | PostgreSQL denies the connection | 10.4 |
| Service image built without its own source only | Build context is the service dir | Build fails if it references sibling/shared paths (it must not) | 7.2 |

## Testing Strategy

Property-based testing does **not** apply to this feature and no Correctness
Properties section is included. The foundation is infrastructure and scaffolding
— repository layout, Dockerfiles, CI configuration, environment/config
validation, database provisioning, and health endpoints. There is no pure
function with a meaningful "for all inputs X, property P(X) holds" statement to
verify; behavior does not vary meaningfully with generated input, and the
valuable checks are configuration/smoke and integration checks. Per the workflow
guidance (IaC/config/side-effect operations), these are covered by unit,
integration, smoke, and build tests instead.

### Unit tests (no database — Requirement 5.3)

- **`/health/live` returns 200 without touching the DB.** Because
  `DATABASE_URL` is required configuration, the test supplies a valid **dummy**
  database URL via environment/monkeypatch so `Settings` validation passes, then
  asserts `GET /health/live` returns 200. The test MUST NOT open any database
  connection — `/health/live` performs no dependency checks (Correction 4;
  Requirements 8.1, 8.3, 5.3). Uses the ASGI-transport `AsyncClient` fixture from
  `tests/conftest.py`.
- **Config fail-fast.** With `DATABASE_URL` unset, constructing `Settings`
  raises a `ValidationError` naming `database_url` (Requirement 4.4).

### Integration tests (require a database — Requirement 5.4)

- **`/health/ready` reachability.** Marked as integration and **skipped when
  `DATABASE_URL` is unset** (or no DB is available). When a database is
  reachable, `GET /health/ready` returns 200; the negative case (unreachable DB
  → 503) is exercised where feasible (Requirements 8.4, 8.5, 5.4).
- **Alembic chain.** `uv run alembic upgrade head` runs the empty foundation
  revision against the service's database and creates `alembic_version`
  (Requirement 6.2). Marked integration; skipped without `DATABASE_URL`.

### Database-isolation tests (integration)

- Connecting with `<service>_svc` credentials to its own database succeeds;
  attempting to connect to another service's database is denied by PostgreSQL
  (Requirements 10.3, 10.4). Skipped when no DB is available.

### pgvector bootstrap test (integration)

- The `vector` extension is present in `ai_matching` and absent from the other
  four databases (Correction 3; Requirement 9.1).

### Docker-build tests (smoke)

- Each service image builds from **its own directory** with no sibling or
  `shared/` path in the build context (Requirements 7.1, 7.2). Running the image
  starts the service and it responds on `/health/live` (Requirement 7.3).

### Frontend tests (npm)

- The Frontend Command Chain
  (`npm run lint && npm run format:check && npm run typecheck && npm run test && npm run build`)
  runs green under npm (Requirements 1.3, 1.5). `npm ci` installs from the
  committed `package-lock.json` (Requirements 1.1, 1.4) and there is no
  `pnpm-lock.yaml` (Requirement 1.2).

### CI verification (Requirement 12)

- A change isolated to one service runs only that service's Backend Check Chain
  (12.1). A change to `backend/shared/**` or repo-wide backend tooling fans out
  to all five (12.2, 12.3). The frontend job uses `npm ci` + the Frontend Command
  Chain (12.4). Any failing check fails CI (12.6, 1.6). There is no single
  `backend/app` target (12.7). The existing `specs` job is retained.

### Test configuration conventions

- pytest `asyncio_mode = "auto"` and a `tests/` layout mirroring `app/`
  (Requirement 5.1), reusing the legacy `conftest.py` ASGI fixture. Integration
  tests use a marker (e.g. `@pytest.mark.integration`) and a
  `skipif not os.getenv("DATABASE_URL")` guard (Requirement 5.4).

## Per-service tooling and build

### `pyproject.toml` (per service)

Each service copies the legacy `pyproject.toml` shape, specialized per service:
`name = "<service>"`, `requires-python = ">=3.12,<3.13"` (NFR 1.3), runtime deps
`fastapi, uvicorn[standard], pydantic>=2, pydantic-settings, sqlalchemy[asyncio]>=2,
asyncpg, alembic`; dev group `pytest, pytest-asyncio, httpx, ruff, mypy,
asyncpg-stubs`; `[tool.uv] package = false`; ruff, `mypy strict`, and
`pytest asyncio_mode = "auto"` config identical to legacy. All dependencies are
permissively licensed; no AGPL (NFR 2). Async FastAPI + async SQLAlchemy
throughout (NFR 1.2). Each service has its own `uv.lock`.

### Python/uv dependency layout

Each service is an independent uv project resolved from its own `pyproject.toml`
and `uv.lock`. **No service declares a uv path dependency on `backend/shared/`**
and nothing depends on `backend/shared/` at runtime in this foundation
(Correction 2). This keeps each service's dependency graph and Docker build
context self-contained (Requirement 7.2). `backend/shared/` is reserved for
future cross-cutting technical code and is not wired into any service now.

### `Dockerfile` (per service)

Each service reuses the legacy multi-stage pattern (uv builder →
`python:3.12-slim` runtime), with two changes: the **build context is the
service's own directory** (no sibling services and no `shared/` in context —
Correction 2, Requirement 7.2), and `EXPOSE`/`--port` uses that service's port
(800N). Runtime `CMD` is `uvicorn app.main:app --host 0.0.0.0 --port 800N`. The
running image responds on the health endpoints (Requirement 7.3). Python is
pinned to 3.12 (NFR 1.3).

### `backend/shared/` boundaries

`backend/shared/` exists as a near-empty placeholder with a `README.md`
documenting its purpose: genuinely cross-cutting *technical* utilities,
observability and testing helpers, and stable protocol/contract utilities added
by later specs. **Nothing depends on it yet.** It must never contain another
service's domain entities, ORM models, repositories, business logic or internal
schemas, and services must not become coupled through shared domain code. It is
not vendored into any service image.

### Local ports

`identity 8001, candidate 8002, job 8003, application 8004, ai-matching 8005`.
Each service runs standalone via `uv run uvicorn app.main:app --reload --port
800N` without any other service running (Requirements 2.4, 2.5).

## Docker Compose topology

`docker-compose.yml` at the repo root runs a single `pgvector/pgvector:pg17`
service (as today) on `5432`, plus an init script that provisions the five
databases, five restricted roles, and the `vector` extension in `ai_matching`
only. The compose file keeps the existing volume and `pg_isready` healthcheck.
Services are run directly with uvicorn during development (not as compose
services) so each can be started/stopped independently; compose provides only the
shared PostgreSQL dependency (Requirements 9.1, 9.2, 9.3). Extension creation is a
**local bootstrap** concern, not an application migration (Correction 3).

## CI strategy

`.github/workflows/ci.yml` is restructured into:

- **`changes` (path filter):** detects which of the five service directories
  changed, and whether `backend/shared/**` or repo-wide backend tooling changed.
- **`backend` (matrix over the five services):** each changed service runs its
  Backend Check Chain (`uv run ruff check .`, `uv run ruff format --check .`,
  `uv run mypy .`, `uv run pytest`) from its own directory with `setup-uv` and a
  per-service `cache-dependency-glob`. A change to `backend/shared/**` or
  repo-wide backend tooling fans the matrix out to **all five** services
  (Requirements 12.1, 12.2, 12.3). No `backend/app` target remains (12.7).
- **`frontend`:** `actions/setup-node` with npm cache keyed on
  `frontend/package-lock.json`, `npm ci`, then the Frontend Command Chain
  (Requirements 12.4, 1.4).
- **`specs`:** retained unchanged.

Any failing step fails CI with a non-zero status (Requirements 12.6, 1.6).

## Pre-commit

`.pre-commit-config.yaml` keeps the standard hygiene hooks. Backend ruff hooks
run per changed service (e.g. via `uv run --project backend/services/<service>`
scoped by `files:` patterns per service directory) so formatting/lint run for the
service that changed; mypy stays in CI. Frontend prettier/eslint hooks switch to
npm (`npm exec` / `cd frontend && npm exec …`) and drop the `pnpm-lock.yaml`
exclusion in favor of ignoring `package-lock.json` and `dist/` (Requirements
12.5, 1.2).

## Frontend npm migration

- Remove `pnpm-lock.yaml`; ensure a committed `frontend/package-lock.json`
  (already present) is the source of truth (Requirements 1.1, 1.2).
- Remove the `packageManager: "pnpm@…"` field from `package.json`; keep
  `engines.node >= 22`.
- Update `vite.config.ts` `server.proxy` to the five path-based entries above.
- Update CI and pre-commit to npm; local installs use `npm install`, CI uses
  `npm ci` (Requirements 1.3, 1.4).
- Verify the Frontend Command Chain passes under npm (Requirement 1.5).

Any user-facing display string introduced here (none expected in this
foundation) would go through i18n keys in EN/AR/HE with RTL support (NFR 4);
this foundation adds no such strings.

## Safe legacy migration and rollback

Migration sequence (Requirement 13):

1. Create `backend/services/` with the five service skeletons and
   `backend/shared/` placeholder, reproducing the legacy foundation behavior
   (`create_app`, config, db session, health, Alembic, Docker, tests) in each
   service. The legacy `backend/app/` tree is **left in place** during this step
   (13.3, 13.4).
2. Update `docker-compose.yml`, `vite.config.ts`, `.pre-commit-config.yaml`,
   `.github/workflows/ci.yml`, and `frontend/package.json` for the new topology.
3. Verify: each service's Backend Check Chain passes; each Docker image builds and
   serves `/health/live`; `/health/ready` passes against the local DB; database
   isolation holds; the Frontend Command Chain passes under npm; CI is green
   (Requirement 13.1).
4. Only after verification succeeds, remove the legacy `backend/app/` tree (and
   its root-level `backend/pyproject.toml`, `backend/alembic/`, `backend/Dockerfile`,
   `backend/tests/`) (Requirement 13.2). *Clarified during task 15.2
   (2026-09-26): the other files that served only the legacy app
   (`backend/alembic.ini`, `backend/uv.lock`, `backend/.env.example`,
   `backend/.dockerignore`) are removed too, `backend/README.md` becomes an index
   of the five services, and `backend/.python-version` and `backend/.gitignore`
   are kept.*

Rollback/failure considerations: the change is reversible via git until the
legacy-removal commit lands; if any verification step fails, the legacy scaffold
is retained and the removal is deferred (Requirement 13.4). Each step is a
separate commit so a single revert restores the prior working state. No new
product features are added to `backend/app/` at any point (Requirement 13.3).

## Hard constraints honored

- No product-domain functionality; only health endpoints and scaffolding
  (Requirement 14.1, 14.2, 14.3).
- Exactly five services; no sixth (Requirements 2.1, 2.2).
- No Kafka or other broker (Requirement 14.4).
- No direct cross-service database access; roles cannot connect to another
  service's database (Requirement 10.4).
- Services never import another service's internals (Requirement 2.6).
- Concrete cross-service product clients deferred to the feature spec that needs
  them (Requirement 11.2).
- AWS provisioning out of scope; local/repository foundation only.

## Requirements Traceability

| Requirement | Design element(s) |
|-------------|-------------------|
| 1.1 | Frontend npm migration; `frontend/package-lock.json` present |
| 1.2 | Frontend npm migration; remove `pnpm-lock.yaml`; pre-commit ignores |
| 1.3 | Frontend npm migration; local `npm install` |
| 1.4 | CI strategy `frontend` job uses `npm ci` |
| 1.5 | Testing Strategy → Frontend tests (Frontend Command Chain) |
| 1.6 | Error Handling (missing lockfile → CI fail) |
| 2.1, 2.2 | Repository layout; Hard constraints (exactly five services) |
| 2.3 | Application factory `create_app()` |
| 2.4, 2.5 | Local ports; per-service run; Docker Compose topology |
| 2.6 | Hard constraints; `app/clients/` convention (no internal imports) |
| 3.1, 3.2 | Per-service internal structure |
| 3.3 | API router / `app/services/` (no FastAPI imports) |
| 3.4 | Typed client convention `app/clients/` |
| 3.5, NFR 1.1 | `pyproject.toml` mypy strict; type hints |
| 3.6 | CI strategy Backend Check Chain |
| 4.1, 4.2 | Settings component; per-service `.env.example` |
| 4.3, NFR 3 | Data Models (no committed secrets) |
| 4.4 | Settings fail-fast; Error Handling |
| 4.5 | `.env.example` completeness note |
| 5.1 | Per-service structure `tests/` mirrors `app/` |
| 5.2 | Testing Strategy (per-service pytest) |
| 5.3 | Unit tests (no DB); `/health/live` dummy-URL test |
| 5.4 | Integration tests skipped without `DATABASE_URL` |
| 6.1 | Alembic component (own history + `alembic.ini`) |
| 6.2 | Alembic empty foundation revision; integration test |
| 6.3 | Per-database `alembic_version` |
| 6.4 | DB isolation topology (no cross-schema migrations) |
| 7.1, 7.2 | Per-service `Dockerfile`; own-directory build context |
| 7.3 | Docker-build tests (serves health) |
| 8.1, 8.3 | Health router `/health/live` (no dependency check) |
| 8.2, 8.4, 8.5 | Health router `/health/ready` (`SELECT 1`, 200/503) |
| 9.1 | Docker Compose topology; pgvector in `ai_matching` |
| 9.2 | Docker Compose supports all five services |
| 9.3 | DB/credential topology (separate databases) |
| 9.4 | Local bootstrap logs extension failure; Error Handling |
| 10.1, 10.2 | DB/credential topology (database + role per service) |
| 10.3, 10.4 | Restricted grants; DB-isolation tests |
| 11.1 | Typed client convention (`app/clients/` established) |
| 11.2 | No concrete clients; Hard constraints |
| 11.3, 11.4, 11.5 | Typed client convention notes |
| 12.1, 12.2, 12.3 | CI strategy (path filter + matrix + fan-out) |
| 12.4 | CI strategy `frontend` job (npm) |
| 12.5 | Pre-commit (frontend + per-service backend) |
| 12.6 | CI strategy; Error Handling |
| 12.7 | CI strategy (no `backend/app` target) |
| 13.1, 13.4 | Safe legacy migration (verify, retain on failure) |
| 13.2 | Safe legacy migration (remove after verify) |
| 13.3 | Hard constraints (no new features in legacy) |
| 14.1, 14.2, 14.3 | Overview; Data Models (no domain models); Hard constraints |
| 14.4 | Hard constraints (no broker) |
| NFR 1.2 | Async FastAPI + async SQLAlchemy (`pyproject.toml`, db session) |
| NFR 1.3 | Python 3.12 pinned (`pyproject.toml`, Dockerfile) |
| NFR 2 | Permissive deps only; no AGPL |
| NFR 3 | Secrets out of repo; `.env.example` keys |
| NFR 4 | i18n note (no user-facing strings added here) |
