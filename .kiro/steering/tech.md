---
inclusion: always
---

# Tech — Hasoub Talent Bridge

Distilled from `docs/tech-stack.md`. Decisions made at scaffold time
(17 Sep 2026) that supersede that doc: React 19 and Tailwind v4 instead of
React 18; TanStack Query (not plain hooks); Terraform (not CDK); pnpm for the
frontend; uv for the backend.

## Stack

**Frontend** (`frontend/`): React 19, Vite, TypeScript strict, Tailwind CSS v4,
shadcn/ui, React Router v8 (declarative mode), TanStack Query + axios,
React Hook Form + Zod, react-i18next (EN / AR / HE, `dir` toggled on `<html>`),
Vitest + Testing Library, ESLint + Prettier. Auth UI via Amplify UI for
Cognito once the auth spec lands; not scaffolded.

**Backend** (`backend/`): Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2
(async, asyncpg), Alembic, pytest, Ruff, mypy (strict). Pydantic schemas are
the contract; TypeScript types are generated from the OpenAPI schema (tooling
chosen in the first spec that needs it).

**Data**: PostgreSQL 17 with pgvector (embeddings live in the same DB).
Local: `docker compose up -d` at the repo root.

**AWS** (target, provisioned by the `infra-baseline` spec): ECS Fargate for
API and worker (same image, different entrypoint), RDS Postgres, Cognito user
pools with groups per role, S3 + presigned URLs for CVs, SQS for background
jobs, S3 + CloudFront for the SPA, SSM Parameter Store for secrets, CloudWatch
logs, Sentry errors, GitHub Actions CI/CD. Terraform only; no click-ops,
HasoubLabs inherits this.

**AI / CV pipeline**: pypdfium2 (PDF), python-docx (DOCX), Tesseract with
`heb` + `ara` packs as OCR fallback. Bedrock: Claude with structured JSON
output (a small model for parsing, a larger one for tips, ranking, scoring;
exact IDs fixed in the matching spec), Cohere embed-multilingual-v3 for
embeddings. Parsing and scoring run on upload, confirm and job edit, cached;
never per page view.

## Commands

```bash
# local database
docker compose up -d

# frontend (from frontend/)
pnpm install
pnpm dev            # http://localhost:5173, proxies /api → :8000
pnpm lint && pnpm format:check && pnpm typecheck && pnpm test && pnpm build

# backend (from backend/)
uv sync
uv run uvicorn app.main:app --reload     # http://localhost:8000
uv run ruff check . && uv run ruff format --check . && uv run mypy app tests && uv run pytest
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
- Backend: thin routers in `app/api/`, logic in `app/services/`, ORM models in
  `app/models/`, Pydantic schemas in `app/schemas/`. Async everywhere.
  Type hints on every function; mypy strict passes.
- Tests: Vitest next to the component (`X.test.tsx`); pytest under
  `backend/tests/` mirroring `app/`. Unit tests need no database; integration
  tests that do are marked and skipped when `DATABASE_URL` is unset.
- Migrations: one Alembic revision per task that changes the schema, generated
  with autogenerate and reviewed by hand.
- Environment: every setting has an entry in `backend/.env.example`; the
  frontend reads only `VITE_`-prefixed variables.

## Constraints

- Fonts: the shadcn default (Geist) has no Arabic or Hebrew glyphs; the first
  UI spec picks a font that covers all three scripts.
- Python stays on 3.12 (`backend/.python-version`). Node ≥ 22.
- Licences: permissive only. No PyMuPDF (AGPL).
- No WebSockets until a spec proves a need; PRD v0.2 chat is threads plus
  email, which polling serves.
- Cost: dev environment should stay near the tech-stack doc's estimate.
  Use public subnets in dev (no NAT gateway); use the small model unless the
  large one is needed.
