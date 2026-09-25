# Requirements Document

**Status:** approved (2026-09-24)

## Introduction

Hasoub Talent Bridge is moving from a legacy single-application backend scaffold
(`backend/app/`) and a pnpm-based frontend to the approved architecture: a
domain-oriented set of five independently runnable FastAPI microservices under
`backend/services/`, and an npm-based frontend. This spec establishes that
architectural and repository foundation and nothing more. It creates the
service skeletons, the common per-service structure, per-service tooling,
Docker, health endpoints, database isolation and migration conventions, the
typed cross-service client convention, and the updated CI and pre-commit
commands. It deliberately introduces no product-domain functionality
(no candidates, jobs, applications, matching, notes, threads or auth flows);
those arrive in later specs that depend on this foundation. The audience is the
HasoubLabs engineering team, who need a stable base to build features along
service-ownership lines with minimal collision.

> Note: The technology names referenced throughout this foundation spec (npm,
> FastAPI, SQLAlchemy, Alembic, PostgreSQL/pgvector, Docker, uv and similar) are
> inherited constraints from the already-approved steering architecture
> (`.kiro/steering/tech.md`, `.kiro/steering/structure.md`, `AGENTS.md`), not new
> technology decisions being made in this requirements phase.

## Glossary

- **Foundation**: The architectural and repository scaffolding delivered by this
  spec; explicitly excludes product-domain behavior.
- **Service**: One of the five independently runnable FastAPI applications:
  `identity-service`, `candidate-service`, `job-service`, `application-service`,
  `ai-matching-service`, each located under `backend/services/<service>/`.
- **Legacy Backend Scaffold**: The pre-existing single `backend/app/` tree from
  the previous monolithic scaffold, superseded by the five services.
- **Per-Service Structure**: The common internal layout of each service defined
  in `structure.md`: `app/` (with `main.py`, `api/`, `core/`, `services/`,
  `clients/`, `models/`, `schemas/`, `db/`), plus `alembic/`, `alembic.ini`,
  `tests/`, `pyproject.toml`, `Dockerfile` and `.env.example`.
- **Typed Client**: A typed outbound HTTP client placed in the calling service's
  `app/clients/`, used for cross-service synchronous REST calls against the
  target service's published REST/OpenAPI contract.
- **Owned Data**: The tables, schema, migration history and database credentials
  belonging to a single service; no other service may read or write them.
- **Health Endpoints**: The reserved `/health/live` (liveness) and
  `/health/ready` (readiness) HTTP endpoints on every service.
- **Frontend Command Chain**: The ordered frontend verification commands
  `npm run lint && npm run format:check && npm run typecheck && npm run test && npm run build`.
- **Backend Check Chain**: The per-service verification commands
  `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy .` and
  `uv run pytest`, run from that service's directory.
- **CI**: The GitHub Actions workflow(s) under `.github/workflows/`.
- **Pre-Commit**: The hook configuration in `.pre-commit-config.yaml`.

## Requirements

### Requirement 1: Frontend package manager migration to npm

**User Story:** As a frontend developer, I want the frontend to use npm with a
committed lockfile, so that local and CI installs are reproducible and the team
uses one package manager.

#### Acceptance Criteria

1. THE Frontend SHALL declare npm as its package manager and SHALL include a
   committed `package-lock.json` at `frontend/package-lock.json`.
2. THE Frontend SHALL NOT contain a `pnpm-lock.yaml` file.
3. WHEN a developer runs `npm install` in `frontend/` THEN THE Frontend SHALL
   install all declared dependencies from `package-lock.json` without error.
4. WHEN CI installs frontend dependencies THEN THE CI SHALL use `npm ci` against
   the committed `package-lock.json`.
5. WHEN a developer runs the Frontend Command Chain in `frontend/` THEN THE
   Frontend SHALL execute lint, format check, typecheck, test and build in that
   order and SHALL report success only if every step succeeds.
6. IF `frontend/package-lock.json` is absent when `npm ci` runs THEN THE CI
   SHALL fail with a non-zero exit status.

### Requirement 2: Five independently runnable service skeletons

**User Story:** As a backend developer, I want each domain to have its own
runnable FastAPI service skeleton, so that services can be developed, run and
deployed independently.

#### Acceptance Criteria

1. THE Backend SHALL provide exactly five service directories under
   `backend/services/`: `identity-service`, `candidate-service`, `job-service`,
   `application-service` and `ai-matching-service`.
2. THE Backend SHALL NOT introduce any backend service beyond those five.
3. THE Service SHALL define `create_app()` in `app/main.py` returning a
   FastAPI application.
4. WHEN a developer runs `uv run uvicorn app.main:app --reload` from a service
   directory THEN THE Service SHALL start and serve requests independently of
   the other services.
5. THE Backend SHALL allow each Service to run on its own port without requiring
   another Service to be running.
6. IF a Service imports another Service's ORM models, repositories, service
   layer or internal schemas THEN THE Foundation SHALL be considered
   non-compliant with this requirement.

### Requirement 3: Common per-service structure

**User Story:** As a backend developer, I want every service to follow the same
internal layout, so that I can navigate and contribute to any service the same
way.

#### Acceptance Criteria

1. THE Service SHALL contain an `app/` package with `main.py`, `api/`, `core/`,
   `services/`, `clients/`, `models/`, `schemas/` and `db/` subpackages.
2. THE Service SHALL contain `alembic/`, `alembic.ini`, `tests/`,
   `pyproject.toml`, `Dockerfile` and `.env.example`.
3. WHERE routing is defined THE Service SHALL place routers in `app/api/` and
   SHALL keep business logic in `app/services/` without FastAPI imports.
4. WHERE the Service performs an outbound call to another service or an external
   API THE Service SHALL place that call in a Typed Client under `app/clients/`.
5. THE Service SHALL define type hints on every function such that `uv run mypy .`
   passes in strict mode.
6. WHEN a developer runs the Backend Check Chain from a Service directory THEN
   THE Service SHALL report success only if ruff check, ruff format check, mypy
   and pytest all succeed.

### Requirement 4: Per-service configuration and secrets handling

**User Story:** As a backend developer, I want each service to read its
configuration from environment variables documented in its own `.env.example`,
so that no secrets live in the repository and every setting is discoverable.

#### Acceptance Criteria

1. THE Service SHALL load its configuration from environment variables.
2. THE Service SHALL provide a `.env.example` documenting every environment
   variable key the Service reads.
3. THE Service SHALL NOT contain committed secret values in source, configuration
   or `.env.example`.
4. IF a required environment variable is missing at startup THEN THE Service
   SHALL fail startup with an error identifying the missing variable by key name.
5. THE Foundation SHALL keep each Service's `.env.example` complete such that a
   Service reading a variable absent from its `.env.example` is treated as
   non-compliant.

### Requirement 5: Per-service test setup

**User Story:** As a backend developer, I want each service to have its own test
suite mirroring its source layout, so that I can verify a service in isolation.

#### Acceptance Criteria

1. THE Service SHALL contain a `tests/` directory whose structure mirrors
   `app/`.
2. WHEN a developer runs `uv run pytest` from a Service directory THEN THE
   Service SHALL execute that Service's tests independently of other services.
3. THE Service SHALL allow unit tests to run without a database connection.
4. WHERE a test requires a database THE Service SHALL mark that test as an
   integration test and SHALL skip it when `DATABASE_URL` is unset.

### Requirement 6: Per-service Alembic migration setup

**User Story:** As a backend developer, I want each service to own its own
Alembic history, so that migrations for one service never touch another
service's schema.

#### Acceptance Criteria

1. THE Service SHALL contain its own `alembic/` history and its own `alembic.ini`.
2. WHEN a developer runs `uv run alembic upgrade head` from a Service directory
   THEN THE Service SHALL apply only that Service's migrations, including an
   empty or foundation migration, against that Service's Owned Data.
3. THE Service SHALL keep its Alembic history separate from every other Service's
   Alembic history.
4. IF a Service's migration targets tables or a schema owned by another Service
   THEN THE Foundation SHALL be considered non-compliant with this requirement.

### Requirement 7: Independently buildable per-service Docker images

**User Story:** As a platform engineer, I want each service to build its own
container image, so that services can be built and deployed independently.

#### Acceptance Criteria

1. THE Service SHALL contain a `Dockerfile` that builds an image for that Service
   alone.
2. WHEN a developer builds a Service's Docker image from that Service's directory
   THEN THE build SHALL succeed without requiring another Service's source.
3. WHEN a Service's built image is run THEN THE Service SHALL start and respond
   on its Health Endpoints.

### Requirement 8: Standard health endpoints

**User Story:** As a platform engineer, I want every service to expose standard
liveness and readiness endpoints, so that orchestration and load balancing can
check service health uniformly.

#### Acceptance Criteria

1. THE Service SHALL expose a `GET /health/live` endpoint.
2. THE Service SHALL expose a `GET /health/ready` endpoint.
3. WHEN a running Service receives a request to `/health/live` THEN THE Service
   SHALL respond with an HTTP 200 status.
4. WHILE a Service's required dependencies are available THE Service SHALL
   respond to `/health/ready` with an HTTP 200 status.
5. IF a Service's required dependency is unavailable THEN THE Service SHALL
   respond to `/health/ready` with a non-2xx status.

### Requirement 9: Local development environment via Docker Compose

**User Story:** As a developer, I want a single command to bring up the local
development database, so that I can run any service against PostgreSQL with
pgvector locally.

#### Acceptance Criteria

1. WHEN a developer runs `docker compose up -d` at the repository root THEN THE
   Development Environment SHALL start a PostgreSQL 17 instance with the pgvector
   extension available.
2. THE Development Environment SHALL support all five Services running against the
   local PostgreSQL instance.
3. WHERE Services share the local PostgreSQL instance THE Development Environment
   SHALL provide each Service a separate logical database or schema.
4. IF the pgvector extension cannot be enabled THEN THE Development Environment
   SHALL surface the failure through the container startup logs.

### Requirement 10: Service-owned database and schema isolation

**User Story:** As an architect, I want each service to own its own database or
schema with restricted credentials, so that no service can read or modify
another service's data.

#### Acceptance Criteria

1. THE Foundation SHALL assign each Service its own logical database or schema.
2. THE Foundation SHALL provide each Service its own database credentials.
3. WHERE Services share one PostgreSQL instance THE Foundation SHALL restrict
   each Service's credentials to that Service's Owned Data.
4. WHEN a database connection using one Service's credentials attempts to read
   or write another Service's owned database or schema THEN THE database SHALL
   deny the operation.

### Requirement 11: Typed cross-service client convention

**User Story:** As a backend developer, I want cross-service calls to go through
typed clients in `app/clients/`, so that outbound HTTP is not scattered through
routers and business logic and each service consumes another's published
contract.

#### Acceptance Criteria

1. THE Foundation SHALL establish the `app/clients/` directory and Typed Client
   convention in each Service.
2. THE Foundation SHALL NOT create concrete cross-service or domain clients
   where no real cross-service dependency exists yet.
3. WHERE a Service later makes a synchronous cross-service call THE Service SHALL
   perform that call through a Typed Client located in that Service's
   `app/clients/` consuming the target Service's published REST/OpenAPI contract.
4. THE Service SHALL NOT place outbound cross-service HTTP calls directly in
   routers or business logic.
5. THE Foundation SHALL keep same-service interaction on the service layer such
   that a Service never calls its own HTTP API.

### Requirement 12: Per-service backend CI and npm frontend CI

**User Story:** As a developer, I want CI and pre-commit to run backend checks
per service and frontend checks with npm, so that the pipeline reflects the
microservices structure and the npm migration.

#### Acceptance Criteria

1. WHEN a change is isolated to a single Service THEN THE CI SHALL run only that
   Service's Backend Check Chain.
2. WHEN a change affects shared backend tooling or code or other files that
   affect multiple Services THEN THE CI SHALL run the Backend Check Chain for
   every affected Service.
3. WHERE a change is repository-wide across the backend THE CI SHALL run the
   Backend Check Chain for all five Services.
4. WHEN CI runs frontend checks THEN THE CI SHALL use npm and SHALL run the
   Frontend Command Chain.
5. THE Pre-Commit SHALL run formatting and lint checks for both the frontend and
   the backend services.
6. IF any Backend Check Chain step fails for an affected Service THEN THE CI
   SHALL fail with a non-zero exit status.
7. THE CI SHALL NOT rely on a single `backend/app` check target.

### Requirement 13: Safe migration and removal of the legacy backend scaffold

**User Story:** As an engineering lead, I want the legacy `backend/app/` scaffold
migrated into the five services and verified before removal, so that no
foundation behavior is lost and no new work lands in the legacy tree.

#### Acceptance Criteria

1. THE Foundation SHALL migrate equivalent foundation behavior from the Legacy
   Backend Scaffold into the five Services before the Legacy Backend Scaffold is
   removed.
2. WHEN the migrated foundation behavior is verified as working across the five
   Services THEN THE Foundation SHALL remove the `backend/app/` tree.
3. THE Foundation SHALL NOT add new product features to the Legacy Backend
   Scaffold.
4. IF migrated foundation behavior cannot be verified across the five Services
   THEN THE Foundation SHALL retain the Legacy Backend Scaffold until
   verification succeeds.

### Requirement 14: Foundation scope boundary

**User Story:** As an architect, I want this spec to add only architecture and
scaffolding, so that product-domain functionality stays in the feature specs
that depend on this foundation.

#### Acceptance Criteria

1. THE Foundation SHALL introduce only architectural and repository scaffolding.
2. THE Foundation SHALL NOT implement product-domain functionality including
   candidate, job, application, matching, notes, thread or authentication flows.
3. WHERE a Service defines domain endpoints beyond the Health Endpoints and
   scaffolding THE Foundation SHALL be considered out of scope for this spec.
4. THE Foundation SHALL NOT introduce Kafka or another message broker.

## Non-Functional Requirements

### NFR 1 — Type safety and code quality

1. THE Backend SHALL pass `uv run mypy .` in strict mode for every Service.
2. THE Backend SHALL use async FastAPI and async SQLAlchemy patterns in every
   Service.
3. THE Backend SHALL keep every Service on Python 3.12.

### NFR 2 — Licensing

1. THE Foundation SHALL use only permissively licensed dependencies and SHALL
   NOT introduce any AGPL-licensed dependency.

### NFR 3 — Secrets management

1. THE Foundation SHALL keep all secrets out of the repository and SHALL source
   configuration from environment variables documented in each Service's
   `.env.example`.

### NFR 4 — Localization applicability

1. WHERE this Foundation introduces a user-facing display string THE Foundation
   SHALL route that string through i18n keys with English, Arabic and Hebrew
   entries and SHALL support RTL layout.

## Out of Scope

- Any product-domain feature: candidate registration and review, jobs and
  referral jobs, applications and referrals, matching and scoring, CV parsing,
  admin notes, threads, one-on-one scheduling, dashboards and analytics.
- Authentication and role flows and Cognito integration (spec `auth-and-roles`).
- AWS infrastructure provisioning, Terraform, ECS, RDS, S3, CloudFront, SQS
  queues and the public ingress decision (spec `infra-baseline`).
- Creating SQS queues or background worker tasks beyond the architecture itself;
  workers are introduced by the feature spec that owns the workflow.
- AWS and ECS deployment of Service images and any infrastructure provisioning;
  building and running images locally is in scope, deploying them is not.
- Product-domain database migrations; per-service Alembic configuration and an
  empty or foundation migration are in scope, but migrations that create
  product-domain tables are not.
- Generating TypeScript types from service OpenAPI schemas (chosen in the first
  spec that needs it).
