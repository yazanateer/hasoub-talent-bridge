---
inclusion: always
---

# Tech — Hasoub Talent Bridge

Distilled from `docs/tech-stack.md`. Decisions made at scaffold time
(17 Sep 2026) that supersede that doc: React 19 and Tailwind v4 instead of
React 18; TanStack Query (not plain hooks); Terraform (not CDK); npm for the
frontend; uv for the backend services. Backend architecture decision
(24 Sep 2026): a domain-oriented set of independently runnable FastAPI
microservices, not a single backend application.

## Stack

**Frontend** (`frontend/`): React 19, Vite, TypeScript strict, Tailwind CSS v4,
shadcn/ui, React Router v8 (declarative mode), TanStack Query + axios,
React Hook Form + Zod, react-i18next (EN / AR / HE, `dir` toggled on `<html>`),
Vitest + Testing Library, ESLint + Prettier. Package manager is npm; the
lockfile is `package-lock.json` (local installs use `npm install`, CI uses
`npm ci`). The frontend talks to a single public API origin; internal service
addresses are never exposed to frontend code, and the infrastructure spec
chooses the ingress/routing mechanism (e.g. ALB path routing or an API
gateway). Auth UI via Amplify UI for Cognito once the auth spec lands; not
scaffolded.

**Backend** (microservices): Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2
(async, asyncpg), Alembic, pytest, Ruff, mypy (strict), managed with uv. The
backend is a set of domain-oriented services rather than one application. Each
service is an independently runnable FastAPI app that owns its domain models,
business logic, Alembic migrations and data. Pydantic schemas are the API
contract; TypeScript types are generated from each service's OpenAPI schema
(tooling chosen in the first spec that needs it).

The five services and their responsibilities:

- **identity-service** — application user identity, roles, account metadata,
  Cognito integration.
- **candidate-service** — candidate registration and lifecycle, profiles, CV
  metadata, one-on-one records, the candidate file and candidate-related
  timeline. Source of truth for the confirmed candidate profile and confirmed
  CV-derived facts.
- **job-service** — jobs and referral jobs, referrer job operations, job
  status and browsing.
- **application-service** — applications and referrals, application lifecycle,
  status tracking, nudges and outcomes.
- **ai-matching-service** — CV parsing and extraction, embeddings, semantic
  search, matching and scoring, CV guidance and AI-assisted candidate search.
  Owns derived AI artifacts (raw extraction results, embeddings, match
  results, scores and explanations). AI-extracted facts must be confirmed and
  persisted through candidate-service before they become eligible for search
  or scoring.

**Data**: PostgreSQL 17 with pgvector for embeddings (used by
ai-matching-service). For cost efficiency, services may share one RDS
PostgreSQL instance, but each service has its own logical database or schema,
its own Alembic migration history, and its own restricted database
credentials. No service may access another service's owned tables.
Local: `docker compose up -d` at the repo root.

**AWS** (target, provisioned by the `infra-baseline` spec): ECS Fargate
running each FastAPI service as an independently deployable and scalable task;
only services that require asynchronous or long-running work run a separate
SQS-consuming worker task. RDS Postgres, one Cognito user pool with groups for
roles (unless a future spec explicitly requires multiple pools), S3 +
presigned URLs for CVs, SQS for background and cross-service asynchronous
jobs, S3 + CloudFront for the SPA, SSM Parameter Store for secrets, CloudWatch
logs, Sentry errors, GitHub Actions CI/CD. Terraform only; no click-ops,
HasoubLabs inherits this.

**AI / CV pipeline**: pypdfium2 (PDF), python-docx (DOCX), Tesseract with
`heb` + `ara` packs as OCR fallback. Bedrock: Claude with structured JSON
output (a small model for parsing, a larger one for tips, ranking, scoring;
exact IDs fixed in the matching spec), Cohere embed-multilingual-v3 for
embeddings. Parsing and scoring run on upload, confirm and job edit, cached;
never per page view. This pipeline lives in ai-matching-service.

## Service architecture rules

- Every service is an independently runnable FastAPI application; it can be
  developed, tested, deployed and scaled on its own.
- Services own their domain models, business logic, migrations and data.
- A service must never directly read or modify another service's database
  tables or schema.
- Cross-service synchronous communication uses versioned HTTP/REST APIs
  initially.
- Asynchronous and background workflows use SQS where appropriate; keep
  AI and background processing asynchronous.
- Do not introduce Kafka or another broker unless a future approved spec
  proves the need.
- Pydantic / OpenAPI remains the API contract mechanism across services.
- Services use async FastAPI and SQLAlchemy patterns consistently.

## Commands

Backend commands run per service, from that service's directory. The exact
directory layout and service names on disk are defined by `structure.md` and
the infra/service specs; the conventions below are the same for every service.

```bash
# local database
docker compose up -d

# frontend (from frontend/)
npm install         # CI uses `npm ci` from package-lock.json
npm run dev         # http://localhost:5173, proxies /api → the API origin
npm run lint && npm run format:check && npm run typecheck && npm run test && npm run build

# backend, per service (from that service's directory)
uv sync
uv run uvicorn app.main:app --reload     # each service on its own port
uv run ruff check . && uv run ruff format --check . && uv run mypy . && uv run pytest
uv run alembic revision --autogenerate -m "describe change" && uv run alembic upgrade head

# whole repo
pre-commit run --all-files
```

## Conventions

- Formatting is automatic: Prettier (frontend), Ruff format (backend).
  pre-commit runs both; CI checks both. Do not hand-format.
- Frontend: function components, named exports, one component per file,
  `@/` path alias, server state only in TanStack Query, forms via RHF + Zod.
  Strings through `t('scope.key')`; keys added to all three locale files.
- Backend: within each service, thin routers in the api layer, logic in the
  services layer, ORM models and Pydantic schemas in their own layers. Async
  everywhere. Type hints on every function; mypy strict passes. The concrete
  per-service directory layout is defined in `structure.md`.
- Tests: Vitest next to the component (`X.test.tsx`); pytest per service,
  mirroring that service's source layout. Unit tests need no database;
  integration tests that do are marked and skipped when `DATABASE_URL` is
  unset.
- Migrations: each service keeps its own Alembic history; one revision per
  task that changes that service's schema, generated with autogenerate and
  reviewed by hand.
- Environment: every setting has an entry in the owning service's
  `.env.example`; the frontend reads only `VITE_`-prefixed variables.

## Constraints

- Fonts: the shadcn default (Geist) has no Arabic or Hebrew glyphs; the first
  UI spec picks a font that covers all three scripts.
- Python stays on 3.12, pinned at the repository level unless a later structure
  decision requires otherwise. Node ≥ 22.
- Licences: permissive only. No PyMuPDF (AGPL).
- No WebSockets until a spec proves a need; PRD v0.2 chat is threads plus
  email, which polling serves.
- Cost: dev environment should stay near the tech-stack doc's estimate.
  Use public subnets in dev (no NAT gateway); use the small model unless the
  large one is needed. Services may share one RDS instance in dev, each with
  its own database/schema.
