# Roadmap — proposed spec slicing

A proposal for how Version 1 of the PRD (`prd-v0.2.md`) breaks into specs,
in dependency order. Each row becomes a folder in `.kiro/specs/<name>/` when
someone starts it. Argue about the slicing here, in a PR, before starting a
spec; once a spec exists, its documents are the source of truth.

Specs stay business-feature slices, not one permanent spec per microservice; a
feature spec may span multiple services when the feature requires it. The
**Owning service(s)** column names which backend service(s) each feature
affects, per `.kiro/steering/structure.md`.

Status values: `not started` · `requirements` · `design` · `tasks` ·
`in progress` · `done`.

| # | Spec | Owning service(s) | Covers (PRD) | Depends on | Status |
|---|------|-------------------|--------------|------------|--------|
| 0 | `microservices-foundation` | all backend services + frontend + repo tooling | Architecture/repository foundation only — no product-domain functionality. See scope below. | – | not started |
| 1 | `infra-baseline` | infrastructure / all services | §15 reliability; tech-stack AWS section. Terraform: RDS + pgvector, ECS services for the independently deployable FastAPI services (+ worker tasks where needed), S3 + CloudFront for SPA, one Cognito user pool, S3 bucket for CVs, SQS queue(s), SSM params, CloudWatch, GitHub Actions deploy, and the public ingress decision (ALB path routing vs API gateway). Dev environment only. | 0 | not started |
| 2 | `auth-and-roles` | identity-service (+ frontend integration) | §4, §4.1, §15 auth. Cognito email + password with verification, three groups, RBAC dependency on the API, seed admin, password reset, Amplify UI on the frontend. | 0, 1 (user pool) | not started |
| 3 | `candidate-registration-and-review` | candidate-service (+ identity integration) | §4, §5.2. Registration form, candidate lifecycle state machine, timeline (append-only), admin review queue, decline with message, cooling period and re-registration. | 2 | not started |
| 4 | `transactional-email` | the service owning each notification workflow (shared notification infra is not a new microservice unless explicitly approved) | §10 notifications, §9 emails. Sending via SES, templates in three languages, a digest/batching primitive (immediate first message, then 30-min digest), user frequency settings. | 0, 1 | not started |
| 5 | `cv-upload-and-parsing` | candidate-service + ai-matching-service | §6, §15 files. Presigned S3 upload, size/type limits, virus scan, text extraction (pypdfium2 / python-docx / Tesseract), Bedrock structured parse with per-field confidence and provenance, candidate validation UI, confirm gate. First consumer of an SQS worker in ai-matching-service; confirmed facts persist through candidate-service. | 2, 3 | not started |
| 6 | `one-on-one-scheduling` | candidate-service | §9. Slot proposal (2–5), one counter-proposal round, .ics emails, 24 h reminder, reschedule/cancel, outcome write-up, lifecycle transitions. | 3, 4 | not started |
| 7 | `candidate-file-and-admin-notes` | candidate-service | §5, §5.1, §5.3, §15 privacy. Full file view for admins, two-tier notes, self view for candidates with the visibility rule enforced server-side, view audit log, data deletion on request. | 3, 5 | not started |
| 8 | `referrers-and-jobs` | identity-service + job-service | §4 referrer, §7. Referrer registration and approval, job model, HL-posted jobs, referral jobs with link, expiry, status, admin jobs view, candidate job browsing. | 2 | not started |
| 9 | `applications-external-flow` | application-service (integrating with candidate-service and job-service) | §8, §8.1, §8.2. Apply opens external link and records Interested, "I submitted", self-reported stages, admin override, one application per candidate per open job, nudges at 7/14/30 days via an application-service-owned worker/background mechanism introduced by this spec when required, stale and reactivation, Placed on Hired, referral counts. | 4, 8 | not started |
| 10 | `threads` | candidate-service (candidate-file threads) + job-service (job threads); no sixth microservice | §10. Threads attached to candidate files and jobs, Candidate↔HL and Referrer↔HL, HL visibility and labelled posts, email notifications with batching, timeline entries. | 4, 7, 8 | not started |
| 11 | `matching-and-scoring` | ai-matching-service (consuming confirmed candidate facts from candidate-service and job data through job-service contracts) | §11, invariants. Embeddings in pgvector, suitability score with bands, explanation, strengths, gaps with severity, uncertainty; CV guidance; admin search (filters + natural language) that provably excludes human-only notes; caching rules; below-70 override confirmation and log. | 5, 7, 8 | not started |
| 12 | `admin-dashboard-and-analytics` | frontend + APIs from the relevant domain services (no dashboard microservice by default) | §12. Home queues, needs-attention rules, today, pipeline board/table, minimal analytics, CSV export. | 3, 6, 8, 9 | not started |

## `microservices-foundation` scope

Architectural and repository foundation only. It contains no product-domain
functionality beyond what is necessary to establish the architecture:

- Migrate the frontend package manager from pnpm to npm and produce
  `package-lock.json`.
- Replace the legacy single `backend/app/` scaffold with the approved
  five-service monorepo structure under `backend/services/`.
- Create skeletons for `identity-service`, `candidate-service`, `job-service`,
  `application-service` and `ai-matching-service`.
- Establish the common per-service FastAPI structure.
- Establish per-service `pyproject.toml`, configuration, tests, Alembic setup
  and `.env.example`.
- Establish independently buildable per-service `Dockerfile`s.
- Implement/reserve the standard `/health/live` and `/health/ready` health
  endpoints on each service.
- Update local Docker Compose to support the service architecture and the
  PostgreSQL development environment.
- Establish service-owned database/schema isolation and migration conventions.
- Establish the typed `app/clients/` convention for service-to-service REST
  calls.
- Update CI and pre-commit commands so backend checks run per service and
  frontend commands use npm.
- Migrate equivalent foundation behavior into the five-service architecture
  first, verify it, and only then remove the legacy `backend/app/` scaffold.

`microservices-foundation` is a prerequisite for all backend feature
implementation.

## Roadmap rules

- Specs remain business-feature slices and may span multiple services when a
  feature requires it; do not create one permanent spec per microservice.
- Any multi-service spec must explicitly define, in its `design.md`: the
  service contracts, data ownership, failure behavior, and the
  integration/contract testing strategy.
- Do not invent a new microservice from a feature spec. New services are added
  only by an approved architecture change.

## Cross-cutting, not separate specs

- **i18n and RTL** — every spec ships its strings in EN/AR/HE and is checked
  in RTL. A final `localisation-qa` spec may be added before launch.
- **Timeline** — introduced in spec 3; every later spec adds its own entries.
- **Audit and logging** — same; each spec logs its transitions with actor.
- **Observability** (CloudWatch, Sentry) — wired in spec 1; each spec adds
  what it needs.

## Suggested first sprint

`microservices-foundation` (spec 0) comes first and must be stable before
backend feature work begins: it establishes the five-service monorepo, the npm
migration, per-service tooling and Docker, health endpoints, the
`app/clients/` convention and per-service CI.

`infra-baseline` (spec 1) and `auth-and-roles` (spec 2) may be designed in
parallel using mocked/stubbed Cognito contracts. No click-ops: this project is
Terraform-only, so there is no hand-created Cognito pool. Real auth
integration waits for Terraform-managed Cognito infrastructure from
`infra-baseline`.

Once the foundation is stable, four team members can work in parallel along
service ownership lines with minimal collision. Respect the dependency graph:
`candidate-registration-and-review` and `referrers-and-jobs` may begin
requirements and design work while auth is being established, but their
implementation must not start until the `auth-and-roles` contract is
available.

- **Dev A** — `auth-and-roles` on identity-service plus the frontend auth
  integration; unblocks the others' implementation.
- **Dev B** — `candidate-registration-and-review` on candidate-service
  (requirements/design first, implementation after the auth contract lands).
- **Dev C** — `referrers-and-jobs` on identity-service + job-service
  (requirements/design first, implementation after the auth contract lands).
- **Dev D** — `infra-baseline` (Terraform, ingress decision, Cognito) and
  `transactional-email` scaffolding for the owning workflows.

Candidate-facing flows (spec 3) remain the target for the first HL demo.
Cross-service specs coordinate through published REST/OpenAPI contracts, so
each dev can stub a peer service's contract while it is being built.

## Phase 2 (not sliced)

Job scraping with review queue; multiple CV versions and interview prep;
company records and maybe a portal; calendar sync; richer analytics;
candidate↔referrer threads.
