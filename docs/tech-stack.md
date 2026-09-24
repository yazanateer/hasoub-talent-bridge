# Hasoub Talent Bridge — Tech Stack

The distilled, always-loaded version of these decisions lives in
`.kiro/steering/tech.md` and `.kiro/steering/structure.md`; this document is
the longer reference. Where they differ, the steering files win.

## Frontend
- React 19 + Vite + TypeScript (strict)
- React Router — routing
- TanStack Query + axios — data fetching and server-state caching (decided; no
  plain-hooks alternative)
- Tailwind CSS v4 + shadcn/ui — UI components
- react-i18next — EN / AR / HE translations, with RTL toggle on the root element
- React Hook Form + Zod — forms and validation
- Amplify UI auth components — prebuilt login/signup/reset flows for Cognito
- Package manager: npm. Lockfile: `package-lock.json`. Local install uses
  `npm install`; CI and reproducible installs use `npm ci`.

## Backend architecture
The backend is a domain-oriented set of five independently runnable and
deployable FastAPI services (a monorepo under `backend/services/`), not one
application:

- **identity-service** — user identity integration, account metadata, roles,
  Cognito integration.
- **candidate-service** — candidate registration/review, lifecycle, profiles,
  CV metadata, confirmed CV-derived facts, one-on-one records, candidate file,
  notes and candidate timeline.
- **job-service** — jobs, referral jobs, job lifecycle/status, referrer job
  operations and candidate job browsing.
- **application-service** — applications/referrals, application lifecycle,
  tracking, nudges, outcomes and the application timeline.
- **ai-matching-service** — CV parsing/extraction, embeddings, semantic
  search, matching/scoring, CV guidance and AI-assisted candidate search.

Each service:
- Is an independently runnable and deployable FastAPI app on Python 3.12,
  using Pydantic v2, SQLAlchemy 2 (async), Alembic, pytest, Ruff, mypy
  (strict), managed with uv.
- Owns its domain logic, models, migrations and data.
- Pydantic v2 schemas are the API contract; TS types for the frontend are
  generated from each service's OpenAPI schema.

Interaction rules:
- No direct cross-service database access — a service never reads or writes
  another service's tables/schema.
- Synchronous communication uses REST/OpenAPI through typed clients that live
  in the calling service's `app/clients/`, consuming the target service's
  published contract.
- Asynchronous/background processing uses SQS where required.
- Do not introduce Kafka or another broker unless a future approved spec
  requires it.

## Data
- PostgreSQL 17 with pgvector for embeddings.
- For cost efficiency, services may initially share one RDS PostgreSQL
  instance, but each service owns an isolated logical database/schema, its own
  Alembic migration history and its own restricted database credentials.
- ai-matching-service owns embeddings and other AI-derived matching artifacts
  (raw extraction results, embeddings, match results, scores, explanations).
- candidate-service is the source of truth for confirmed candidate and
  CV-derived facts. AI-extracted facts must be confirmed and persisted through
  candidate-service before they become canonical.

## AWS platform
- Compute: ECS Fargate runs each independently deployable FastAPI application as its own ECS Service, with one or more Fargate tasks. Services that require asynchronous or long-running processing may run separate worker ECS Services consuming from SQS. Only services that require asynchronous or long-running
  processing run separate worker tasks consuming from SQS.
- Database: RDS PostgreSQL + pgvector
- Auth: one Cognito user pool with groups for the three roles (HL admin /
  candidate / referrer), unless a future spec changes this.
- Storage: S3 for CV files, presigned URLs for upload
- Background jobs: SQS + per-service worker tasks where required
- Frontend hosting: S3 + CloudFront
- Secrets: SSM Parameter Store
- Ingress: not yet decided. The infra-baseline spec will choose the public
  ingress mechanism (e.g. ALB path-based routing or an API gateway). Frontend
  code sees a single public API origin and never internal service addresses.
- IaC: Terraform — no click-ops; HasoubLabs will inherit this.

## AI / CV pipeline
The AI/CV pipeline belongs to ai-matching-service.
- pypdfium2 (PDF text), python-docx (Word) — BSD/MIT licensed; avoid PyMuPDF (AGPL)
- Tesseract with heb + ara language packs — OCR fallback for scanned CVs
- Bedrock — Claude with structured JSON outputs: Haiku 4.5 for CV parsing/extraction, Sonnet 4.6 for CV tips, ranking, and suitability scoring
- Bedrock — Cohere embed-multilingual-v3 for candidate–job matching embeddings
- CV parsing, OCR, embedding generation and other long-running AI processing
  should run on asynchronous workers where appropriate, never per page view.

## Real-time / chat
- No FastAPI WebSockets in the stack. Version 1 chat is threads plus email
  notifications, served by polling, unless an approved future spec proves a
  WebSocket requirement.

## Infra & observability
- Docker — each microservice has its own independently buildable image
- GitHub Actions — CI/CD (lint, tests, build, deploy to ECS), run per affected
  service
- CloudWatch — logs and metrics
- Sentry — error tracking (free tier)

## Dev tooling
- ESLint + Prettier (frontend), Ruff + mypy (backend)
- Vitest (frontend), pytest (backend)
- pre-commit hooks — one config for both frontend and backend (no Husky)
- Backend lint/type/test/build/deploy checks run per affected service; a
  cross-service change must also run the integration/contract tests defined by
  its spec.

## Cost
The previous estimate assumed a single API + worker (the old monolithic
architecture) and is no longer valid. AWS costs must be recalculated in the
infra-baseline design once the shape is known — based on the number and sizing
of ECS services/tasks, worker tasks, RDS sizing, the chosen ingress,
observability and expected Bedrock usage.

Everything in the stack above is free/open source except AWS usage. Watch out
for: NAT Gateway cost (~$33/month — use public subnets for dev where
technically appropriate) and using Sonnet where Haiku is enough.

## Open decisions
- Public ingress topology (ALB path-based routing vs an API gateway) — to be
  decided by the infra-baseline spec.
- Hosting budget and AWS account ownership (HasoubLabs).
