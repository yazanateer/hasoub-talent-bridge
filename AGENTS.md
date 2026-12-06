# Hasoub Talent Bridge — agent instructions

This file is read by every AI coding tool used on this repo: Kiro loads it as
steering, Claude Code imports it from `CLAUDE.md`. Keep it tool-agnostic. Tool
specific notes go in `CLAUDE.md` (Claude Code) or `.kiro/steering/` front
matter (Kiro).

Hasoub Talent Bridge is the operational platform for HasoubLabs (HL), a
community organisation that places candidates into tech jobs. It gives HL
admins one file per candidate, a controlled channel for senior engineers to
post referral jobs, and AI-assisted CV parsing and job matching. Product
context: `.kiro/steering/product.md`. Full PRD: `docs/prd-v0.2.md`.

## Repository map

| Path | What |
|------|------|
| `frontend/` | React + Vite + TypeScript SPA (npm) |
| `backend/` | Microservices monorepo: independently runnable FastAPI services, Python 3.12 (uv) |
| `backend/services/` | One directory per service (see below); each is its own FastAPI app |
| `backend/shared/` | Cross-cutting technical code / contracts only; no domain logic |
| `infra/` | Terraform for AWS and its scripts; how to run it is in `infra/README.md` |
| `docs/` | PRD, tech-stack doc, roadmap. Reference only; steering is the distilled version |
| `.kiro/steering/` | product / tech / structure context, loaded every session |
| `.kiro/specs/<feature>/` | requirements.md, design.md, tasks.md per feature |
| `.claude/` | Claude Code skills (`/spec-*`), rules, shared permissions |

### Backend services

The backend is a domain-oriented set of independently runnable FastAPI
services under `backend/services/`. Each owns its domain models, business
logic, schemas, migrations, tests and configuration:

| Service | Owns |
|---------|------|
| `identity-service` | user identity integration, account metadata, roles, Cognito |
| `candidate-service` | candidate registration/review, lifecycle, profiles, CV metadata, confirmed CV-derived facts, one-on-one records, candidate file, notes, candidate timeline |
| `job-service` | jobs, referral jobs, job lifecycle/status, referrer job operations, candidate job browsing |
| `application-service` | applications/referrals, application lifecycle, tracking, nudges, outcomes, application timeline |
| `ai-matching-service` | CV parsing/extraction, embeddings, semantic search, matching/scoring, CV guidance, AI-assisted candidate search |

The previous monolithic scaffold (`backend/app/`) was migrated into these
services and removed by the `microservices-foundation` spec. Ownership and the
per-service directory layout are defined in `.kiro/steering/structure.md`.

## Backend architecture rules

- Before implementing any backend feature, determine which service owns the
  domain using `.kiro/steering/structure.md`. Create the code inside that
  owning service.
- Never import another service's ORM models, repositories, service layer or
  internal schemas.
- Never access another service's database or schema directly.
- Same-service interaction uses the service layer directly; a service never
  calls its own HTTP API.
- Cross-service synchronous communication uses a typed REST client that lives
  in the calling service's `app/clients/`, consuming the target service's
  published REST/OpenAPI contract.
- Cross-service asynchronous or background communication uses approved SQS
  workflows where the spec specifies them.
- Do not introduce Kafka or another broker unless an approved spec explicitly
  requires it.
- Do not add domain business logic to `backend/shared/`.
- Do not create new microservices unless an approved architecture or spec
  change explicitly adds one.

## Spec-driven workflow (mandatory for any non-trivial change)

The team uses both the Kiro IDE and Claude Code. Both read and write the same
files, so keep to this layout exactly and never rename these files:

- `.kiro/steering/` — product.md, tech.md, structure.md
- `.kiro/specs/<feature-name>/` — requirements.md, design.md, tasks.md
  (feature names are kebab-case; the planned list is in `docs/roadmap.md`)

| Phase | Output | Gate |
|-------|--------|------|
| 1 Requirements | `requirements.md`: user stories + EARS acceptance criteria | approved before design |
| 2 Design | `design.md`: architecture, interfaces, data, errors, tests, traceability | approved before tasks |
| 3 Tasks | `tasks.md`: ordered coding checklist, each task cites requirements | approved before code |
| 4 Execute | code, one task at a time | review between tasks |

### Rules

- Do not write implementation code for a feature that has no approved
  `tasks.md`. If asked to "build X", propose starting a spec instead.
- Never advance a phase without an explicit go-ahead from the user
  ("approved", "looks good", "next phase"). Any other reply means: revise the
  current document and ask again.
- Approval is recorded in the document as `**Status:** approved (YYYY-MM-DD)`
  directly under the title. Kiro users approve in chat and may not write this
  line. If a document has no status line or says `draft`, ask once whether it
  was approved; on yes, write the line, then continue.
- Never write two spec documents in one turn, and never skip a phase.
- During execution, do exactly one task (or one sub-task) per invocation,
  verify it against the acceptance criteria it cites, mark it `[x]`, then stop.
  Exception: when the user explicitly runs the batch command
  (`/spec-execute-all` in Claude Code), execute every remaining task of the
  approved `tasks.md` in one invocation, verifying and checking off each,
  stopping early only for a blocker that needs the user.
- Small fixes (typos, one-line bugs, config tweaks) do not need a spec.
  When unsure whether something is "small", ask.
- The spec documents are the source of truth. If implementation exposes a gap,
  update `design.md` (and `requirements.md` if needed) and say so explicitly.
  Do not silently diverge from the spec.
- A teammate may have edited a spec or checked off tasks in the other tool
  since you last looked. Trust the file, not memory.

### Document formats

- `requirements.md`: user stories with EARS acceptance criteria
  (`WHEN … THEN THE system SHALL …`, `IF … THEN …`, `WHILE …`, `WHERE …`).
  Every criterion must be observable and testable. No technology choices.
- `design.md`: Overview, Architecture, Components and Interfaces, Data Models,
  Error Handling, Testing Strategy, Requirements Traceability.
- A design that involves more than one service must also document explicitly:
  the owning service(s); the cross-service API/event contracts; data
  ownership; failure and error behavior; and the integration testing strategy.
- `tasks.md`: numbered checklist. Every task is a coding task and ends with
  `_Requirements: x.y_`. `- [ ]*` marks an optional task. Kiro renders
  "Start task" buttons from this exact syntax, so do not change it.

## Engineering rules

- Frontend checks (from `frontend/`): a task is done only when
  `npm run lint && npm run format:check && npm run typecheck && npm run test && npm run build`
  pass. Local installs use `npm install`; CI and reproducible installs use
  `npm ci`. Run them; do not assume.
- Backend checks run per affected service, from that service's directory: a
  backend task is done only when `uv run ruff check .`, `uv run ruff format
  --check .`, `uv run mypy .` and `uv run pytest` pass for every affected
  service. There is no single `backend/app` to check. Run them; do not assume.
- A cross-service change must also run the relevant integration and contract
  tests defined by the spec.
- Add a dependency only if the feature's `design.md` names it. Prefer the
  libraries already in `.kiro/steering/tech.md`. No AGPL-licensed packages.
- Every user-facing string goes through i18n keys with English, Arabic and
  Hebrew entries. Layout must work in RTL. Never hard-code a display string.
- Privacy invariants from the PRD are enforced server-side, never only in the
  UI: a candidate never receives admin notes, the one-on-one write-up, or any
  internal assessment in any response payload; human-only notes never enter
  any AI prompt, embedding, or retrieval path.
- Candidate Service is the source of truth for confirmed candidate and
  CV-derived facts. AI Matching Service may generate parsed/extracted data,
  embeddings, scores and explanations, but AI-extracted candidate facts must
  be confirmed and persisted through Candidate Service before being used as
  canonical candidate data.
- The AI never invents facts about a candidate. Scores explain themselves.
  No automatic acceptance or rejection anywhere.
- No secrets in the repo. Config comes from environment variables with
  `.env.example` documenting every key.
- Every state transition on candidates and applications is logged with actor
  and timestamp. Do not add a transition without its timeline entry.
