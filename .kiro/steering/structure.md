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
├── backend/
│   ├── app/
│   │   ├── main.py           # create_app()
│   │   ├── core/             # config, security, logging
│   │   ├── api/              # routers only; one file per resource
│   │   ├── services/         # business logic; no FastAPI imports
│   │   ├── models/           # SQLAlchemy models; one file per aggregate
│   │   ├── schemas/          # Pydantic request/response models
│   │   └── db/               # base, session
│   ├── alembic/              # migrations
│   └── tests/                # mirrors app/
└── infra/                    # Terraform (created by the infra-baseline spec)
```

## Where things go

- New page → `frontend/src/pages/<Name>Page.tsx` + route in `App.tsx`
- Shared UI → `frontend/src/components/`; shadcn primitives → `components/ui/`
- API calls → `frontend/src/lib/api.ts` (axios instance) + a `useX` query hook
  next to the feature that uses it
- New endpoint → `backend/app/api/<resource>.py`, included in `api/router.py`
- Business rule → `backend/app/services/<domain>.py`
- Table → `backend/app/models/<aggregate>.py` + Alembic revision
- Background job → `backend/app/worker/` (created by the first spec needing it)
- Feature spec → `.kiro/specs/<feature>/`; names listed in `docs/roadmap.md`

## Patterns

- Feature slices follow the roadmap; each spec owns its models, services,
  routers, pages and tests. Cross-feature calls go through services, never
  through another feature's router.
- Domain state machines (candidate lifecycle, application stages) live in one
  service each, with the transition table as data and a timeline entry per
  transition.
- Authorization is a dependency on the router (role check) plus a filter in
  the service (row-level rule). Both, always.
- Role-restricted response shapes are separate Pydantic schemas
  (e.g. `CandidateFileAdmin` vs `CandidateFileSelf`), never one schema with
  fields blanked out.
