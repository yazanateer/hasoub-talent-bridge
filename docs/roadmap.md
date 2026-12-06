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

**Development strategy (local-first, deploy later).** The complete V1 backend
and frontend are built and tested locally first, running against the local
Docker Compose Postgres and local substitutes for AWS services. Every
AWS-dependent concern (auth/Cognito, email/SES, object storage/S3, background
queues/SQS, model access/Bedrock) sits behind a configuration flag and a small
service interface, with a local implementation for development and a cloud
implementation wired in later. `infra-baseline` is therefore deferred until the
core V1 application is functional locally; only then is the AWS environment
provisioned, the cloud implementations of those interfaces enabled, and
production integration testing performed. See "Local-first delivery phases"
below.

| # | Spec | Owning service(s) | Covers (PRD) | Depends on | Status |
|---|------|-------------------|--------------|------------|--------|
| 0 | `microservices-foundation` | all backend services + frontend + repo tooling | Architecture/repository foundation only — no product-domain functionality. See scope below. | – | done |
| 1 | `auth-and-roles` | identity-service (+ frontend integration) | §4, §4.1, §15 auth. Email + password with verification, three groups, RBAC dependency on the API, seed admin, password reset. Built against a local auth provider behind an interface; Cognito + Amplify UI wired in as the cloud implementation during `infra-baseline`/deployment. | 0 | done |
| 2 | `candidate-registration-and-review` | candidate-service (+ identity integration) | §4, §5.2. Registration form, candidate lifecycle state machine, timeline (append-only), admin review queue, decline with message, cooling period and re-registration. | 1 | done |
| 3 | `transactional-email` | the service owning each notification workflow (shared notification infra is not a new microservice unless explicitly approved) | §10 notifications, §9 emails. Sending behind an email-sender interface (local console/SMTP sink for dev; SES as the cloud implementation), templates in three languages, a digest/batching primitive (immediate first message, then 30-min digest), user frequency settings. | 0 | done |
| 4 | `cv-upload-and-parsing` | candidate-service + ai-matching-service | §6, §15 files. Upload behind an object-storage interface (local storage / presigned URLs for dev; S3 presigned URLs as the cloud implementation), size/type limits, virus scan, text extraction (pypdfium2 / python-docx / Tesseract), Bedrock structured parse behind a model-client interface (local stub for dev) with per-field confidence and provenance, candidate validation UI, confirm gate. First consumer of a background-queue worker in ai-matching-service (local queue for dev; SQS as the cloud implementation); confirmed facts persist through candidate-service. | 1, 2 | done |
| 5 | `one-on-one-scheduling` | candidate-service | §9. Slot proposal (2–5), one counter-proposal round, .ics emails, 24 h reminder, reschedule/cancel, outcome write-up, lifecycle transitions. | 2, 3 | done |
| 6 | `candidate-file-and-admin-notes` | candidate-service | §5, §5.1, §5.3, §15 privacy. Full file view for admins, two-tier notes, self view for candidates with the visibility rule enforced server-side, view audit log, data deletion on request. | 2, 4 | done |
| 7 | `referrers-and-jobs` | identity-service + job-service | §4 referrer, §7. Referrer registration and approval, job model, HL-posted jobs, referral jobs with link, expiry, status, admin jobs view, candidate job browsing. | 1 | done |
| 8 | `applications-external-flow` | application-service (integrating with candidate-service and job-service) | §8, §8.1, §8.2. Apply opens external link and records Interested, "I submitted", self-reported stages, admin override, one application per candidate per open job, nudges at 7/14/30 days via an application-service-owned worker/background mechanism (local queue for dev; SQS as the cloud implementation) introduced by this spec when required, stale and reactivation, Placed on Hired, referral counts. | 3, 7 | done |
| 9 | `threads` | candidate-service (candidate-file threads) + job-service (job threads); no sixth microservice | §10. Threads attached to candidate files and jobs, Candidate↔HL and Referrer↔HL, HL visibility and labelled posts, email notifications with batching, timeline entries. | 3, 6, 7 | done |
| 10 | `matching-and-scoring` | ai-matching-service (consuming confirmed candidate facts from candidate-service and job data through job-service contracts) | §11, invariants. Embeddings in pgvector (local Docker Compose pgvector for dev), suitability score with bands, explanation, strengths, gaps with severity, uncertainty; CV guidance; admin search (filters + natural language) that provably excludes human-only notes; caching rules; below-70 override confirmation and log. Bedrock / embedding access behind the model-client interface. | 4, 6, 7 | done |
| 10a | `ui-integration-and-demo-readiness` | frontend (+ candidate-service admin list endpoint; per-service `demo-purge`; `backend/demo/` tool) | Connects specs 1–10 into one product before spec 11: sign-up, email verification and password-reset screens, session renewal, role-aware app shell and navigation, shared page patterns (EN/AR/HE, RTL), new-registrations and candidate directory, scheduling overview, page audit, local demo seed/purge and docs. No new domain behaviour. | 1–10 | done |
| 10b | `brand-theme` | frontend | Look and feel only, no PRD feature. Aligns the Frontend with the Hasoub brand: navy and coral palette as tokens (coral for text kept at AA contrast), heading typeface, official mark and favicon, flat brand band on each role's home page. Re-proves contrast, RTL and touch targets. No new behaviour, route or API. | 10a | done (official mark: optional task 2.3, waits for HasoubLabs to supply it) |
| 11b | `ai-help-assistant` | ai-matching-service (reads other services through their contracts) + frontend | Not in PRD v0.2; accepted by the product owner (2026-11-26). An in-app assistant where each role asks plain-language questions and gets short answers built only from data that role may already see, plus help text, with a link to the source page. EN/AR/HE. Explains, never acts. Human-only notes never reach it. Local model stub first, cloud model in `infra-baseline`. | 6, 10, 10a | done |
| 11e | `google-sign-in` | identity-service (+ frontend) | Not in PRD v0.2; accepted by the product owner (2026-11-26). Sign in and sign up with a Google account next to email and password. Google proves the email; the Role, the candidate review and the referrer approval stay as they are. Only the identity scopes, no Gmail or other Google data. Local fake provider first; the Cognito Google federation is wired in `infra-baseline`. | 1, 10a | done |
| 11g | `skill-gap-insights` | ai-matching-service (+ frontend) | Not in PRD v0.2; raised in the mentor meeting (2026-11-26), requirements approved (2026-11-27). A Candidate sees the skills open jobs ask for that their confirmed profile does not show, ranked by demand, with how many jobs would move to a higher band, and HasoubLabs course links. HL_Admin sees the same across the community as counts without names. Built from stored Gaps and the deterministic scorer; no new AI call. | 2, 7, 10 | done |
| 11i | `public-job-board` | job-service + ai-matching-service + frontend | Not in PRD v0.2; requirements approved (2026-11-28), PRD addendum in §13. Open jobs on the front page without sign-in; choosing one leads to register or sign in and back to that job. A not-yet-approved Candidate reads the job and sees their own band, without applying. No jobs from other sites (that is `external-job-feed`). | 7, 10, 11e | done |
| 11j | `job-alerts` | ai-matching-service (+ application-service contract, candidate-service erasure, frontend) | Not in PRD v0.2; requirements approved (2026-11-28). One email a day at most to an approved Candidate listing new jobs that match them in the Recommended band, in their language, with a stop link and an on/off setting on the account page; HL_Admin sees on/off and the last sent date. Built from stored Matches; no new scoring or AI call. Plain text, like every Platform email; WhatsApp later. | 3, 10 | done |
| 11 | `admin-dashboard-and-analytics` | frontend + APIs from the relevant domain services (no dashboard microservice by default) | §12. Home queues, needs-attention rules, today, pipeline board/table, minimal analytics, CSV export. | 2, 5, 7, 8 | done |
| 12 | `infra-baseline` | infrastructure / all services | §15 reliability; tech-stack AWS section. Provisioned only after the core V1 application (specs 0–11) is functional locally. Terraform: RDS + pgvector, ECS services for the independently deployable FastAPI services (+ worker tasks where needed), S3 + CloudFront for SPA, one Cognito user pool, S3 bucket for CVs, SQS queue(s), SSM params, CloudWatch, GitHub Actions deploy, and the public ingress decision (ALB path routing vs API gateway). Wires the cloud implementations of the auth, email, object-storage, queue and model-client interfaces built in specs 1–11, then supports deployment and production integration testing. Dev environment only. | 0–11 | done in code; no Environment applied yet, so the cloud checks and drills have not run (`infra/README.md`). Cognito Google federation not included. `external-job-feed` is not wired yet, and ai-matching needs its new key before it can start |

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

## Local-first delivery phases

The specs above are grouped into four phases. The AWS environment is not
provisioned until the core application works end to end locally.

1. **Foundation (spec 0).** Establish the five-service monorepo, npm
   migration, per-service tooling and Docker, health endpoints, the
   `app/clients/` convention, per-service CI, and the local Docker Compose
   Postgres (with pgvector) development environment.
2. **Core V1 build, local (specs 1–11).** Build and test the complete backend
   and frontend against local Postgres and local substitutes for AWS. Each
   spec that touches an AWS-dependent concern defines a service interface with
   a local implementation (see "AWS-dependent concerns behind interfaces"),
   selected by configuration, and ships automated tests that run entirely
   locally. The exit criterion for this phase is a functional V1 application
   running via `docker compose up` plus the local frontend, with the candidate
   journey demonstrable without any AWS account.
3. **Infrastructure (spec 12, `infra-baseline`).** Once the core V1
   application is functional locally, provision the AWS dev environment with
   Terraform and provide the cloud implementations of the interfaces from
   phase 2 (Cognito, SES, S3, SQS, Bedrock). No product behavior changes here;
   the same code selects cloud implementations by configuration.
4. **Deploy and integrate.** Deploy the services and SPA to AWS via the
   GitHub Actions pipeline and perform production integration testing against
   the real managed services, verifying each interface behaves identically to
   its local counterpart.

## AWS-dependent concerns behind interfaces

To keep phase 2 fully local while `infra-baseline` is deferred, each
AWS-dependent concern is accessed through a narrow interface chosen at runtime
by configuration, with a local implementation for development and a cloud
implementation added in phase 3. The spec that first needs a concern owns the
interface definition; later specs reuse it.

| Concern | Local implementation (dev) | Cloud implementation (phase 3) | Introduced by |
|---------|----------------------------|--------------------------------|----------------|
| Auth / identity provider | local auth provider (local token issuance/verification) | Cognito user pool + Amplify UI | `auth-and-roles` (1) |
| Email delivery | console / local SMTP sink | SES | `transactional-email` (3) |
| Object storage for CVs | local storage with presigned-style URLs | S3 presigned URLs | `cv-upload-and-parsing` (4) |
| Background queue / worker | local in-process or container queue | SQS + worker tasks | `cv-upload-and-parsing` (4), `applications-external-flow` (8) |
| Model access (parse, tips, scoring, embeddings) | local stub / recorded fixtures | Bedrock (Claude, Cohere embeddings) | `cv-upload-and-parsing` (4), `matching-and-scoring` (10) |
| Secrets / config | `.env` per service | SSM Parameter Store | `infra-baseline` (12) |

Rules for these interfaces:

- Internal service addresses and cloud resource identifiers never leak into
  frontend code; the frontend talks to a single API origin in every phase.
- Switching between local and cloud implementations is a configuration change,
  not a code change in business logic.
- Automated tests target the interface and run against the local
  implementation; cloud implementations are verified in phase 4 integration
  testing.

## Roadmap rules

- Specs remain business-feature slices and may span multiple services when a
  feature requires it; do not create one permanent spec per microservice.
- Any multi-service spec must explicitly define, in its `design.md`: the
  service contracts, data ownership, failure behavior, and the
  integration/contract testing strategy.
- Do not invent a new microservice from a feature spec. New services are added
  only by an approved architecture change.
- AWS-dependent behavior is built behind a configured interface with a local
  implementation first; the cloud implementation is wired in during
  `infra-baseline` and verified in deployment/integration testing.

## Cross-cutting, not separate specs

- **i18n and RTL** — every spec ships its strings in EN/AR/HE and is checked
  in RTL. A final `localisation-qa` spec may be added before launch.
- **Timeline** — introduced in spec 2; every later spec adds its own entries.
- **Audit and logging** — same; each spec logs its transitions with actor.
- **Responsive layout**: every page works on a phone (from 360 px), a
  tablet and a desktop, in LTR and RTL, with no horizontal scrolling and touch
  targets of at least 44 px. Layout comes from fluid widths and Tailwind
  breakpoints, never fixed widths, so it adapts to the device by itself. Each
  spec that adds a page checks it at 375 px; the V1 sweep is issue #89.
- **Observability** (CloudWatch, Sentry) — application-level logging and error
  hooks are added by each feature spec against a local logging sink during
  phase 2; the CloudWatch/Sentry destinations are wired in `infra-baseline`
  (spec 12) and exercised during deployment/integration testing.

## Suggested delivery order

`microservices-foundation` (spec 0) comes first and must be stable before
backend feature work begins: it establishes the five-service monorepo, the npm
migration, per-service tooling and Docker, health endpoints, the
`app/clients/` convention, per-service CI, and the local Postgres environment.

`auth-and-roles` (spec 1) comes next and unblocks the other features'
implementation. It is built against a local auth provider behind an interface,
so no AWS Cognito pool is required to develop or test it; the Cognito + Amplify
cloud implementation is wired in during `infra-baseline` and deployment. This
project stays Terraform-only — there is no hand-created Cognito pool (no
click-ops).

Once the foundation is stable, the team can work in parallel along service
ownership lines with minimal collision. Respect the dependency graph:
`candidate-registration-and-review` and `referrers-and-jobs` may begin
requirements and design work while auth is being established, but their
implementation must not start until the `auth-and-roles` contract is
available.

- **Dev A** — `auth-and-roles` on identity-service plus the frontend auth
  integration against the local auth provider; unblocks the others'
  implementation.
- **Dev B** — `candidate-registration-and-review` on candidate-service
  (requirements/design first, implementation after the auth contract lands).
- **Dev C** — `referrers-and-jobs` on identity-service + job-service
  (requirements/design first, implementation after the auth contract lands).
- **Dev D** — `transactional-email` scaffolding for the owning workflows
  (behind the local email-sender interface) and early design work on
  `infra-baseline` (Terraform layout, ingress decision, how each interface's
  cloud implementation will be provisioned) so it is ready to implement once
  the core V1 application is functional locally.

Candidate-facing flows (spec 2) remain the target for the first HL demo, which
runs entirely on the local stack. Cross-service specs coordinate through
published REST/OpenAPI contracts, so each dev can stub a peer service's
contract while it is being built.

`infra-baseline` (spec 12) is implemented last, after the core V1 application
runs locally, followed by deployment to AWS and production integration
testing.

## Proposed slices (for discussion, not accepted)

Ideas raised after spec 10 that are not in `prd-v0.2.md`. Nothing here is a
spec yet. A slice moves into the table above only after the team agrees on it
in this PR and the PRD gains a short addendum.

**`referral-credits-ledger`** (proposed slice 11a; depends on 7, 8)

- What: an append-only, idempotent ledger of verified Hired events. A referrer
  whose referral reaches Hired earns credits. Referrers see their own balance
  and counts, never candidate identities.
- Where: starts inside application-service, which already owns the Placed on
  Hired transition and referral counts. A new microservice needs an approved
  architecture change (see "Roadmap rules").
- Out of this slice: the offers board, redemption (gifts, workshops,
  services) and any community board. Each is a later slice that depends on
  the ledger and needs its own proposal.
- Filters it must keep: AI recommends and never decides; applications stay on
  the company site; referrers never see the candidate pool; human-only notes
  never reach AI; every transition is logged with its actor.
- Open questions: employer policy on rewarding referrals, abuse (a referrer
  referring to their own jobs), whether credits expire, and who approves
  offers.

**`ai-help-assistant`** (slice 11b; accepted 2026-11-26, now in the table above with its spec in `.kiro/specs/ai-help-assistant/`; depends on 6, 10, 10a)

- What: an in-app assistant where each role asks plain-language questions and
  gets answers from the platform's own data and help text. A Candidate asks
  "what is my next step?" or "why is this job a Possible fit?"; a Referrer asks
  about their jobs and counts; an HL_Admin asks "who is waiting longest for a
  one-on-one?". Answers in English, Arabic and Hebrew, with a link to the page
  the answer came from.
- Where: ai-matching-service, which already owns the model-client interface
  (local stub first, Bedrock in phase 3). It reads other services only
  through their published contracts. No new microservice.
- Filters it must keep: each answer uses only data the asking role may already
  see on screen (a Candidate never gets notes, the one-on-one write-up or
  internal assessment); human-only notes never reach the model; the assistant
  explains and suggests, it never changes a state, approves, declines or
  applies; every answer it cannot ground in data says so instead of guessing.
- Out of this slice: actions on the user's behalf, email or WhatsApp
  channels, and memory across sessions.
- Open questions: model cost per month and who pays; whether HL wants
  conversations logged and for how long; which questions matter most to
  Najwa and Rinan.

**`apply-coach-membership`** (proposed slice 11c; depends on 8, 10, 11b, and
11a if credits are used)

- What: a paid HasoubLabs membership that unlocks an AI apply coach for
  Candidates. The coach finds open jobs that fit, prepares per-job CV tips and
  a draft cover note, reminds the Candidate to update each application's
  status, and requests an HL-mediated introduction to the referrer of a
  referral job.
- Where: the coach runs in ai-matching-service; membership state belongs to
  identity-service; payment goes through an external payment provider behind
  a new interface (local fake first), owned by the spec that introduces it.
- Filters it must keep: applications stay on the company's site, and the
  platform never submits an application or forwards a CV on the Candidate's
  behalf; referrers never see the candidate pool, so every introduction goes
  through HL; scores stay bands and never gate anyone; a Candidate without a
  membership keeps every V1 feature, including matches and CV tips.
- Out of this slice: automatic applying, bulk messages to referrers or
  companies, and any ranking advantage for paying members.
- Open questions: does HasoubLabs want a paid tier at all, at what price, and
  who handles refunds and invoices; legal and tax setup for payments; whether
  members get more one-on-ones or workshops instead of, or as well as, the
  coach.

**`community-profiles-and-introductions`** (proposed slice 11d; depends on 6,
7, 11a)

- What: the community layer shown in the clickable prototype: member profiles
  with photo and visibility control (HL only, members, everyone; default HL
  only), company pages managed by HL, HL-mediated introductions between a
  Candidate and a Referrer, endorsements, and a community board with posts
  that HL can remove.
- Where: profiles extend candidate-service and identity-service; company pages
  extend job-service (companies stay text on a job until the PRD changes).
  No new microservice.
- Filters it must keep: the default visibility hides a Candidate from every
  Referrer; no direct messages between Candidates and Referrers; photos are
  moderated and never enter an AI input.
- Out of this slice: open messaging, a public feed outside HL's control, and
  company accounts.
- Open questions: these change PRD decisions (D-1 companies are not users,
  "referrers never see the candidate pool", no candidate-referrer threads), so
  each needs a PRD addendum agreed with Kabajah and HL first.

**`external-job-feed`** (proposed slice 11f; depends on 7, 10, 12)

- What: HasoubLabs keeps a list of companies; a worker reads their open jobs
  once a day from sources published for reading (public applicant-tracking
  job-board APIs such as Greenhouse, Lever, Ashby and Workable, and career pages
  that publish structured job data). AI normalises each job (title, skills,
  location, seniority, the original link), duplicates and expired jobs are
  removed, and an HL_Admin approves a job before it appears. Approved jobs are
  HL-posted jobs with the company's own link, so matching runs on them as on any
  job.
- Where: job-service owns the company list, the review queue and the jobs; the
  reading worker belongs to job-service; normalisation runs in
  ai-matching-service behind the model-client interface. No new microservice.
- Filters it must keep: applications stay on the company's site; no source whose
  terms forbid automated reading (no LinkedIn or Indeed scraping); nothing is
  published without an HL_Admin; the AI never invents a requirement the source
  does not state; every source link is kept.
- Out of this slice: scraping sites that forbid it, applying on anyone's behalf,
  company accounts.
- Open questions: it changes PRD decision D-10 (scraping is Phase 2 after a
  legal check), so it needs that legal check and a PRD addendum agreed with
  Kabajah and HL; which companies first; how often to read; who reviews the
  queue. It needs a scheduled worker, so it follows `infra-baseline`.

**`skill-gap-insights`** (slice 11g; accepted 2026-11-27, now in the table above with its spec in
`.kiro/specs/skill-gap-insights/`; depends on 10, 7; raised in the mentor meeting, 2026-11-26)

- What: for a Candidate, the skills that open jobs ask for and their confirmed
  profile does not show, ranked by how many jobs ask for them, with how many jobs
  would move up a band if the skill were shown, each count linking to the jobs.
  For HL_Admin, the same across all Candidates and jobs, without names, as input
  for which HasoubLabs courses and workshops to run; a skill can link to a
  HasoubLabs course.
- Where: ai-matching-service, from the gaps the scorer already computes; no new
  model call is needed for the counts.
- Filters it must keep: bands are a guide, never a gate, so the wording is "these
  jobs would move to a higher band", never "you would be accepted"; a Candidate
  sees only their own gaps; HL sees aggregates only; the AI never suggests
  claiming a skill.
- Open questions: which HasoubLabs courses exist and where they are listed.

**`referral-requests`** (proposed slice 11h; depends on 7, 8, 9; raised in the
mentor meeting, 2026-11-26)

- What: an approved Candidate asks for a referral on a referral job; HL reviews
  the request and forwards it to the Referrer; the Candidate and HL see its
  status (requested, with HL, sent to the referrer, referred, declined), and every
  change is on the timeline.
- Where: application-service (the request is part of the application journey),
  with threads for the conversation.
- Filters it must keep: Referrers never see the candidate pool, only the requests
  HL forwards; no candidate-referrer thread (PRD); the application itself stays on
  the company's site.
- Open questions: does the Referrer answer in the platform or by email; how many
  open requests a Candidate may have.

**`public-job-board`** (proposed slice 11i; depends on 7, 10, 11e)

- What: the public landing page lists open jobs without sign-in (title, company,
  location, seniority, closing date, whether a referral is available; never the
  referrer or the referral link). A visitor can upload a CV to see matches; to
  see them, apply or ask for a referral they sign in, with Google or email.
- Where: job-service (a public read of open jobs), ai-matching-service (matches
  for a newly confirmed CV), frontend.
- Filters it must keep: it changes the rule that only Approved_Active Candidates
  browse jobs (referrers-and-jobs), so it needs a PRD addendum; applying still
  needs HasoubLabs' approval; scores stay a guide.
- Open questions: do referral jobs appear publicly; may a not-yet-approved
  Candidate see their matches (proposed: yes).

**`job-alerts`** (proposed slice 11j; depends on 3, 10)

- What: an email to a Candidate when a new job matches them in the Recommended
  band, at most daily, with an opt-out; WhatsApp later.
- Where: ai-matching-service decides, the transactional email capability sends.
- Open questions: frequency; WhatsApp needs an approved business number.

**`mobile-app`** (proposed slice 11k; after V1; depends on 10a, 11e, 12)

- What: an iOS and Android app built with React Native (Expo) for Candidates
  first: browse jobs, see matches, track applications, get notifications.
  Raised by the product owner (2026-11-27) as the next step once the web
  product is finished.
- Where: a new `mobile/` folder next to `frontend/`. It uses the same public
  API and the same EN/AR/HE strings and RTL rules; no backend service changes
  beyond what the web app already uses. Push notifications pair with
  `job-alerts` (11j).
- Before it: the responsive web app (cross-cutting rule above) can be made
  installable on a phone's home screen (a web app manifest), which gives an
  app-like start without app-store work.
- Open questions: which roles get the app first; app-store accounts (Apple and
  Google) are HasoubLabs' to open; native mobile is out of V1 in the PRD, so
  this needs the PRD to list it for V2.

### Plan to 15 December 2026 (deadline from the mentor meeting, 2026-11-26)

1. By 3 December: finish `google-sign-in` (task groups 2 to 6).
2. By 4 December: a clickable mockup of the open landing page with CV upload,
   referral requests, skill-gap insights and the admin dashboard. Done
   (2026-11-27), see "Clickable prototype" in the README.
3. 4 to 12 December: specs and implementation of `referral-requests` (11h),
   `admin-dashboard-and-analytics` (11) and `skill-gap-insights` (11g).
4. 13 to 15 December: a mobile check of the main screens, demo preparation and
   buffer.

After 15 December: `public-job-board` (11i), `job-alerts` (11j), the rest of
`ai-help-assistant` (task groups 4 to 7) and `external-job-feed` (11f). A native
mobile app stays out of V1 (PRD) and is proposed as `mobile-app` (11k) after
V1; until then the web app stays responsive on every device.

Build order if accepted: 11b first (no PRD conflict, uses data that already
exists), then 11a, then 11c and 11d, which depend on HL's answers above.

Considered and deferred: a full social network (a new product, and it
conflicts with "applications stay on the company site"), and items under
"Not in V1" in the PRD unless a client asks for one.

## Phase 2 (not sliced)

Job scraping with review queue; multiple CV versions and interview prep;
company records and maybe a portal; calendar sync; richer analytics;
candidate↔referrer threads.
