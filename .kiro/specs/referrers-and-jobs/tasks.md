# Implementation Plan

**Status:** approved (2026-11-14)

## Overview

This plan implements `referrers-and-jobs` (spec 7) following the approved
`design.md`. Work lands in the service that owns each domain:

- **identity-service**: `referrer_profile`, the Approval_State table, the
  approval queue, approve and decline, the approval Notification, the internal
  `Referrer_Standing` contracts (single and batch), and the error envelope
  `fields` array.
- **shared**: two email templates (`referrer_approved`, `referrer_declined`) in
  EN/AR/HE.
- **job-service**: its first domain (jobs, skills, status history, edit audit),
  per-role APIs, the internal `Job_Read_Contract`, the expiry sweep, and the
  `Referral_Count_Source` seam.
- **candidate-service**: no production change; one provider-side contract test.
- **frontend**: Referrer, HL_Admin and Candidate pages, hooks, i18n keys
  (EN/AR/HE), route guards and one narrow interceptor exception.

Languages are fixed by the design: Python 3.12 (uv) for the backend and
TypeScript (React, Vite) for the frontend. Order of work:

1. identity-service (migration, pure rules, error handler, service,
   notification and templates, routers, internal standing contracts).
2. job-service (config, clock and clients, migration, pure rules and transition
   table, services, routers per role, internal contract, expiry sweep,
   referral count source).
3. Contract fixtures and the candidate-service provider contract test.
4. Frontend (api and hooks, i18n, referrer, admin and candidate pages, route
   guards, interceptor exception).
5. RBAC, lifecycle, API, contract and remaining tests, then a final
   checkpoint.

Dependencies: job-service moves `httpx` from dev to runtime and adds
`hypothesis>=6.170.1` (dev). No other dependency is added anywhere. No AGPL
package. The frontend adds no dependency.

Testing conventions:

- Each correctness property is its own sub-task, one Hypothesis test per
  property with `max_examples >= 100`, tagged
  `# Feature: referrers-and-jobs, Property N: <title>`.
- Pure properties run with no `DATABASE_URL`. Properties marked *(DB)* in the
  design, and all concurrency and Alembic tests, use the `requires_db` marker
  and are skipped when `DATABASE_URL` is unset.
- No test needs AWS, a running peer service, or real email. Peer services are
  replaced with fakes or `httpx.MockTransport`.
- Property, unit, integration and contract-test sub-tasks are optional (`*`),
  except the contract fixtures, the candidate-service provider contract test
  and the interceptor test, which are published artifacts or changed
  behavior and so are required.

Task completion criteria:

- **Backend task**: complete only when, run from every affected service
  directory (`backend/services/identity-service/`,
  `backend/services/job-service/`, `backend/services/candidate-service/`
  and/or `backend/shared/`), all of `uv run ruff check .`,
  `uv run ruff format --check .`, `uv run mypy .` and `uv run pytest` pass
  with no AWS environment present.
- **Frontend task**: complete only when, from `frontend/`,
  `npm run lint && npm run format:check && npm run typecheck && npm run test && npm run build`
  pass.
- **Cross-service tasks** (9.x and 16.x) also run the contract tests in the
  consuming and providing services.
- **Schema-changing tasks** (1.1 and 5.1, one Alembic revision each) are
  generated with autogenerate, reviewed by hand, and verified with
  `uv run alembic upgrade head`, then `downgrade -1`, then `upgrade head` in
  the owning service.

## Tasks

- [ ] 1. identity-service: referrer persistence, pure rules and error envelope
  - [ ] 1.1 Add the `ApprovalState` enum, `ReferrerProfile` model and Alembic revision `0005_referrer_profile`
    - Add `ApprovalState` (`Pending_Approval`, `Approved`, `Declined`) to
      `app/models/enums.py`.
    - Add `app/models/referrer_profile.py` with the columns, checks and index
      `ix_referrer_profile_state_created` from the design. FK to `account.id`
      with `ON DELETE RESTRICT`. No email column.
    - Generate `alembic/versions/20261114_1200_0005_referrer_profile.py`
      (down revision `0004_email_delivery`) with autogenerate, review by hand,
      add `downgrade()`. Register the model in `app/db/base.py` metadata.
    - Add the new `audit_log.action` constants (`referrer.profile_created`,
      `referrer.profile_updated`, `referrer.approval_changed`) to
      `app/services/audit.py`. No schema change to `audit_log`.
    - _Requirements: 1.1, 1.8, 3.1, 17.3, 17.10_

  - [ ] 1.2 Implement the approval transition table, schemas, URL validator and standing mapper
    - `app/services/referrer_approval.py`: `ApprovalAction`,
      `APPROVAL_TRANSITIONS`, `EDITABLE_STATES`, `next_state` raising
      `ApprovalTransitionNotPermitted(current_state)`. Pure, no FastAPI.
    - `app/schemas/referrer.py`: `ReferrerProfileIn` (`extra="forbid"`, trimmed
      lengths 200/200/150, optional URL kept as the original string via a local
      `urlsplit` validator, http/https only, at most 2048 characters),
      `ReferrerProfileSelf` (decline message only when `Declined`),
      `ReferrerProfileAdmin`, `ReferrerDeclineIn` (trimmed 1 to 2000).
    - `app/schemas/referrer_standing.py`: `ReferrerStandingRead` and
      `ReferrerStandingBatchRead` (no field able to carry a credential, token
      or decline message).
    - `app/services/referrer_standing.py`: pure `standing_from(account,
      profile)` returning `None` for an unknown or non-Referrer account and
      ignoring `account_state`.
    - _Requirements: 1.2, 1.3, 1.4, 2.1, 2.5, 3.2, 3.4, 4.5, 4.6, 5.3, 5.4, 5.5, 5.7, 5.8_

  - [ ] 1.3 Extend the identity error envelope with `fields` and `current_state`
    - `app/schemas/errors.py` and `app/api/errors.py`: collect every offending
      location into a `fields` array (keep `field` as the first), and support
      `current_state` as an extra.
    - `app/services/errors.py`: add `ProfileAlreadyExists`,
      `ProfileNotEditable(current_state)`,
      `ApprovalTransitionNotPermitted(current_state)` and map them to 409
      `profile_exists`, `profile_not_editable`,
      `approval_transition_not_permitted`.
    - Update existing identity tests only where the added `fields` key changes
      an exact-body assertion.
    - _Requirements: 1.4, 1.5, 2.4, 2.5, 3.3, 4.6_

  - [ ]* 1.4 Write property test for referrer profile field validation
    - **Property 1: Referrer profile field validation**
    - Boundary strategies: 199/200/201 and 149/150/151 characters, padded
      whitespace, mixed EN/AR/HE, `javascript:`, `data:`, `file:`, scheme-less
      and over-long URLs. Assert the rejected field set is exact.
    - **Validates: Requirements 1.2, 1.3, 1.4, 2.5**

  - [ ]* 1.5 Write property test for Referrer_Standing mapping
    - **Property 6: Referrer_Standing mapping**
    - Generate accounts of every role and state, with and without a profile.
      Assert not-found iff unknown or not `Referrer`, null fields when no
      profile, a Disabled Referrer still reports its state, and the serialized
      standing never contains a decline message or credential-like key.
    - **Validates: Requirements 5.3, 5.4, 5.5, 5.7, 5.8**

- [ ] 2. identity-service: referrer service, notification and routers
  - [ ] 2.1 Implement `ReferrerService`
    - `app/services/referrers.py` with `submit_profile`, `read_own`,
      `update_own`, `approval_queue`, `read_for_admin`, `approve`, `decline`,
      `standing`, `standings` per the design signatures.
    - Every method re-checks `session.role` independently of the router.
    - Profile and `referrer.profile_created` audit row are committed in one
      transaction; a primary-key collision becomes `ProfileAlreadyExists`.
    - `update_own` and the approval methods lock the row (`FOR UPDATE`) and
      re-check the table on the locked row. Edits write
      `referrer.profile_updated` with field names only. Approve and decline
      write one `referrer.approval_changed` entry (before and after state,
      actor, timestamp) and set `decided_at`, `decided_by`, `decline_message`.
    - Call the notifier only after commit; catch and log notifier errors
      without the message text.
    - Queue ordered by `created_at ASC, account_id ASC`. Batch standings cap at
      100 ids and report `not_found` separately.
    - _Requirements: 1.1, 1.5, 1.6, 1.7, 2.1, 2.2, 2.3, 2.4, 2.6, 3.3, 3.5, 3.6, 3.7, 4.1, 4.2, 4.3, 4.4, 4.5, 4.8, 4.9, 4.10, 5.3, 5.4, 5.5, 5.8_

  - [ ] 2.2 Add the shared email templates and the `ReferrerNotifier` wiring
    - Add `backend/shared/shared/email/templates/referrer_approved/{en,ar,he}.txt`
      and `referrer_declined/{en,ar,he}.txt`; register both ids in
      `TEMPLATE_IDS`. No domain code moves into `shared`.
    - `app/services/referrer_notifications.py`: `ReferrerNotifier` Protocol,
      `LoggingReferrerNotifier` (logs intent and message length only) and
      `EmailReferrerNotifier` (resolves email and `preferred_locale` from the
      identity database, idempotency key `referrer-decision:{account_id}`).
    - Refactor `build_token_notifier` only enough to build one `DeliveryEngine`
      for both notifiers, selected by the existing `TOKEN_NOTIFIER`. No new
      identity setting.
    - _Requirements: 4.7, 4.8_

  - [ ] 2.3 Add the identity routers and update `.env.example` comments
    - `app/api/referrers.py` (`/referrers/me/profile`, `Referrer` only),
      `app/api/admin_referrers.py` (`HL_Admin`: queue, read, approve, decline),
      `app/api/internal_referrers.py` (`/internal/v1/referrers/{id}/standing`
      and `POST /internal/v1/referrers/standings`, `require_internal_api_key`
      as a route dependency so a wrong key runs no lookup).
    - Include all three in `app/api/router.py`. Self routes take no account id.
    - Extend the `IDENTITY_INTERNAL_API_KEY` and `TOKEN_NOTIFIER` comments in
      `.env.example`. Keep `tests/core/test_env_example.py` green.
    - _Requirements: 1.6, 2.2, 4.9, 5.1, 5.2, 5.3, 5.4, 5.5, 5.6, 5.7, 16.1, 16.6, 16.7_

  - [ ]* 2.4 Write property test for profile round trip and own-view shape
    - **Property 2: Referrer profile round trip and own-view shape**
    - *(DB)* Submit then read returns trimmed values with `Pending_Approval`;
      `decline_message` present iff `Declined`; an update replaces exactly the
      supplied values.
    - **Validates: Requirements 1.1, 2.1, 2.3**

  - [ ]* 2.5 Write property test for the approval transition table and sequences
    - **Property 3: Approval transition table and sequences**
    - *(DB)* Random approve/decline sequences: only the first succeeds, later
      ones return the current state, `referrer.approval_changed` count is at
      most one, edits are accepted iff `Pending_Approval`.
    - **Validates: Requirements 2.4, 3.2, 3.3, 3.4, 3.6, 4.4, 19.5**

  - [ ]* 2.6 Write property test for decline message validation
    - **Property 4: Decline message validation**
    - Strings around 0/1/2000/2001 characters with padding. Accepted iff the
      trimmed length is 1 to 2000; stored value equals the trimmed input;
      rejection names `message` and leaves the state unchanged.
    - **Validates: Requirements 4.5, 4.6**

  - [ ]* 2.7 Write property test for approval queue membership and order
    - **Property 5: Approval queue membership and order**
    - *(DB)* Profiles in mixed states: queue is exactly the `Pending_Approval`
      set, ordered by `created_at` then account id, empty when none qualify.
    - **Validates: Requirements 4.1**

- [ ] 3. Checkpoint - identity-service
  - Run ruff check, ruff format --check, mypy and pytest in
    `backend/services/identity-service/` and `backend/shared/`, plus
    `uv run alembic upgrade head`. Ensure all tests pass, ask the user if
    questions arise.

- [ ] 4. job-service: configuration, clock and clients
  - [ ] 4.1 Add job-service dependencies, settings, clock and `.env.example`
    - `pyproject.toml`: `httpx` to runtime, `hypothesis>=6.170.1` to dev;
      update the lock file.
    - `app/core/config.py`: every key in the design Configuration table with
      local defaults and bounds (timeouts `0 < x <= 10`), startup validation
      for unknown `EXPIRY_SWEEP_TRIGGER` or `REFERRAL_COUNT_SOURCE_KIND`, an
      interval above `EXPIRY_MAX_DELAY_MINUTES * 60`, and dev placeholder keys
      outside `APP_ENV=dev`.
    - `app/core/clock.py`: `Clock` and `utcnow`.
    - `.env.example` documents every setting.
    - _Requirements: 6.7, 9.2, 9.8, 17.7, 17.8, 19.1, 19.2_

  - [ ] 4.2 Implement the session mirror and typed clients in `app/clients/`
    - `app/services/session.py`: local `Role` mirror and `Session`.
    - `app/clients/identity.py`: `IdentityClient` Protocol and HTTP
      implementation (`resolve_session` on `GET /auth/me` with the caller's
      bearer token, `get_standing`, `get_standings` with `X-Internal-Api-Key`),
      typed `IdentityUnavailableError`, `IdentityUnauthenticatedError`,
      `UnrecognizedRoleError`. Fixed error strings, no internal URL in any
      message, no cross-request caching.
    - `app/clients/candidate.py`: `CandidateClient.get_own_lifecycle` parsing
      only `lifecycle_state` (`extra="ignore"`); 404 gives `NoRecord`; other
      failures give `Unavailable`.
    - `app/clients/referral_counts.py`: `ReferralCountSource` Protocol,
      `UnavailableReferralCountSource`, `ReferralCountUnavailableError`.
    - Clients are built once in `create_app()` on `app.state` (wired in 7.4).
    - _Requirements: 6.1, 6.3, 6.4, 6.7, 13.1, 13.2, 15.1, 15.4, 17.1, 17.5, 17.6, 17.8, 17.9_

  - [ ]* 4.3 Write property test for peer role acceptance
    - **Property 27: Peer role acceptance**
    - Arbitrary role strings from the identity contract: accepted iff one of
      `HL_Admin`, `Candidate`, `Referrer`; anything else is forbidden.
    - **Validates: Requirements 16.7, 17.9**

- [ ] 5. job-service: data model and pure rules
  - [ ] 5.1 Add the enums, models and Alembic revision `0002_job_tables`
    - `app/models/enums.py` (`JobStatus`, `JobSource`, `EmploymentType`,
      `Seniority`, `JobReason`, `SkillKind`), `job.py`, `job_skill.py`,
      `job_status_history.py`, `job_edit_audit.py` per the Data Models section,
      including checks, indexes, the `(job_id, name_key)` unique constraint,
      the partial sweep index and `SYSTEM_ACTOR_ID`.
    - Generate `alembic/versions/20261114_1210_0002_job_tables.py` (down
      revision `0001_foundation`) with autogenerate, review by hand, add the
      `job_status_history_immutable` trigger and function, and a `downgrade()`
      that drops trigger, function and tables.
    - No `referrer_name` or `approval_state` column and no foreign key to any
      identity table.
    - _Requirements: 7.1, 7.4, 8.1, 8.2, 8.11, 17.2, 17.3, 17.4, 17.10_

  - [ ] 5.2 Implement job input schemas and the pure validation rules
    - `app/schemas/job_input.py`: `JobCreateIn`, `JobPatchIn` (every field
      optional, at least one, presence tracked with `model_fields_set`,
      `extra="forbid"`), `JobStatusChangeIn`; `app/schemas/common.py`:
      `SalaryRange`, `Page[T]`, `ReferralCountRead`.
    - `app/services/job_rules.py`: `normalize_job_input`,
      `validate_job_fields` (runs on the merged result of a patch, expiry rule
      applies on edit only when the date differs), `is_open`, `skill_key`,
      and `JobScope` with `matches` and `to_sql`.
    - Text is stored exactly as entered apart from trimming.
    - _Requirements: 7.2, 7.3, 7.4, 7.5, 7.6, 7.7, 7.8, 7.9, 7.10, 9.1, 9.5, 9.6, 10.6, 11.4, 15.2_

  - [ ] 5.3 Implement the Job_Transition_Table and decision functions
    - `app/services/job_transitions.py`: `ActorKind`, `TransitionRule`,
      `JOB_TRANSITIONS` as data, `EXPIRY_REASON`, `allowed_targets`, `decide`
      raising `TransitionNotPermitted(current_status)`. SYSTEM is allowed only
      into `Closed` with reason `Expired`.
    - _Requirements: 8.3, 8.4, 8.5, 8.7, 8.8, 9.2_

  - [ ] 5.4 Implement the pure access gates
    - `app/services/job_access.py`: `StandingOutcome`, `referral_write_gate`,
      `LifecycleOutcome`, `browsing_gate`, `referral_count_view`. A negative,
      non-integer or missing count is `available = false`, never zero.
    - _Requirements: 6.1, 6.2, 6.3, 8.8, 13.2, 13.3, 13.4, 15.3, 15.4, 15.6_

  - [ ]* 5.5 Write property test for job field validation
    - **Property 9: Job field validation**
    - Boundary lengths 199/200/201, 9999/10000/10001, 50/51 skills, 59/60/61
      skill length, case-folded duplicates across both lists, bad schemes,
      salary edge cases, and mixed-script text. Assert the exact violated
      field set.
    - **Validates: Requirements 7.2, 7.3, 7.4, 7.5, 7.6, 7.7, 7.8**

  - [ ]* 5.6 Write property test for expiry date validation on create and edit
    - **Property 15: Expiry date validation on create and edit**
    - Offsets around an injected `today`. Create accepts iff on or after
      today; edit with a different date likewise; edit with the stored date is
      never rejected for the expiry field.
    - **Validates: Requirements 7.7, 9.5, 9.6**

  - [ ]* 5.7 Write property test for the transition table and allowed transitions
    - **Property 11: Job transition table and allowed transitions**
    - All status pairs times all actor kinds: `decide` succeeds iff the pair
      is permitted for that actor; rejection reports the current status;
      `allowed_targets` equals the set of succeeding targets.
    - **Validates: Requirements 8.3, 8.5, 8.7, 8.8, 9.2, 18.6, 19.4**

  - [ ]* 5.8 Write property test for Is_Open derivation
    - **Property 13: Is_Open is derived at read time**
    - Python `is_open` over status, expiry and date. *(DB)* The SQL predicate
      from `JobScope.to_sql` selects exactly the rows the Python function
      accepts.
    - **Validates: Requirements 9.1, 9.3**

  - [ ]* 5.9 Write property test for the referral write gate
    - **Property 8: Referral write gate**
    - Every standing outcome (each approval state, absent, timeout,
      unreachable, unexpected body). Allow iff `Approved`; non-approved gives
      `referrer_not_approved`; failure gives dependency-unavailable; any
      client-supplied role or approval value has no effect.
    - **Validates: Requirements 6.1, 6.2, 6.3, 8.8**

  - [ ]* 5.10 Write property test for the browsing gate
    - **Property 25: Browsing gate**
    - Each of the six lifecycle states, no record, an unknown state string,
      and each failure kind. Allow iff `Approved_Active`; otherwise
      `browsing_not_available` or unavailable; no job returned in a non-allow
      case.
    - **Validates: Requirements 15.3, 15.4, 15.6**

  - [ ]* 5.11 Write property test for referral count mapping
    - **Property 26: Referral count mapping**
    - Non-negative int, negative, non-integer, missing id, timeout, error and
      no source. Count reported only when valid; otherwise `available = false`
      with a null count; the request still succeeds; the source receives only
      ids already scoped to the Referrer.
    - **Validates: Requirements 13.2, 13.3, 13.4, 13.5**

- [ ] 6. job-service: services and expiry
  - [ ] 6.1 Implement `JobService`
    - `app/services/jobs.py`: `create`, `patch`, `change_status`, `history`
      taking an already-resolved `Actor`.
    - Create inserts the job, skills and the `Created` history row in one
      transaction with `status = Open`, `revision = 1`; `source` and
      `posted_by` come from the session only.
    - `patch` and `change_status` use `with_for_update()`, re-check
      `decide` / `validate_job_fields` on the locked row, bump `revision`,
      append history or `job_edit_audit` (field names only), and commit once.
      A no-op patch writes nothing (D8). A patch on a `Closed` job raises
      `JobClosed`. `source` and `posted_by` are never updated.
    - _Requirements: 7.1, 7.9, 7.10, 7.11, 8.2, 8.4, 8.5, 8.6, 8.9, 8.10, 8.12, 10.1, 10.3, 10.4, 10.5, 10.6, 10.7_

  - [ ] 6.2 Implement `JobQueryService` with keyset pagination and filters
    - `app/services/job_queries.py`: scoped list and read using `JobScope`,
      opaque cursor over `(created_at, id)` (bad cursor gives 422 on
      `cursor`), `limit` default 20 and maximum 100, no totals, `q` filter
      escaping `%`, `_`, `\` and matching title, company and skills via
      `EXISTS` on `job_skill`, and the source, status, type, seniority and
      remote filters.
    - _Requirements: 11.5, 11.6, 12.4, 14.1, 14.2, 14.3, 15.2, 15.5_

  - [ ] 6.3 Implement the per-audience response schemas
    - `app/schemas/job_admin.py` (`JobAdminListItem`, `JobAdminDetail`,
      `JobStatusHistoryEntry`), `job_referrer.py` (`JobReferrerRead`),
      `job_candidate.py` (`JobCandidateRead` with `referral_available`).
    - Separate classes, never blanked fields. `allowed_transitions` is computed
      from `allowed_targets`. `actor_is_system` is derived from
      `SYSTEM_ACTOR_ID`.
    - _Requirements: 11.7, 13.7, 14.1, 14.5, 14.7, 15.7, 15.8, 15.10, 16.8, 16.9_

  - [ ] 6.4 Implement the Referrer, Candidate and Admin job services
    - `app/services/referrer_jobs.py`: every method first checks
      `Role.REFERRER`, then standing through `IdentityClient` and
      `referral_write_gate` (reads included, D5), then builds
      `JobScope(posted_by, source=REFERRAL)`. Not-owned and HL_Posted jobs
      return the same not-found as a missing id. Referral counts requested once
      per page, only for scoped ids, wrapped in `asyncio.wait_for`.
    - `app/services/candidate_jobs.py`: role check, `get_own_lifecycle`,
      `browsing_gate`, then `JobScope(open_only=True)`. Single read checks
      eligibility before existence.
    - `app/services/admin_jobs.py`: `HL_Admin` check, unrestricted scope, one
      `get_standings` call for the distinct Referral `posted_by` ids; on
      `IdentityUnavailable` return `referrer = None`.
    - _Requirements: 6.1, 6.2, 6.3, 6.4, 6.6, 8.7, 8.8, 8.13, 10.2, 11.1, 11.2, 11.3, 11.4, 11.5, 11.6, 11.7, 11.8, 13.1, 13.2, 13.3, 13.4, 13.5, 14.4, 14.5, 14.6, 15.1, 15.2, 15.3, 15.4, 15.6, 15.9, 16.4, 16.5_

  - [ ] 6.5 Implement the `Job_Read_Contract` schemas and `ContractJobService`
    - `app/schemas/job_contract.py`: `JobContractRead`, `JobContractBatchRead`
      and the page envelope, as separate schemas from the other audiences.
      `closed_reason` and `closed_at` set iff `Closed`; `posted_by` as an
      account id only.
    - `app/services/contract_jobs.py`: single read, batch read of up to 100
      ids (de-duplicated, `not_found` listed separately), list with `status`,
      `source`, `is_open`, `posted_by` filters. Jobs returned in every status.
      No outbound call.
    - Put the status semantics text (Requirement 12.6) in the route
      descriptions used by 7.3.
    - _Requirements: 12.2, 12.3, 12.4, 12.5, 12.6, 12.7, 12.8, 12.9, 12.10_

  - [ ] 6.6 Implement the expiry sweep
    - `app/services/expiry.py`: `ExpiryService.run_once` selecting batches with
      `FOR UPDATE SKIP LOCKED`, re-checking on the locked row, closing with the
      system actor, reason `Expired`, `closed_reason`, `closed_at`, one history
      row and a revision bump, committing per batch until empty. `today` comes
      from the injected clock.
    - `app/services/expiry_trigger.py`: `ExpiryTrigger` Protocol,
      `LocalIntervalExpiryTrigger` (ticks at start, then each interval),
      `DisabledExpiryTrigger`, `ManualExpiryTrigger`.
    - _Requirements: 9.2, 9.3, 9.4, 9.7, 9.8_

  - [ ]* 6.7 Write property test for job create and read round trip
    - **Property 10: Job create and read round trip**
    - *(DB)* Valid field sets including Arabic, Hebrew, English and mixed text;
      read returns trimmed values with interior text unchanged, session-derived
      `source` and `posted_by`, `status = Open`, `revision = 1`.
    - **Validates: Requirements 7.1, 7.9, 7.10, 7.11, 8.2**

  - [ ]* 6.8 Write property test for status sequences, history and revision
    - **Property 12: Status sequences preserve history and revision**
    - *(DB)* Random status-change sequences: `Closed` never changes; history
      count is one plus applied transitions; each `from_status` equals the
      previous `to_status`; revision is one plus applied transitions; rejected
      requests change neither.
    - **Validates: Requirements 8.4, 8.6, 8.10, 9.4, 19.4**

  - [ ]* 6.9 Write property test for the expiry sweep
    - **Property 14: Expiry sweep closes exactly the expired jobs, once**
    - *(DB)* Job sets and clock times via `FakeClock` and `ManualExpiryTrigger`:
      exactly the `Open`/`Paused` past-expiry jobs close with reason `Expired`,
      one history row and a revision bump; others unchanged; a second run is a
      no-op.
    - **Validates: Requirements 9.2, 9.4, 9.7, 19.9**

  - [ ]* 6.10 Write property test for edit semantics
    - **Property 16: Edit semantics**
    - *(DB)* Valid patches on `Open`/`Paused` jobs keep absent fields, apply
      present ones, never change `source` or `posted_by`, bump `revision` iff
      something changed; unknown keys (including `source`, `posted_by`,
      `status`, `revision`) give a validation error; any patch on `Closed` is a
      conflict with no change.
    - **Validates: Requirements 7.10, 10.3, 10.4, 10.6, 11.3**

  - [ ]* 6.11 Write property test for edit audit contents
    - **Property 17: Edit audit records names, not values**
    - *(DB)* `changed_fields` equals the set of changed fields, and the
      serialized audit row contains none of the patched values, including the
      description.
    - **Validates: Requirements 10.5**

  - [ ]* 6.12 Write property test for row-level scope
    - **Property 18: Row-level scope**
    - *(DB)* Jobs of both sources and several owners, any account and any
      accepted filter combination: Referrer scope returns only own Referral
      jobs in every status and any other id gets the same not-found as a
      missing one; Candidate scope returns only `is_open` jobs; no filter widens
      either.
    - **Validates: Requirements 8.13, 11.4, 11.5, 11.6, 15.2, 15.6, 16.4, 16.5**

  - [ ]* 6.13 Write property test for list filters against a reference model
    - **Property 19: List filters match a reference model**
    - *(DB)* SQL results equal an in-memory filter for every filter
      combination; the text filter is case-insensitive over title, company and
      skills and treats `%`, `_`, `\` literally.
    - **Validates: Requirements 12.4, 12.5, 14.1, 14.2, 15.5**

  - [ ]* 6.14 Write property test for ordering and pagination
    - **Property 20: Ordering and pagination**
    - *(DB)* Following `next_cursor` for any page size 1 to 100 yields every
      match exactly once, ordered `created_at DESC, id DESC`, identically on
      repeat; history is ascending; a limit above 100 is rejected.
    - **Validates: Requirements 8.12, 11.6, 12.4, 14.2, 14.3, 15.2**

  - [ ]* 6.15 Write property test for the batch read partition
    - **Property 21: Batch read partition**
    - *(DB)* Up to 100 ids (existing, missing, duplicated): `items` and
      `not_found` are disjoint, together equal the de-duplicated input, and each
      item equals the single read; more than 100 ids is rejected.
    - **Validates: Requirements 12.3**

  - [ ]* 6.16 Write property test for revision and contract changes
    - **Property 22: Revision tracks contract changes**
    - *(DB)* Over random edits and status changes, `revision` rises by exactly
      one when the contract payload (excluding `updated_at`) changes and is
      unchanged otherwise; equal revisions mean equal payloads.
    - **Validates: Requirements 8.10, 12.7**

  - [ ]* 6.17 Write property test for per-audience field sets
    - **Property 23: Audience representations contain exactly the permitted fields**
    - *(DB for job generation)* Each audience schema's serialized fields
      include all required fields and none of the excluded ones, including
      `referral_available` iff `Referral`, and `closed_reason`/`closed_at` set
      iff `Closed` in the contract view.
    - **Validates: Requirements 11.7, 12.2, 12.8, 13.7, 14.7, 15.7, 15.8, 15.10, 16.9, 19.10**

- [ ] 7. job-service: API, dependencies and app wiring
  - [ ] 7.1 Implement the error envelope and dependencies
    - `app/api/errors.py`: one envelope with `code`, `message`, `field`,
      `fields`, extras (`current_status`); map every domain error per the
      Error Handling table, and convert FastAPI validation errors with all
      offenders in `fields`. Identical body for every not-found case.
    - `app/api/deps.py`: `get_current_session` (401 before 403, 503 when
      identity is down, 403 for a role outside the three), `require_role`,
      `require_internal_api_key` (`hmac.compare_digest`, 401 before any
      lookup), clock, and getters for the three clients and every service.
    - _Requirements: 6.5, 12.1, 16.1, 16.3, 16.7, 17.5, 17.9_

  - [ ] 7.2 Implement the admin, referrer and candidate routers
    - `app/api/admin_jobs.py`, `referrer_jobs.py`, `candidate_jobs.py` with
      exactly the paths, roles and statuses in the design endpoint table.
      Referrer and candidate lists expose no `posted_by` or `is_open`
      parameter. No route for `PUT`, `PATCH` or `DELETE` on `/history`.
    - Role dependency at the router plus the service-layer rule (never only
      one).
    - _Requirements: 8.11, 8.12, 8.13, 10.1, 10.2, 10.3, 10.7, 11.1, 11.2, 11.3, 11.4, 11.6, 14.1, 14.2, 14.5, 14.6, 15.1, 15.2, 15.6, 15.9, 16.1, 16.2_

  - [ ] 7.3 Implement the internal Job_Read_Contract router
    - `app/api/internal_jobs.py`: `GET /internal/v1/jobs/{job_id}`,
      `POST /internal/v1/jobs/batch`, `GET /internal/v1/jobs` with the key
      dependency, OpenAPI descriptions carrying the status semantics and the
      versioning rule.
    - _Requirements: 12.1, 12.2, 12.3, 12.4, 12.5, 12.6, 12.9_

  - [ ] 7.4 Wire `create_app()` and the router
    - `app/api/router.py` includes all four routers. `create_app()` builds the
      clients once onto `app.state`, selects the referral count source and
      expiry trigger from settings, starts and stops the trigger in `lifespan`,
      installs the handlers, and runs the startup checks from 4.1.
    - The service starts and its tests pass with no peer running (substitute
      clients via `app.dependency_overrides`).
    - _Requirements: 9.2, 13.2, 17.1, 17.8, 19.1_

- [ ] 8. Checkpoint - job-service
  - Run ruff check, ruff format --check, mypy and pytest in
    `backend/services/job-service/`, plus `uv run alembic upgrade head`.
    Ensure all tests pass, ask the user if questions arise.

- [ ] 9. Contract fixtures and candidate-service provider contract
  - [ ] 9.1 Publish the Job_Read_Contract fixtures and drift check (job-service)
    - Under `backend/services/job-service/tests/contract/fixtures/` add
      `job_read_contract.v1.schema.json` (from
      `JobContractRead.model_json_schema()`), `job_read_contract.v1.examples.json`
      (Open HL_Posted; Open Referral with salary; Paused; Closed; Closed by
      `Expired`; past-expiry still Open), `job_read_contract.v1.page.example.json`
      and `job_read_contract.v1.batch.example.json`.
    - `tests/contract/test_job_read_contract_fixture.py` fails when the
      committed schema differs from the generated one and validates every
      example; `UPDATE_CONTRACT_FIXTURES=1` rewrites the schema.
    - _Requirements: 12.9, 19.7_

  - [ ] 9.2 Publish identity-service fixtures and provider contract tests
    - Under `backend/services/identity-service/tests/contract/` add
      `referrer_standing.v1.*.json` (single, batch, no-profile, not-found) and
      `identity_me.v1.example.json`, with `test_standing_contract.py` and
      `test_me_contract.py` validating real responses against them.
    - _Requirements: 5.2, 5.3, 5.4, 5.7, 17.5, 19.7_

  - [ ] 9.3 Add the candidate-service provider contract test (test only)
    - `backend/services/candidate-service/tests/api/test_own_lifecycle_contract.py`:
      for a registered Candidate in each `LifecycleState`, `GET /candidates/me`
      returns 200 with a `lifecycle_state` from the enum; a Candidate with no
      record gets 404. No production change.
    - _Requirements: 15.1, 15.3, 17.6, 19.7_

  - [ ] 9.4 Vendor consumer-side fixtures into job-service
    - Copy the identity standing and `/auth/me` fixtures and a
      `candidate_me.subset.json` (only `lifecycle_state`) into
      `backend/services/job-service/tests/contract/vendored/`, with a README
      stating the owning service of each file.
    - _Requirements: 17.5, 17.6, 19.7_

- [ ] 10. Frontend: API modules, hooks, i18n and shared components
  - [ ] 10.1 Add path constants, API modules, hooks, Zod schemas and error mapping
    - `src/lib/referrers/{paths,referrersApi,useReferrerProfile,useApprovalQueue}.ts`
      and `src/lib/jobs/{paths,jobsApi,useReferrerJobs,useAdminJobs,useCandidateJobs,schemas,errors}.ts`
      with the hooks named in the design. TanStack Query for all server state;
      `useAdminJobs` is an infinite query on `next_cursor`; mutations invalidate
      the matching list and detail keys. TypeScript types for the API shapes
      are written by hand to match the Pydantic schemas.
    - Zod messages are i18n keys. `errors.ts` maps API `code` to i18n keys.
      Only the single `/api` origin is used.
    - _Requirements: 18.1, 18.3, 18.4, 18.5, 18.7, 18.10_

  - [ ] 10.2 Add `referrer` and `jobs` i18n keys in en, ar and he
    - Add the scopes and key sets listed in the design to `en.json`, `ar.json`
      and `he.json` with identical key sets, and extend
      `src/i18n/locales.test.ts` to assert the `referrer` and `jobs` scopes.
    - _Requirements: 18.7_

  - [ ] 10.3 Add `BidiText` and shared referrer and job components
    - `components/BidiText.tsx` (`dir="auto"` span or block) and
      `components/referrers/{ApprovalStateBadge,DeclineForm,ReferrerProfileForm}.tsx`,
      `components/jobs/{JobForm,SkillListInput,JobFilters,JobCard,JobStatusBadge,JobSourceBadge,ReferralAvailableBadge,JobStatusControls,ReferralCountSlot,StatusHistoryTable}.tsx`.
    - Function components, named exports, one per file, logical Tailwind
      utilities only (`ms-*`, `me-*`, `ps-*`, `text-start`, `border-s`). URLs
      and currency codes in a `dir="ltr"` span. `JobStatusControls` renders only
      the server's `allowed_transitions`. `ReferralCountSlot` shows the number
      or `t("jobs.referralCount.unavailable")`.
    - _Requirements: 13.6, 18.3, 18.6, 18.7, 18.8_

  - [ ] 10.4 Add the narrow 403 exception to the auth interceptor
    - In `installAuthInterceptors`, leave a 403 whose body `error.code` is
      `browsing_not_available` or `referrer_not_approved` to the calling page
      without navigating; every other 403 still goes to `/not-authorized`, and
      401 behavior is unchanged.
    - Update `src/lib/api.test.ts` to cover both the exception and the
      unchanged default.
    - _Requirements: 18.2, 18.5, 18.11_

- [ ] 11. Frontend: Referrer pages
  - [ ] 11.1 Implement `ReferrerProfilePage`
    - `src/pages/ReferrerProfilePage.tsx`: profile form on a 404, otherwise the
      approval state badge, state explanation and, when declined, the decline
      message; editable only while `Pending_Approval`. Field errors from the
      `fields` array render beside inputs.
    - _Requirements: 1.4, 2.1, 2.4, 2.6, 18.1, 18.7, 18.8_

  - [ ] 11.2 Implement `ReferrerJobsPage` and `ReferrerJobFormPage`
    - `ReferrerJobsPage`: reads the profile first; while `Pending_Approval` or
      `Declined` it shows the explanation (with the decline message) and does
      not render posting controls or call job endpoints. When `Approved` it
      shows the own-jobs list, referral count slot, and status controls.
    - `ReferrerJobFormPage` handles create and edit (`/referrer/jobs/new`,
      `/referrer/jobs/:jobId/edit`). A 409 renders a conflict message.
    - _Requirements: 11.1, 11.3, 11.7, 13.6, 18.2, 18.3, 18.6, 18.7, 18.8_

- [ ] 12. Frontend: HL_Admin pages
  - [ ] 12.1 Implement `AdminReferrerQueuePage`
    - Queue with contact email and submitted time, approve control, and a
      decline control that requires a message before submit.
    - _Requirements: 4.1, 4.4, 4.5, 4.6, 18.4, 18.7_

  - [ ] 12.2 Implement the admin job pages
    - `AdminJobsPage` (filters by source, status and text; cursor paging; the
      `referrer = null` case shows `jobs.admin.referrerUnavailable`),
      `AdminJobDetailPage` (fields, status history table, status controls from
      `allowed_transitions`), `AdminJobFormPage` (create and edit). No
      referral count, candidate or score data is displayed.
    - _Requirements: 10.1, 10.3, 14.1, 14.2, 14.4, 14.5, 18.4, 18.6, 18.7, 18.8_

- [ ] 13. Frontend: Candidate pages
  - [ ] 13.1 Implement `CandidateJobsPage` and `CandidateJobDetailPage`
    - Open job list with filters (source, type, seniority, remote, text),
      "Referral available" marker for Referral jobs, and detail view. Show
      `t("jobs.candidate.notAvailable")` on a 403 `browsing_not_available` and a
      retry message on 503. No Apply control, score or band.
    - _Requirements: 15.5, 15.7, 15.10, 18.5, 18.7, 18.8_

- [ ] 14. Frontend: routes, guards and navigation
  - [ ] 14.1 Register routes and navigation links
    - Add every route in the design table to `App.tsx` under the existing
      `RouteGuard` groups (`Referrer`, `HL_Admin`, `Candidate`). Keep
      `/admin/jobs/:jobId/ranking` from spec 10 working.
    - Add role links to `AccountPage` (Referrer: profile and jobs; Candidate:
      jobs) and to `AdminPage` (referrer queue, jobs view).
    - _Requirements: 18.1, 18.3, 18.4, 18.5, 18.9_

- [ ] 15. Frontend tests
  - [ ]* 15.1 Write page and component tests
    - Page tests: profile form on 404; pending and declined messages hiding
      posting controls and making no job calls; approved list; queue approve and
      decline requiring a message; candidate not-available and retry states.
    - `JobStatusControls.test.tsx` renders exactly `allowed_transitions`;
      `ReferralCountSlot.test.tsx` number versus localized unavailable message.
    - _Requirements: 11.7, 13.6, 18.1, 18.2, 18.3, 18.4, 18.5, 18.6_

  - [ ]* 15.2 Write RTL, bidi, route guard and source-scan tests
    - `BidiText` sets `dir="auto"`; pages render under `ar` and `he` with
      `dir="rtl"`; a grep-style test finds no physical `left`/`right`/`ml-`/`mr-`
      classes in the new files; `RouteGuard` tests for Referrer, Candidate and
      unauthenticated access to each route group; a scan that no new file
      contains `localhost:800` or `X-Internal`.
    - _Requirements: 18.8, 18.9, 18.10_

- [ ] 16. RBAC, lifecycle, API, contract and structure tests
  - [ ]* 16.1 Write identity API tests and extend the RBAC matrix
    - `tests/api/test_referrers_api.py`, `test_admin_referrers_api.py`,
      `test_internal_referrers_api.py`: success, validation, 401, 403, 404, 409
      per endpoint; extend `tests/api/test_rbac.py` for every role.
    - _Requirements: 1.4, 1.5, 1.6, 2.2, 4.9, 5.5, 5.6, 16.6, 19.3, 19.6_

  - [ ]* 16.2 Write identity service, notifier and migration tests
    - `tests/services/test_referrers.py` (atomic profile + audit, duplicate
      submit, concurrent approve and decline where one wins, notifier failure
      keeps state, Disabled and Unverified referrers cannot submit),
      `tests/alembic/` upgrade and downgrade of `0005_referrer_profile`, and
      shared template conformance for the two new ids in all three locales.
    - _Requirements: 1.7, 3.5, 3.7, 4.7, 4.8, 4.10, 17.10, 19.5_

  - [ ]* 16.3 Write property test for the internal key gate
    - **Property 7: Internal key gate**
    - For both identity `/internal/v1/referrers*` and job-service
      `/internal/v1/jobs*`: any missing, empty or arbitrary key gives 401 and
      runs no lookup; only the configured key reaches the handler.
    - **Validates: Requirements 5.6, 12.1**

  - [ ]* 16.4 Write property test for the exhaustive authorization matrix
    - **Property 28: Authorization matrix**
    - Enumerate every endpoint across identity and job-service times every
      caller kind (HL_Admin, Referrer approved, pending, declined, no profile,
      Candidate `Approved_Active`, Candidate in each other state, no valid
      session) and assert the design matrix; 401 precedes 403.
    - **Validates: Requirements 1.6, 4.9, 6.5, 10.2, 11.2, 14.6, 15.9, 16.1, 16.2, 16.3, 16.6, 19.3**

  - [ ]* 16.5 Write job-service API tests per endpoint
    - `tests/api/test_admin_jobs_api.py`, `test_referrer_jobs_api.py`,
      `test_candidate_jobs_api.py`, `test_internal_jobs_api.py`: success,
      validation (`fields` lists all offenders), 401, 403, 404, 409, 503;
      405 on write verbs for `/history`; no cross-request caching of standing
      (identity fake call counts).
    - _Requirements: 6.4, 8.11, 10.6, 11.4, 13.4, 14.4, 15.4, 19.6_

  - [ ]* 16.6 Write job lifecycle, expiry and immutability tests
    - Every status pair against the table appends exactly one history row on
      success and none on rejection; concurrent status changes (one wins);
      expiry day boundary and a past-expiry job excluded from browsing before
      the sweep; the immutable-history trigger rejects `UPDATE` and `DELETE`;
      `0002_job_tables` upgrade, downgrade and re-upgrade.
    - _Requirements: 8.5, 8.9, 8.11, 9.2, 9.3, 9.7, 17.10, 19.4, 19.9_

  - [ ]* 16.7 Write client and failure-behavior tests
    - `tests/clients/test_identity_client.py`, `test_candidate_client.py`,
      `test_referral_counts.py` with `httpx.MockTransport` faults (timeout,
      connection refused, 500, malformed body, unknown role, 401). Assert
      referral writes and Referrer reads fail closed, candidate browsing fails
      closed, the count degrades to `unavailable`, and the admin list degrades
      to `referrer = null`; no internal URL appears in any response.
    - _Requirements: 6.3, 6.7, 13.4, 14.4, 15.4, 17.9, 19.8_

  - [ ]* 16.8 Write consumer-side contract tests in job-service
    - Validate `resolve_session`, `get_standing`, `get_standings` and
      `get_own_lifecycle` against the vendored fixtures from 9.4, and the
      documented fault statuses.
    - _Requirements: 17.5, 17.6, 19.7, 19.8_

  - [ ]* 16.9 Write property test for the contract schema round trip
    - **Property 24: Contract schema round trip**
    - Generated `JobContractRead` and `ReferrerStandingRead` serialize to JSON,
      validate against the committed JSON Schema fixture, and parse back equal.
    - **Validates: Requirements 12.2, 12.9, 19.7**

  - [ ]* 16.10 Write structure, config and env-example tests
    - `tests/structure/test_boundaries.py`: no `httpx` import outside
      `app/clients/`; no import of another service's package; no identity or
      candidate table in `Base.metadata`; no `referrer_name` or
      `approval_state` column on `job`. `tests/core/test_config.py` and
      `test_env_example.py`: defaults, bounds, startup refusals, every setting
      documented.
    - _Requirements: 6.7, 17.1, 17.2, 17.3, 17.4, 17.7, 19.2_

  - [ ]* 16.11 Add the opt-in live peer smoke test
    - `tests/integration/test_live_peers.py`, run only when
      `RUN_LIVE_PEER_TESTS=1` with both peers and Postgres up: register and
      approve a Referrer, create a referral job, approve a Candidate, browse the
      job. Skipped otherwise; never runs in CI.
    - _Requirements: 17.8, 19.1_

- [ ] 17. Final checkpoint - Ensure all tests pass
  - Run the four backend checks in identity-service, job-service,
    candidate-service and `backend/shared/`, and the frontend checks from
    `frontend/`. Ensure all tests pass, ask the user if questions arise.

## Notes

- Tasks marked with `*` are optional and can be skipped for a faster MVP. The
  contract fixtures (9.1 to 9.4) and the interceptor test (in 10.4) are not
  optional because they are published artifacts or changed behavior.
- Each task cites the requirement clauses it satisfies for traceability.
- Property tests marked *(DB)* need `DATABASE_URL`; all others run without it.
- Spec 10's provisional job contract differs from `Job_Read_Contract`. The
  adapter belongs to spec 10 and is not part of this plan.
- The `job-changed` push event (Open Question 12) is not implemented; consumers
  poll by `revision`.

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "4.1", "9.3"] },
    { "id": 1, "tasks": ["1.2", "1.3", "4.2", "5.1"] },
    { "id": 2, "tasks": ["1.4", "1.5", "2.2", "4.3", "5.2", "5.3", "5.4"] },
    { "id": 3, "tasks": ["2.1", "5.5", "5.6", "5.7", "5.8", "5.9", "5.10", "5.11", "6.1", "6.2", "6.3", "6.6", "10.1", "10.2", "10.3", "10.4"] },
    { "id": 4, "tasks": ["2.3", "2.4", "2.5", "2.6", "2.7", "6.4", "6.5", "6.7", "6.8", "6.9", "6.10", "6.11", "6.13", "6.14", "11.1", "11.2", "12.1", "12.2", "13.1"] },
    { "id": 5, "tasks": ["6.12", "6.15", "6.16", "6.17", "7.1", "9.2", "14.1"] },
    { "id": 6, "tasks": ["7.2", "7.3", "9.1", "15.1", "15.2", "16.1", "16.2"] },
    { "id": 7, "tasks": ["7.4", "9.4"] },
    { "id": 8, "tasks": ["16.3", "16.4", "16.5", "16.6", "16.7", "16.8", "16.9", "16.10", "16.11"] }
  ]
}
```
