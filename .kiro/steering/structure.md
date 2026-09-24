---
inclusion: always
---

# Structure — Hasoub Talent Bridge

## Layout

```
hasoub-talent-bridge/
├── AGENTS.md / CLAUDE.md     # agent rules (shared) / Claude Code entry
├── docs/                     # prd-v0.2.md, tech-stack.md, roadmap.md
├── .kiro/
│   ├── steering/             # this folder
│   ├── specs/<feature>/      # requirements.md, design.md, tasks.md
│   └── settings/mcp.json
├── .claude/                  # skills, rules, shared settings
├── .github/                  # CI workflow, PR template
├── docker-compose.yml        # Postgres 17 + pgvector for local dev
├── .pre-commit-config.yaml   # one hook config for both halves
├── frontend/
│   └── src/
│       ├── main.tsx, App.tsx # providers, router
│       ├── pages/            # one folder or file per route
│       ├── components/       # shared components; components/ui = shadcn
│       ├── lib/              # api client, utils
│       ├── i18n/             # index.ts + en.json, ar.json, he.json
│       └── test/             # vitest setup
├── backend/                  # monorepo of independently runnable services
│   ├── services/
│   │   ├── identity-service/
│   │   │   ├── app/
│   │   │   │   ├── main.py    # create_app()
│   │   │   │   ├── api/       # routers only; one file per resource
│   │   │   │   ├── core/      # config, security, logging
│   │   │   │   ├── services/  # business logic; no FastAPI imports
│   │   │   │   ├── clients/   # typed outbound clients (internal svc + external APIs)
│   │   │   │   ├── models/    # SQLAlchemy models; one file per aggregate
│   │   │   │   ├── schemas/   # Pydantic request/response models
│   │   │   │   └── db/        # base, session
│   │   │   ├── alembic/       # this service's migration history
│   │   │   ├── alembic.ini    # this service's Alembic config
│   │   │   ├── tests/         # mirrors app/
│   │   │   ├── pyproject.toml # this service's deps (uv)
│   │   │   ├── Dockerfile     # independently buildable/deployable image
│   │   │   └── .env.example   # this service's settings
│   │   ├── candidate-service/    # same internal structure
│   │   ├── job-service/          # same internal structure
│   │   ├── application-service/  # same internal structure
│   │   └── ai-matching-service/  # same internal structure
│   └── shared/               # cross-cutting technical code / contracts only
└── infra/                    # Terraform (created by the infra-baseline spec)
```

> The former `backend/app/` tree is legacy from the previous monolithic
> scaffold and is now superseded. It will be migrated into the services above
> in a separate approved migration/refactor step once the steering files are
> finalized. Do not add new features to `backend/app/`, and do not move or
> modify it as part of this steering change.

The per-service `Dockerfile` and `alembic.ini` are documented as the target
structure only; do not create them yet. Each service must be independently
buildable, migratable and deployable.

## Service ownership

- **identity-service** — application user identity integration, account
  metadata, roles, Cognito integration.
- **candidate-service** — candidate registration and review, lifecycle,
  profiles, CV metadata, confirmed CV-derived candidate facts, one-on-one
  records, the candidate file, notes and the candidate timeline.
- **job-service** — jobs, referral jobs, job lifecycle and status, referrer
  job operations and candidate job browsing.
- **application-service** — applications and referrals, application lifecycle,
  tracking, nudges, outcomes and the application-related timeline.
- **ai-matching-service** — CV parsing and extraction, embeddings, semantic
  search, matching and scoring, CV guidance and AI-assisted candidate search.

## Repository-structure rules

- Each service is an independent FastAPI application with its own `main.py`,
  tests, configuration, models, schemas, business logic, Alembic migrations,
  `alembic.ini` and `Dockerfile`, so it can be built, migrated and deployed on
  its own.
- A feature is implemented inside the service that owns that business domain.
- Outbound HTTP calls — to other internal services or external APIs — are
  encapsulated in that service's `app/clients/`, as typed clients. They must
  not be scattered through routers or business logic.
- Services must not import another service's ORM models, repositories or
  business logic directly.
- No service may directly access another service's database or schema.
- `backend/shared/` may contain genuinely cross-cutting technical utilities,
  observability and testing helpers, and stable protocol/contract utilities.
  It must never contain another service's domain entities, ORM models,
  repositories, business logic or internal schemas; services must not become
  coupled through shared domain code.
- Do not duplicate domain ownership between services.
- Background workers belong to the service that owns the workflow and are
  created only when a spec requires them (e.g.
  `backend/services/<service>/app/worker/`).
- Every service reserves `/health/live` and `/health/ready` for liveness and
  readiness checks; implementation lands later through an approved spec.

## Where things go

- New page → `frontend/src/pages/<Name>Page.tsx` + route in `App.tsx`
- Shared UI → `frontend/src/components/`; shadcn primitives → `components/ui/`
- API calls → `frontend/src/lib/api.ts` (axios instance) + a `useX` query hook
  next to the feature that uses it
- New endpoint → `backend/services/<service>/app/api/<resource>.py`, included
  in that service's `app/api/router.py`
- Business rule → `backend/services/<service>/app/services/<domain>.py`
- Outbound call to another service or external API →
  `backend/services/<service>/app/clients/<target>.py`
- Table → `backend/services/<service>/app/models/<aggregate>.py` + an Alembic
  revision in that service's `alembic/`
- Background job → `backend/services/<service>/app/worker/` (created by the
  first spec that needs it, in the service that owns the workflow)
- Feature spec → `.kiro/specs/<feature>/`; names listed in `docs/roadmap.md`

## Patterns

- Feature slices follow the roadmap; each spec owns its models, services,
  routers, pages and tests within the owning service.
- Within the same microservice, domain and feature interaction uses the
  service layer directly; a service never calls its own HTTP API.
- Across microservice boundaries, interaction uses the target service's
  published REST/OpenAPI contract or approved asynchronous messaging, through
  a typed client in `app/clients/`.
- Domain state machines (candidate lifecycle, application stages) live in one
  service each, with the transition table as data and a timeline entry per
  transition.
- Authorization is a dependency on the router (role check) plus a filter in
  the service (row-level rule). Both, always.
- Role-restricted response shapes are separate Pydantic schemas
  (e.g. `CandidateFileAdmin` vs `CandidateFileSelf`), never one schema with
  fields blanked out.
