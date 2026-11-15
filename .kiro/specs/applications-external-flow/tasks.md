# Implementation Plan

**Status:** approved (2026-11-15)

<!--
Rules for this file (Kiro parses this syntax; keep it exact):
- Every task is a coding activity: write, modify or test code.
- Tasks are ordered so each builds on the previous and leaves the project in a
  working state.
- Sub-tasks use decimal numbering. Two levels only.
- `- [ ]*` marks an optional task.
-->

## Overview

This plan implements `applications-external-flow` (spec 8) following the
approved `design.md`. Work lands in the service that owns each domain:

- **application-service**: everything new (models, migration, transition rules,
  clients, services, routers, queue/worker/trigger, sweep, notifier).
- **backend/shared**: the `application_nudge` email template (EN/AR/HE).
- **candidate-service**: two internal endpoints (candidate lookup, placement).
  No migration.
- **job-service**: an `http` Referral_Count_Source and its settings. No
  migration.
- **frontend**: Apply control, candidate applications view, admin applications
  views, i18n keys in EN/AR/HE, routes.

Languages: Python 3.12 (uv) for the backend, TypeScript (React, Vite) for the
frontend. Order of work: application-service pure rules and data, clients and
auth, services, API, background work; then the two peer-service changes and the
shared template; then the frontend; then wiring and the final checkpoint.

Dependencies named by the design and nothing else: `httpx>=0.28.1` (runtime)
and `hasoub-shared-notifications` (path source `../../shared`) in
application-service. No AGPL package. The frontend adds no dependency.

Testing conventions:

- Unit tests need no database. Tests that need Postgres use the existing
  `requires_db` marker and skip when `DATABASE_URL` is unset.
- No test needs AWS, a running peer service or real email. Peers are replaced
  with fakes or `httpx.MockTransport`; time comes from an injected `Clock`.
- Tests listed in `design.md` Testing Strategy are required, and live inside
  the task that builds the code. Only the live-stack smoke test is optional.

Task completion criteria:

- **Backend task**: done only when, from each affected service directory
  (`backend/services/application-service/`, `candidate-service/`,
  `job-service/`, and `backend/shared/` when touched),
  `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy .` and
  `uv run pytest` all pass.
- **Frontend task**: done only when, from `frontend/`,
  `npm run lint && npm run format:check && npm run typecheck && npm run test && npm run build`
  pass.
- A service may never import another service's code. Peer fixtures are copied
  JSON, not imports.

## Tasks

- [x] 1. application-service foundation: dependencies, settings, clock
  - In `pyproject.toml` add runtime `httpx>=0.28.1` (move it out of dev only) and `hasoub-shared-notifications` with `[tool.uv.sources] … = { path = "../../shared", editable = true }`; refresh `uv.lock`.
  - Rewrite `Dockerfile` on the `candidate-service` pattern (build context `backend/`, copies `shared/` and this service); adjust `backend/.dockerignore` so `services/application-service` is not excluded.
  - Add `app/core/clock.py` (`Clock`, `utcnow`).
  - Extend `app/core/config.py` with every setting in the design's settings table, `MAX_PEER_TIMEOUT_SECONDS`, the dev default keys, and `check_settings` (unknown `SWEEP_TRIGGER` / `QUEUE_KIND` / `NOTIFIER` fail; default keys refused when `APP_ENV != dev`; thresholds validated through the function from task 3 once it exists, until then positive and ascending checked inline and replaced in task 3). Inherit `EmailSettings`.
  - Update `.env.example` with every key.
  - Write `tests/core/test_config.py`.
  - _Requirements: 8.12, 13.5, NFR 2.2, NFR 4.2_

- [x] 2. Status enums and transition rules (pure)
  - Create `app/services/transitions.py` with `ApplicationStatus`, `ActorKind`, `TERMINAL`, `ACTIVE`, `SUBMISSION_STATUSES`, `SELF_REPORT` (the 16 pairs), `SYSTEM_RULES`, `decide`, `allowed_targets`.
  - Write `tests/services/test_transitions.py`: exhaustive 9x9 matrix for Candidate, System and HL_Admin; no Candidate exit from a Terminal_Status; `Submitted -> Stale` only for System; Admin never to `Stale` or to self.
  - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.10, 4.8, 5.1, 5.3, 5.5_

- [x] 3. Nudge threshold math (pure)
  - Create `app/services/nudges.py` with `Thresholds`, `validate_thresholds`, `DueActions`, `due_actions`.
  - Replace the inline threshold check from task 1 with `validate_thresholds` so startup fails on invalid thresholds.
  - Write `tests/services/test_nudges.py` (6d23h, 7d, 13d, 14d, 29d, 30d, 31d; equal, descending, zero, negative values).
  - _Requirements: 8.1, 8.2, 8.12, 9.1_

- [x] 4. Data model and migration
  - Create `app/models/enums.py`, `application.py`, `application_timeline.py`, `email_delivery.py` (`DeliveryRecordMixin`) and register them in `app/models/__init__.py` and Alembic `env.py`.
  - `application`: all columns, the unique constraint `uq_application_candidate_job`, the five indexes, CHECK constraints on status and placement status (`native_enum=False`), `candidate_account_id` and `job_id` marked immutable on the ORM model.
  - `application_timeline_entry`: append-only; ORM update/delete raises `TimelineEntryImmutable`.
  - Add Alembic revision `0002_applications` and review it by hand.
  - Write `tests/test_migrations.py` (upgrade, downgrade, constraint and index names) and model tests (duplicate pair rejected by the database, timeline immutability, immutable columns); `requires_db`.
  - _Requirements: 2.1, 2.3, 2.6, 3.1, 6.2, 6.7, 9.10, NFR 3.1_

- [x] 5. Errors, session, error envelope, schemas
  - Create `app/services/errors.py` (`ServiceError` family: `ValidationFailed`, `AuthenticationRequired`, `Forbidden`, `ApplyNotAvailable`, `NotFound`, `JobNotOpen`, `TransitionNotPermitted(current_status)`, `DependencyUnavailable`), `app/services/session.py` (`Role`, `Session`) and `app/api/errors.py` (same envelope as `job-service`).
  - Create `app/schemas/common.py`, `candidate.py`, `admin.py`, `contract.py` exactly as in the design: `extra="forbid"` on request bodies, `Stale` rejected by the status validator, separate Candidate and Admin response schemas, no score field anywhere.
  - Write `tests/schemas/test_schemas.py`.
  - _Requirements: 4.5, 5.5, 6.5, 7.9, 7.10, 11.8, 12.8, NFR 2.4_

- [x] 6. Typed clients
  - [x] 6.1 Identity client
    - Create `app/clients/identity.py`: `resolve_session` (`/auth/me`), `get_contact` (`/internal/v1/accounts/{id}/contact`, `X-Internal-Api-Key`), `Recipient`, error types, fixed error strings, timeout from settings.
    - Write `tests/clients/test_identity_client.py` with `MockTransport` (success, 401, unrecognized role, unavailable, contact 404).
    - _Requirements: 8.9, 12.6, 13.4, 13.5, 13.8, 13.14_
  - [x] 6.2 Job client
    - Create `app/clients/job.py`: `JobSnapshot`, `get_job` (404 returns `None`), `get_jobs` (batch of up to 100, chunked), `JobUnavailable`; parse only the needed fields with `extra="ignore"`; a peer 401 maps to unavailable and is logged as a configuration error.
    - Write `tests/clients/test_job_client.py` (success, 404, `not_found` in batch, 401, timeout, 500, malformed body, extra fields ignored, error text carries no URL).
    - Copy the golden Job_Read_Contract sample into `tests/contracts/job_read_contract_v1.json` for the mock bodies.
    - _Requirements: 1.6, 1.9, 7.3, 13.2, 13.5, 13.6, 13.14_
  - [x] 6.3 Candidate client
    - Create `app/clients/candidate.py`: `get_own_lifecycle` (`LifecycleState | NoRecord | Unavailable`), `lookup_candidates`, `request_placement` (`Placed | AlreadyPlaced | Conflict | NoRecord | Unavailable`), header `X-Internal-Key`.
    - Write `tests/clients/test_candidate_client.py`; copy the golden JSON for lookup and placement into `tests/contracts/` as `applications_lookup_v1.json` and `applications_placement_v1.json`.
    - _Requirements: 1.7, 7.11, 7.12, 10.1, 10.5, 13.3, 13.5, 13.7_

- [x] 7. Authentication and authorization dependencies
  - Create `app/api/deps.py`: `get_bearer_token`, `get_current_session` (401 / 503 / 403), `require_role`, `require_internal_api_key` (constant-time compare, 401 before any lookup), client and service factories reading `app.state`.
  - Create the router skeleton `app/api/router.py` mounting health and empty candidate, admin and internal routers.
  - Write `tests/api/test_deps.py`: no token, invalid token, Disabled, unrecognized role, wrong role, wrong key, identity down.
  - _Requirements: 12.1, 12.3, 12.4, 12.6, 12.7, 12.10, 11.7, 13.8, NFR 2.1_

- [x] 8. ApplicationService core: the locked transition and Apply
  - [x] 8.1 Transition function and Apply
    - Create `app/services/applications.py` with `_transition` (lock-held; same-status no-op; `decide`; status and `status_changed_at`; `submission_marker_at`; nudge cycle fields; `placement_status = Pending` on `Hired`; one timeline entry) and `apply` following the design's flow, including unique-violation re-select and the post-commit work-item enqueue callback.
    - _Requirements: 1.1, 1.2, 1.4, 1.5, 1.6, 1.7, 1.9, 1.10, 2.1, 2.2, 2.4, 2.5, 3.6, 3.7, 3.8, 3.9, 13.6, 13.7_
  - [x] 8.2 Apply and duplicate-prevention tests
    - Write `tests/services/test_apply.py`, `test_duplicate_prevention.py` and `test_job_failures.py` as listed in the design (fake clients, concurrent applies, ineligible lifecycle states, job not open, 503 with no row written); `requires_db`.
    - _Requirements: 1.1, 1.2, 1.4, 1.5, 1.6, 1.7, 1.9, 1.10, 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 13.6, 13.7_

- [x] 9. Self-report and Override
  - [x] 9.1 Service methods
    - Add `self_report` (own-row filter, 404 for others, same-status no-op, no job lookup) and `override` (HL_Admin only; any status except `Stale` or the current one; `is_override`; no candidate-service call when leaving `Hired`) to `ApplicationService`, each re-checking the role.
    - _Requirements: 3.6, 4.1, 4.2, 4.3, 4.4, 4.5, 4.6, 4.7, 4.8, 4.9, 5.1, 5.2, 5.3, 5.4, 5.5, 5.6, 5.7, 5.8, 5.9, 9.6, 9.7, 9.8, 9.9, 9.11, 12.2_
  - [x] 9.2 Tests
    - Write `tests/services/test_self_report.py`, `test_override.py`, `test_concurrency.py`; `requires_db`.
    - _Requirements: 3.8, 4.1, 4.2, 4.3, 4.4, 4.8, 4.9, 5.1, 5.2, 5.3, 5.4, 5.5, 5.6, 5.7, 5.8, 9.6, 9.8_

- [x] 10. Reads: candidate and admin views, timeline
  - Add to `ApplicationService`: `list_own`, `get_own`, `get_own_for_job`, `own_history`, `list_admin` (filters status, job, candidate, needs_attention; keyset cursor on `(status_changed_at, id)`; `active_count`), `get_admin` (with timeline). Enrich with one batched job request and one batched candidate lookup per page; degrade to `job: null` / `candidate: null` with the `*_details_available` flags when a peer fails. Compute `allowed_statuses` from `allowed_targets`.
  - Write `tests/services/test_views.py` and `tests/services/test_timeline.py`; `requires_db`.
  - _Requirements: 6.1, 6.3, 6.4, 6.5, 6.6, 6.7, 7.1, 7.2, 7.3, 7.4, 7.5, 7.6, 7.7, 7.8, 7.9, 7.10, 7.11, 7.12, 9.4, 9.5, 12.5_

- [x] 11. Candidate and admin routers
  - Create `app/api/candidate_applications.py` and `app/api/admin_applications.py` with the routes in the design table (`by-job/{job_id}` registered before `/{id}`), router-level `require_role`, response models, error `responses`; include them in `app/api/router.py`.
  - Write `tests/api/test_candidate_applications.py`, `test_admin_applications.py` and `test_authorization.py` (route x role matrix including Referrer, unrecognized role and Disabled; body-supplied role or account id ignored; OpenAPI exposes the separate schemas).
  - _Requirements: 1.1, 1.4, 4.1, 5.7, 6.4, 6.5, 7.1, 7.5, 12.1, 12.2, 12.3, 12.4, 12.5, 12.6, 12.7, 12.9, 12.10, 13.12_

- [x] 12. Referral_Count_Contract
  - Create `app/services/referral_counts.py` (one grouped query over `submission_marker_at IS NOT NULL`; every requested id present, zero filled; no outbound call) and `app/api/internal_referral_counts.py` (`POST /internal/v1/referral-counts`, key dependency, 1 to 100 ids); include in the router with prefix `/internal/v1/referral-counts`; not exposed publicly.
  - Write `tests/services/test_referral_counts.py` (marker rule, survives every later status, `Interested` excluded, admin jump counts, zero for unknown, over 100 → 422, wrong key → 401, no outbound call, a randomized transition-walk test that the count never decreases) and the provider guard test against `tests/contracts/referral_counts_v1.json` (create the golden file).
  - _Requirements: 3.9, 11.1, 11.2, 11.3, 11.4, 11.5, 11.6, 11.7, 11.8, 11.10, 11.11, 13.9, 13.12, 13.13_

- [x] 13. Queue, worker plumbing and trigger
  - Create `app/worker/queue.py` (`WorkKind`, `WorkItem`, `WorkQueue`, `LocalQueue` with `join`, `build_queue`) and `app/worker/trigger.py` (`SweepTrigger`, `LocalIntervalSweepTrigger`, `DisabledSweepTrigger`, `ManualSweepTrigger`, `build_sweep_trigger`), copied in shape from the `ai-matching-service` queue and `job-service` expiry trigger, not imported.
  - Write `tests/worker/test_queue.py` and trigger tests (order, one failing item does not stop the consumer, clean stop, start tick, disabled).
  - _Requirements: 8.13, 8.14, NFR 1.1, NFR 4.1, NFR 4.2_

- [x] 14. Nudge email template and notifier
  - In `backend/shared/shared/email/templates/application_nudge/` add `en.txt`, `ar.txt`, `he.txt` (subject, blank line, body with `${job_title}`, `${company_name}`, `${applications_url}`; no score or internal assessment) and add `application_nudge` to `TEMPLATE_IDS`; run the shared tests.
  - Create `app/services/email_delivery.py` (`SqlDeliveryStore`) and `app/services/notifications.py` (`NudgeNotifier`, `LoggingNudgeNotifier`, `EmailNudgeNotifier`, `build_notifier`); the email notifier uses key `application-nudge:{application_id}:{cycle}`, catches `EmailCapabilityError`, never logs the address.
  - Update `backend/shared/README.md` to name `application-service` as a third consumer.
  - Write `tests/services/test_notifications.py`.
  - _Requirements: 8.8, 8.9, 8.10, NFR 2.3, NFR 4.2_

- [x] 15. Sweep service
  - [x] 15.1 Implementation
    - Create `app/services/sweep.py` with `SweepService.run_once`: (1) stale batches, (2) flag batches, (3) enqueue due nudge emails, (4) enqueue due placements; `FOR UPDATE SKIP LOCKED`, per-batch commit, row re-check under lock, per-row failure isolation, time from the injected `Clock`. Stale uses `_transition` with the System actor.
    - _Requirements: 8.1, 8.2, 8.3, 8.4, 8.5, 8.6, 8.7, 8.13, 9.1, 9.2, 9.3, 9.10, NFR 1.1, NFR 1.3, NFR 3.2_
  - [x] 15.2 Tests
    - Write `tests/services/test_sweep_nudges.py`, `test_sweep_catchup.py`, `test_stale_reactivation.py` as listed in the design (6d23h/7d/14d/29d/30d, second tick and concurrent sweeps produce one effect, 10-day catch-up, 31-day row staled with no email or flag, new cycle after reactivation to `Submitted`, none for `Interviewing`/`Offer`, `Interested`/`Interviewing`/`Offer` never nudged); `requires_db`.
    - _Requirements: 8.1, 8.2, 8.3, 8.4, 8.5, 8.6, 8.7, 8.11, 9.1, 9.2, 9.3, 9.4, 9.5, 9.6, 9.7, 9.8, 9.11, NFR 1.1_

- [x] 16. Worker handlers and placement
  - [x] 16.1 Handlers
    - Create `app/worker/handlers.py` (`WorkHandler.handle`) and `app/services/placement.py`. NUDGE_EMAIL: unlocked read and verify, job and contact lookups, notifier call, then lock, re-verify and set `nudge_email_sent_at` on `Accepted` or `Sent`, else increment `nudge_email_attempts`. PLACEMENT: find the latest `Hired` actor from the timeline, call `CandidateClient.request_placement` with key `placement:{application_id}`, record `Succeeded`, `Conflict` (no retry) or leave `Pending` with `placement_attempts` and `placement_last_attempt_at`. Never hold a row lock across a peer call.
    - _Requirements: 8.4, 8.8, 8.9, 8.10, 8.11, 10.1, 10.5, 10.6, 10.7, 10.8, 10.11, NFR 1.1, NFR 1.2_
  - [x] 16.2 Tests
    - Write `tests/worker/test_handlers.py` and `tests/services/test_placement.py` (email failure and attempts cap, duplicate queue item sends one email, Hired by self and by override, `Succeeded`, `already_placed`, 409 `Conflict` not retried, outage keeps `Hired` and retries after `PLACEMENT_RETRY_SECONDS`, other applications untouched); `requires_db`.
    - _Requirements: 8.10, 8.11, 10.1, 10.5, 10.6, 10.7, 10.8, 10.11_

- [x] 17. Application wiring in `main.py`
  - In `create_app()`: call `check_settings`; build identity, job and candidate clients, the notifier, the email `DeliveryEngine` (as in `candidate-service/app/main.py`), the queue, `SweepService`, `WorkHandler` and the trigger; store them on `app.state`; lifespan starts the queue with the handler and the trigger with `run_once`, and closes clients on shutdown; register error handlers; the enqueue callback used by `ApplicationService` is the queue's `enqueue`.
  - Confirm the service starts and `/health/live`, `/health/ready` still pass with no peer running.
  - Write `tests/test_app_startup.py` (starts with fakes, unknown selectors fail, trigger and queue start and stop).
  - _Requirements: 8.12, 8.14, 13.5, 13.12, NFR 4.1, NFR 4.2_

- [x] 18. candidate-service: lookup and placement contracts
  - [x] 18.1 Lookup contract
    - Create `app/schemas/application_integration.py`, `app/services/application_integration.py` and `app/api/internal_applications.py` (`POST /internal/v1/applications/candidates/lookup`, 1 to 100 ids, `require_internal_key`); mount with `prefix="/internal"` in `app/api/router.py`. Return only record id, full name and lifecycle state of current, non-erased records, plus `not_found`.
    - _Requirements: 7.11, 12.8, 13.3, 13.11, 13.13_
  - [x] 18.2 Placement contract
    - Add `POST /internal/v1/applications/placements`: lock the current record `FOR UPDATE`; `Placed` returns `already_placed` with no change; `Approved_Active` transitions through `LifecycleStateMachine` and the existing record-update path, and appends one `TimelineEventType.PLACED` entry with actor and application id; other states return 409 `current_state`; unknown or erased account 404; wrong key 401.
    - _Requirements: 10.2, 10.3, 10.4, 10.9, 10.10, 13.3, 13.11, 13.13_
  - [x] 18.3 Tests
    - Write `tests/api/test_internal_applications.py`, `tests/services/test_application_integration.py` and provider guard tests against `tests/contracts/applications_lookup_v1.json` and `applications_placement_v1.json` (identical content to the copies from task 6.3); cover every case in the design, including that the matching `since` export sees the placed record.
    - _Requirements: 7.11, 10.2, 10.3, 10.4, 10.9, 10.10, 12.8, 13.11, 13.13_

- [x] 19. job-service: HTTP Referral_Count_Source
  - Add `HttpReferralCountSource` to `app/clients/referral_counts.py` (chunks of 100, `X-Internal-Api-Key`, `REFERRAL_COUNT_TIMEOUT_SECONDS`, any failure or a negative or non-integer value raises `ReferralCountUnavailableError`); accept `http` in `build_referral_count_source` and `KNOWN_REFERRAL_COUNT_SOURCE_KINDS`; add `APPLICATION_SERVICE_BASE_URL` and `APPLICATION_INTERNAL_API_KEY` to `Settings` and `.env.example`, with the default key refused outside dev when the kind is `http`; default kind stays `unavailable`; `httpx` is already a runtime dependency of job-service.
  - Write the client tests with `MockTransport` using a copy of `referral_counts_v1.json`, the `build_referral_count_source("http")` and `check_settings` tests, and an API test that the referrer representation shows the integer, shows `unavailable` on failure without failing the request, and that Candidate and HL_Admin representations never carry the count.
  - _Requirements: 11.9, 13.5, 13.13_

- [x] 20. Frontend: data layer and i18n
  - [x] 20.1 API and hooks
    - Create `frontend/src/lib/applications/` with `paths.ts`, `schemas.ts` (Zod), `applicationsApi.ts`, `errors.ts` (`applicationErrorKey`), `useCandidateApplications.ts` (list, byJob, apply, changeStatus; invalidates on 409) and `useAdminApplications.ts` (list, detail, override).
    - Write tests next to the hooks and `errors.ts`.
    - _Requirements: 14.2, 14.8_
  - [x] 20.2 i18n
    - Add the `applications.*` scope (nine `status.*` labels, apply, applying, iSubmitted, reactivate, empty, list and filter labels, override confirmation, timeline, detailsUnavailable, `errors.*`) to `en.json`, `ar.json` and `he.json`; write `i18n` key-parity test for the scope.
    - _Requirements: 14.9_

- [x] 21. Frontend: components
  - Create `ApplicationStatusBadge` (text plus icon), `ApplyButton` (opens a blank tab synchronously, navigates after success, nulls `opener`, checks scheme, closes the tab on error, blocked-popup anchor fallback), `ApplicationStatusActions` (buttons from `allowed_statuses`, "I submitted" for `Interested`, visible reactivation group for `Stale`) and `ApplicationTimelineList` under `frontend/src/components/applications/`, with component tests including accessible names, logical CSS and `dir="ltr"` for URLs.
  - _Requirements: 1.3, 1.8, 14.1, 14.2, 14.3, 14.4, 14.5, 14.7, 14.8, 14.10, NFR 5.1, NFR 5.2_

- [x] 22. Frontend: candidate pages and job detail
  - Create `CandidateApplicationsPage`; change `CandidateJobDetailPage` to fetch `byJob` and render `ApplyButton` when there is no application, or the badge and actions when there is one, and nothing when the job request fails; update the A12 doc comments; link to the applications view from the candidate job pages.
  - Write `CandidateJobDetailPage.test.tsx` and `CandidateApplicationsPage.test.tsx` (degraded `job_details_available=false`, empty state) and an RTL render test.
  - _Requirements: 7.4, 14.1, 14.2, 14.3, 14.5, 14.10, 14.12_

- [x] 23. Frontend: admin pages, routes and guards
  - Create `AdminApplicationsPage` (filters status, job, needs attention; Override with a confirmation step; candidate name and file link, degraded when unavailable) and `AdminApplicationDetailPage` (timeline with actor kind and override marker); register the three new routes in `App.tsx` under the existing `Candidate` and `HL_Admin` guards only; add a link from `AdminPage`.
  - Write page tests, an RTL test, and a route-guard test that a Referrer is redirected away from the new routes.
  - _Requirements: 7.11, 7.12, 14.6, 14.7, 14.10, 14.11_

- [ ]* 24. Live-stack smoke test
  - Create `application-service/tests/integration/test_live_stack.py`, marked `integration` and skipped unless `APPLICATIONS_LIVE_STACK=1`: seed admin and approved candidate sign in, HL job, apply, `Submitted`, age the row with a test-only SQL fixture, one sweep, nudge visible in the local email sink, override to `Hired`, candidate becomes `Placed`, and job-service reports the referral count for a referral job.
  - _Requirements: 1.1, 8.1, 10.2, 11.9_

- [ ] 25. Integration and wiring
  - Update `.github/workflows/ci.yml` so a `backend/shared` change also checks `application-service`; update `docker-compose.yml` build context for application-service if it builds it; confirm `.pre-commit-config.yaml` covers application-service and job-service changes; check that no stub, `TODO` or unused placeholder remains in application-service, the two contracts or the frontend; confirm the proxy `/api/applications` route works with the new pages.
  - Run every backend check in `application-service`, `candidate-service`, `job-service` and `backend/shared`, and every frontend check, and fix failures.
  - Update `docs/roadmap.md` row 8 status to `done` only after the user confirms the final checkpoint.
  - _Requirements: all, NFR 1.1, NFR 4.1_
