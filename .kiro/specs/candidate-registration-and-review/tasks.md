# Implementation Plan

**Status:** approved (2026-11-26)

## Overview

This plan implements candidate registration, the candidate lifecycle, the
HasoubLabs (HL) review process and the append-only candidate timeline entirely
inside `backend/services/candidate-service/`, with the candidate and admin UI in
`frontend/`. It follows the approved design: a data-driven
`LifecycleStateMachine`, an append-only `CandidateTimeline` written in the same
transaction as every state change, role-restricted Pydantic schemas (self vs
admin) that structurally cannot leak internal review rationale, two-layer
server-side authorization (router `require_role` dependency + service-layer
rule), a single cross-service dependency on `identity-service` through a typed
`IdentityClient` with a configurable timeout (≤ 10 s), and a `Notifier` seam
with a local logging implementation. No AWS/Cognito/Terraform/ECS/S3/SQS is
provisioned or contacted here.

Backend language is Python 3.12 (uv); frontend is TypeScript/React (npm), per
the design and steering. Each task builds on the prior ones and ends wired into
the app. Property-based tests use Hypothesis (`@settings(max_examples=100)`);
pure properties run with no database, persistence-spanning properties and
end-to-end flows are marked `integration` and skipped when `DATABASE_URL` is
unset, following the existing `requires_db` pattern in `tests/conftest.py`.
There is no cross-service foreign key; `account_identifier` is a plain stored
string, and `candidate-service` never reads or writes `identity-service`'s
database or schema.

Backend task completion criteria (run from
`backend/services/candidate-service/`): `uv run ruff check .`,
`uv run ruff format --check .`, `uv run mypy .`, `uv run pytest` all pass.
Frontend task completion (run from `frontend/`):
`npm run lint && npm run format:check && npm run typecheck && npm run test && npm run build`.

## Tasks

- [x] 1. Add runtime dependencies and configuration settings
  - [x] 1.1 Promote `httpx` to a runtime dependency and add Hypothesis
    - In `backend/services/candidate-service/pyproject.toml`, add `httpx`
      (BSD-3-Clause) as a runtime dependency for the typed `IdentityClient`, and
      add `hypothesis` (MPL-2.0) to the dev/test dependency group; run `uv sync`
    - Confirm no AGPL-licensed package is introduced
    - _Requirements: 10.3, 10.4_
  - [x] 1.2 Extend `app/core/config.py` with the new settings
    - Add `IDENTITY_SERVICE_BASE_URL`, `IDENTITY_CLIENT_TIMEOUT_SECONDS`
      (validated ≤ 10), `COOLING_PERIOD_DAYS`, and `NOTIFIER` to the
      pydantic-settings model; the cooling period resolves as a non-negative
      duration defaulting to 180 days (≈ six months) when absent, non-numeric or
      negative
    - Ensure no key's absence blocks local startup and that no AWS key exists
    - _Requirements: 7.1, 7.2, 10.5, 10.8_
  - [x] 1.3 Document all new keys in `.env.example`
    - Add `IDENTITY_SERVICE_BASE_URL` (`http://localhost:8001`),
      `IDENTITY_CLIENT_TIMEOUT_SECONDS` (`5`), `COOLING_PERIOD_DAYS` (`180`) and
      `NOTIFIER` (`logging`) with non-secret placeholders; commit no secret values
    - _Requirements: 10.8_
  - [ ]* 1.4 Smoke test for config/env coverage and the timeout bound
    - Assert every new setting has a matching key in `.env.example`, that
      `IDENTITY_CLIENT_TIMEOUT_SECONDS` default is ≤ 10, and that no secret value
      and no AWS key is committed
    - _Requirements: 10.5, 10.8_

- [x] 2. Define the lifecycle and timeline enums
  - [x] 2.1 Create the `LifecycleState` and `TimelineEventType` enums
    - Add `LifecycleState` with exactly the six values (`Registered`,
      `Under_Review`, `One_on_One_Scheduled`, `Approved_Active`, `Placed`,
      `Declined`) and `TimelineEventType` (`registered`, `re_registered`,
      `moved_to_review`, `scheduled_one_on_one`, `approved`, `declined`,
      `placed`) in a shared module (e.g. `app/models/enums.py`)
    - _Requirements: 3.1_
  - [ ]* 2.2 Structural test for the enum values
    - Assert `LifecycleState` equals exactly the six documented values and
      `TimelineEventType` exposes the documented event types
    - _Requirements: 3.1_

- [x] 3. Create the data models and the Alembic migration
  - [x] 3.1 Define the SQLAlchemy models on the existing `Base`
    - Add `CandidateRecord` (`app/models/candidate_record.py`) with
      `account_identifier` (plain string, NO cross-service FK), `is_current`, the
      required profile fields (`full_name`, `contact_email`, `phone_number`,
      `location`, `years_experience`) and optional profile fields
      (`desired_title`, `key_skills` JSONB, `preferred_languages` JSONB,
      `profile_url`, `summary`), `lifecycle_state`, `decline_message`,
      `declined_at`, timestamps, with a partial unique index on
      `account_identifier WHERE is_current`; and `CandidateTimelineEntry`
      (`app/models/candidate_timeline.py`) with `seq` (monotonic per-record),
      `record_id` (same-service FK), `event_type`, `from_state`, `to_state`,
      `actor_id`, `created_at`, and no update/delete path
    - _Requirements: 1.5, 3.1, 8.1, 8.2, 10.1_
  - [x] 3.2 Generate the Alembic revision for the candidate tables
    - Run `uv run alembic revision --autogenerate -m "candidate registration and
      review tables"`; hand-review the single revision (including the partial
      unique index); `uv run alembic upgrade head`
    - _Requirements: 1.5, 3.1, 8.2_

- [x] 4. Create the Pydantic request/response schemas
  - [x] 4.1 Implement `CandidateProfileIn` and `DeclineIn` with validation
    - Add `CandidateProfileIn` in `app/schemas/candidate.py` enforcing the
      Requirement 1 bounds: name trimmed 1..200, email valid ≤ 254, phone 7..20
      of digits with optional leading `+`, location trimmed 1..100, experience
      integer 0..60, title ≤ 150, skills ≤ 50 × ≤ 60, languages ≤ 20 × ≤ 60, URL
      valid ≤ 2048, summary ≤ 2000, reporting each offending field; add
      `DeclineIn` (`message` trimmed 1..2000) in `app/schemas/candidate.py`
    - _Requirements: 1.2, 1.3, 1.4, 2.4, 6.4_
  - [x] 4.2 Implement the role-restricted response schemas
    - Add `CandidateRecordSelf` (profile + lifecycle state + candidate-visible
      decline message; no internal-rationale field exists on the model) and
      `CandidateRecordAdmin` in `app/schemas/candidate.py`; add
      `TimelineEntrySelf` (omits internal rationale) and `TimelineEntryAdmin` in
      `app/schemas/timeline.py`
    - _Requirements: 2.7, 6.7, 8.6_
  - [ ]* 4.3 Property and unit tests for schemas (no DB)
    - **Property 2: Required and optional field validation enforces the bounds**
    - **Property 7: Candidate representations never carry internal rationale**
    - Assert field bounds and offending-field reporting, `DeclineIn` trimming
      bounds, and that `CandidateRecordSelf`/`TimelineEntrySelf` structurally
      cannot carry internal rationale while the decline message is present
    - _Requirements: 1.2, 1.3, 1.4, 2.4, 2.7, 6.4, 6.7, 8.6_

- [x] 5. Implement the pure LifecycleStateMachine
  - [x] 5.1 Implement `app/services/lifecycle.py`
    - Declare the permitted `(from, to)` set as data (the six transitions),
      expose `can_transition` and a `transition` that returns the resulting state
      or raises `TransitionNotPermitted`; encode `Placed` and `Declined` as
      terminal and keep transitions to `Approved_Active`/`Declined` reachable
      only via explicit calls (no automatic path); pure, no FastAPI, no DB
    - _Requirements: 3.2, 3.3, 3.5, 3.6_
  - [ ]* 5.2 Property tests for the state machine (no DB)
    - **Property 8: Only the permitted transition set is applied; rejections change nothing**
    - **Property 10: Approve and decline never happen automatically**
    - **Property 11: Placed and Declined are terminal**
    - Assert permitted-set membership, that rejected transitions change nothing,
      terminal states have no outgoing transition, and no non-admin path reaches
      `Approved_Active`/`Declined`
    - _Requirements: 3.2, 3.3, 3.5, 3.6_

- [x] 6. Implement the TimelineService
  - [x] 6.1 Implement append-only writes and chronological reads in `app/services/timeline.py`
    - `append` persists exactly one `CandidateTimelineEntry` (event type,
      from/to state, actor id, timestamp, next monotonic `seq`) and is invoked
      inside the triggering mutation's transaction; `list_for_record` returns
      entries ascending by timestamp with a stable tie-break by `seq`; no update
      or delete path is exposed
    - _Requirements: 8.1, 8.2, 8.3, 8.4_
  - [ ]* 6.2 Property tests for the timeline (integration)
    - **Property 20: The timeline is append-only and chronologically ordered**
    - Marked `integration` (persistence-spanning); skipped when `DATABASE_URL` is
      unset; assert no modify/remove path and seq-stable chronological order
    - _Requirements: 8.2, 8.3, 8.4_

- [x] 7. Implement the typed IdentityClient
  - [x] 7.1 Implement `app/clients/identity.py`
    - Define the `IdentityClient` protocol and an httpx-backed implementation
      with `resolve_session(credentials) -> Session` and
      `get_account_role(account_id) -> Role`; read `IDENTITY_SERVICE_BASE_URL`
      and `IDENTITY_CLIENT_TIMEOUT_SECONDS` from config; on timeout, transport
      error or non-success raise `IdentityUnavailableError`; define the `Session`
      dataclass and the three-value `Role` enum; never read `identity-service`'s
      database and never expose its internal address in a returned value
    - _Requirements: 10.1, 10.2, 10.3, 10.4, 10.5, 10.8_
  - [ ]* 7.2 Contract tests for the IdentityClient (dependency stubbed)
    - **Property 24: Identity dependency failures leave every record unchanged**
    - **Property 25: Identity linkage is by Account_Identifier only, through the typed client**
    - Verify against `identity-service`'s published contract with a stub fixture
      plus fault fixtures (timeout, error status, connection failure): session
      and role confirmation, timeout honored raising `IdentityUnavailableError`,
      and the internal address never appearing in a returned value; no real
      identity-service and no AWS required
    - _Requirements: 10.3, 10.4, 10.5, 10.6, 10.8_

- [x] 8. Implement the Notifier seam
  - [x] 8.1 Implement `app/services/notifications.py`
    - Define the `Notifier` protocol (`notify_decline(account_id, message)`) and
      a local `LoggingNotifier` that logs the intent; import no AWS or email SDK;
      selected by the `NOTIFIER` config key
    - _Requirements: 6.6_

- [x] 9. Checkpoint - data layer, state machine, client and seams in place
  - Ensure all tests pass, ask the user if questions arise.

- [x] 10. Implement the RBAC dependencies
  - [x] 10.1 Implement `get_current_session` and `require_role` in `app/api/deps.py`
    - `get_current_session` resolves the acting `Session`
      (`Account_Identifier` + `Role`) via the `IdentityClient`, returns 401 when
      there is no authenticated session or the dependency is unavailable, and
      rejects a resolved role outside the three recognized values;
      `require_role(*allowed)` depends on `get_current_session` so authentication
      (401) is always evaluated before authorization (403)
    - _Requirements: 9.6, 9.7, 10.5, 10.6_
  - [ ]* 10.2 Property tests for RBAC ordering and role validation
    - **Property 23: Unknown or absent session yields unauthenticated, before any role check**
    - Use a stubbed `IdentityClient`; assert 401-before-403 ordering, that a role
      outside the three values is rejected, and that protected logic does not run
      on rejection
    - _Requirements: 9.6, 9.7_

- [x] 11. Implement candidate registration with identity confirmation
  - [x] 11.1 Implement `CandidateService.register` in `app/services/candidates.py`
    - Confirm via the `IdentityClient` that the acting session's role is
      `Candidate`; validate required/optional fields; reject a second current
      record for the account with a conflict; on a prior `Declined` record apply
      the cooling-period guard (task 15); atomically insert the
      `CandidateRecord` (`Registered`, `is_current`) and exactly one
      `registered` timeline entry; reject non-Candidate role and leave records
      unchanged on dependency-unavailable; no FastAPI imports
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 10.4, 10.6, 10.7_
  - [ ]* 11.2 Property tests for registration (mixed)
    - **Property 1: Registration creates exactly one current record with an atomic timeline entry**
    - **Property 3: Duplicate current record is always a conflict**
    - **Property 4: Registration is gated to the Candidate role**
    - Property 4 runs without a DB; Properties 1 and 3 are marked `integration`
    - _Requirements: 1.1, 1.5, 1.6, 1.7_

- [x] 12. Implement candidate self read/edit with ownership and editable-state guards
  - [x] 12.1 Implement `read_own`, `update_own_profile`, and `visible_records`
    - `read_own` returns the `CandidateRecord` linked to the session's
      `Account_Identifier`; `update_own_profile` applies a valid update only
      while the state is `Registered`, `Under_Review` or `One_on_One_Scheduled`
      and rejects otherwise leaving the profile unchanged; `visible_records`
      returns all records for an `HL_Admin` session and only the session owner's
      record for a `Candidate` session, independently of the router check;
      reject access to another account's record with a forbidden result
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 9.3, 9.4, 9.5_
  - [ ]* 12.2 Property tests for self read/edit and ownership (integration)
    - **Property 5: A candidate reads and edits only its own record**
    - **Property 6: Profile is editable only in pre-terminal review states**
    - **Property 22: Two-layer authorization and row-level ownership hold independently of the router**
    - Marked `integration`; skipped when `DATABASE_URL` is unset
    - _Requirements: 2.1, 2.2, 2.3, 2.5, 2.6, 9.1, 9.2, 9.3, 9.4, 9.8_

- [x] 13. Implement the admin review queue and record fetch
  - [x] 13.1 Implement `list_review_queue` and `get_record_admin`
    - `list_review_queue` returns the `Under_Review` records in deterministic
      order (by the time each entered `Under_Review`), empty when none, and
      re-checks `HL_Admin` at the service layer; `get_record_admin` returns any
      record regardless of owning account and returns not-found for a missing
      record
    - _Requirements: 4.1, 4.2, 4.5, 4.6, 9.1, 9.2_
  - [ ]* 13.2 Property tests for the review queue and record fetch (integration)
    - **Property 13: Review queue is deterministic, role-gated and empty when none pending**
    - **Property 15: Admin record fetch returns any record or not-found**
    - Marked `integration`; skipped when `DATABASE_URL` is unset
    - _Requirements: 4.1, 4.2, 4.5, 4.6_

- [x] 14. Implement admin move-to-review, approve, and decline
  - [x] 14.1 Implement `move_to_review` and `approve`
    - `move_to_review` transitions `Registered` → `Under_Review` (rejecting any
      other current state) and appends a `moved_to_review` timeline entry;
      `approve` transitions `One_on_One_Scheduled` → `Approved_Active` (forbidden
      for non-admin, conflict from any other state, not-found for a missing
      record) and appends one `approved` timeline entry; use a row lock / version
      guard so concurrent transitions apply at most one
    - _Requirements: 3.4, 3.7, 4.3, 4.4, 5.1, 5.2, 5.3, 5.4, 5.5_
  - [x] 14.2 Implement `decline` with message bounds and durable notification
    - Validate the trimmed message 1..2000; transition `Under_Review` or
      `One_on_One_Scheduled` → `Declined`, store the message and `declined_at`,
      and append a `declined` timeline entry, all committed atomically before
      issuing the `Notifier` notification; catch a notification failure so the
      `Declined` state, stored message and timeline entry are retained
    - _Requirements: 6.1, 6.2, 6.3, 6.4, 6.5, 6.6, 6.7_
  - [ ]* 14.3 Property tests for move/approve/decline (mixed)
    - **Property 9: Every applied transition appends exactly one timeline entry**
    - **Property 12: Concurrent transitions apply at most one**
    - **Property 14: Move-to-review requires the Registered state**
    - **Property 16: Approve transitions only from One-on-one Scheduled**
    - **Property 17: Decline enforces message bounds, state, role and records decline time**
    - **Property 18: Decline is durable across notification failure**
    - Persistence-spanning properties are marked `integration`; skipped when
      `DATABASE_URL` is unset
    - _Requirements: 3.4, 3.7, 4.3, 4.4, 5.1, 5.2, 5.3, 5.4, 5.5, 6.1, 6.2, 6.3, 6.4, 6.5, 6.6_

- [x] 15. Implement cooling-period evaluation and superseding re-registration
  - [x] 15.1 Implement cooling-period logic in `CandidateService`
    - Resolve the cooling period from config (non-negative; default six months on
      absent/non-numeric/negative); when the most-recent record is `Declined`
      and elapsed time < cooling period, reject with the earliest permitted time
      (decline time + cooling period) and create no record; when elapsed time ≥
      cooling period, atomically clear the prior record's `is_current` and insert
      a new current `Registered` record with a `re_registered` timeline entry;
      use an injectable clock
    - _Requirements: 7.1, 7.2, 7.3, 7.4, 7.5_
  - [ ]* 15.2 Property tests for the cooling period (mixed)
    - **Property 19: Cooling period computes the earliest re-registration and defaults safely**
    - The default-fallback computation runs without a DB; the supersede path is
      marked `integration` and skipped when `DATABASE_URL` is unset
    - _Requirements: 7.1, 7.2, 7.3, 7.4, 7.5_

- [x] 16. Implement the timeline read access rule
  - [x] 16.1 Implement timeline retrieval with role and ownership gating
    - Add a `CandidateService` method that returns a record's timeline to an
      `HL_Admin` session and to the `Candidate` that owns the record, and rejects
      a session that is neither admin nor owner with a forbidden result returning
      no entry; candidate-facing reads use `TimelineEntrySelf`
    - _Requirements: 8.5, 8.6_
  - [ ]* 16.2 Property test for timeline access gating (integration)
    - **Property 21: Timeline access is role- and ownership-gated**
    - Marked `integration`; skipped when `DATABASE_URL` is unset
    - _Requirements: 8.5_

- [x] 17. Build the API routers and wire them into the app
  - [x] 17.1 Implement the candidate self router
    - Create `app/api/candidates.py` with thin handlers for register
      (`require_role(Candidate)`), read own record and update own profile
      (`get_current_session`), returning `CandidateRecordSelf`; return the shared
      error envelope with distinct 401/403/409/422/503 statuses; include the
      router in `app/api/router.py`
    - _Requirements: 1.1, 1.6, 2.1, 2.3, 9.6_
  - [x] 17.2 Implement the admin review router
    - Create `app/api/admin_review.py` with thin handlers gated by
      `require_role(HL_Admin)` for review-queue, get record, move-to-review,
      approve, decline and timeline, returning `CandidateRecordAdmin` /
      `TimelineEntryAdmin`; include the router in `app/api/router.py`
    - _Requirements: 4.1, 4.2, 4.5, 5.1, 6.1, 8.5, 9.1_
  - [ ]* 17.3 Integration tests for the endpoint flows and RBAC matrix
    - End-to-end via `httpx.AsyncClient` with the `IdentityClient` and `Notifier`
      stubbed: register → move-to-review → approve; register → move-to-review →
      decline → notification; decline → cooling-period reject → re-registration
      supersede; plus the full 401/403/404/409/422/503 matrix across self and
      admin endpoints including authentication-before-authorization ordering;
      marked `integration`, skipped when `DATABASE_URL` is unset
    - _Requirements: 4.1, 4.2, 5.1, 6.1, 6.6, 7.3, 7.4, 8.5, 9.6, 9.7, 10.6_

- [x] 18. Checkpoint - backend candidate feature complete and locally green with no AWS
  - Ensure all tests pass with no AWS credentials or AWS environment present,
    ask the user if questions arise.

- [x] 19. Frontend: API hooks and candidate registration/profile UI
  - [x] 19.1 Add candidate query/mutation hooks through the shared axios instance
    - Add `useCandidateRecord`, `useRegisterCandidate` and `useUpdateProfile`
      TanStack Query hooks next to the candidate feature, calling through the
      single axios instance in `frontend/src/lib/api.ts` (single public API
      origin, no internal address)
    - _Requirements: 2.1, 10.8_
  - [x] 19.2 Implement the registration and own-profile pages
    - Add `frontend/src/pages/CandidateRegistrationPage.tsx` and
      `CandidateProfilePage.tsx` using React Hook Form + Zod mirroring the
      Requirement 1 bounds with offending-field display; all strings via i18n
      keys added to `en.json`, `ar.json` and `he.json`; layout works under
      `dir="rtl"`; wire routes in `frontend/src/App.tsx` behind a `Candidate`
      route guard
    - _Requirements: 1.2, 1.4, 2.1, 2.3_
  - [ ]* 19.3 Component tests for the candidate UI
    - Vitest + Testing Library: field validation and offending-field display,
      own-record view/edit; assert strings resolve from all three locale files
      and render under RTL
    - _Requirements: 1.2, 1.4, 2.1, 2.3_

- [x] 20. Frontend: admin review UI
  - [x] 20.1 Add admin query/mutation hooks and review pages
    - Add `useReviewQueue`, `useCandidateRecordAdmin`, `useMoveToReview`,
      `useApprove` and `useDecline` hooks through the shared axios instance; add
      `frontend/src/pages/AdminReviewQueuePage.tsx` and
      `AdminCandidateRecordPage.tsx` with move-to-review, approve and decline
      (message 1..2000) actions; all strings via i18n keys added to `en.json`,
      `ar.json` and `he.json`; RTL-checked; wire routes in
      `frontend/src/App.tsx` behind an `HL_Admin` route guard
    - _Requirements: 4.1, 5.1, 6.1, 6.4_
  - [ ]* 20.2 Component tests for the admin UI
    - Vitest + Testing Library: review-queue render, approve and decline flows
      with message-bound validation, not-authorized view for disallowed roles;
      assert strings resolve from all three locale files and render under RTL
    - _Requirements: 4.1, 5.1, 6.1, 6.4_

- [x] 21. Final checkpoint - full stack green, local provider, no AWS
  - Ensure the backend suite for candidate-service (`uv run ruff check .`,
    `uv run ruff format --check .`, `uv run mypy .`, `uv run pytest`) and the
    frontend suite (`npm run lint && npm run format:check && npm run typecheck &&
    npm run test && npm run build`) all pass with no AWS environment present.
    Ask the user if questions arise.
  - _Requirements: 9.8, 10.3_

## Notes

- Tasks marked with `*` are optional (tests) and can be skipped for a faster
  MVP, but the invariants (two-layer authorization with 401-before-403 ordering,
  candidate never receiving internal review rationale, append-only timeline with
  actor+timestamp on every transition, atomic record+timeline writes, no
  automatic approve/decline, terminal states, cooling-period safety, identity
  linkage by Account_Identifier only, and the no-AWS constraint) are validated by
  these property, integration and contract tests and should not be skipped for
  production.
- Each task references the specific acceptance criteria it implements for
  traceability; property sub-tasks additionally name the design property and the
  requirements it validates.
- Pure properties (2, 4, 7, 8, 10, 11, 19-default, 23, 25) run without a
  database; persistence-spanning properties (1, 3, 5, 6, 9, 12, 13, 14, 15, 16,
  17, 18, 19-supersede, 20, 21, 22, 24) and end-to-end flows are marked
  `integration` and skipped when `DATABASE_URL` is unset, per the existing
  `requires_db` pattern in `tests/conftest.py`.
- No cross-service foreign key exists; `account_identifier` is a plain stored
  string and `candidate-service` never reads or writes `identity-service`'s
  database or schema — all account/role facts are fetched per request through
  the typed `IdentityClient`.
- No AWS/Cognito/Terraform/ECS/S3/SQS provisioning appears here; the `Notifier`
  real delivery is deferred to `transactional-email` (spec 3).

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "1.2", "1.3", "1.4"] },
    { "id": 1, "tasks": ["2.1", "2.2", "5.1", "8.1"] },
    { "id": 2, "tasks": ["3.1", "4.1", "5.2", "7.1"] },
    { "id": 3, "tasks": ["3.2", "4.2", "6.1", "7.2", "10.1"] },
    { "id": 4, "tasks": ["4.3", "6.2", "10.2", "11.1"] },
    { "id": 5, "tasks": ["11.2", "12.1", "13.1", "16.1"] },
    { "id": 6, "tasks": ["12.2", "13.2", "14.1", "16.2"] },
    { "id": 7, "tasks": ["14.2", "15.1"] },
    { "id": 8, "tasks": ["14.3", "15.2", "17.1"] },
    { "id": 9, "tasks": ["17.2", "19.1", "20.1"] },
    { "id": 10, "tasks": ["17.3", "19.2", "20.2"] },
    { "id": 11, "tasks": ["19.3"] }
  ]
}
```
