# Implementation Plan: Referral Requests

**Status:** approved (2026-12-04)

## Overview

Referral requests are implemented inside `application-service`, which owns the
`ReferralRequest` and `ReferralRequestHistoryEntry` data. The feature reads jobs,
candidates and contact details only through typed clients in `app/clients/`. No
new service, no AWS resource, no SQS and no new thread kind is added. Languages
are fixed by the design: Python 3.12 (FastAPI, SQLAlchemy 2 async, Alembic,
pytest, Hypothesis) for the backend and TypeScript (React 19, TanStack Query,
RHF + Zod, react-i18next, Vitest) for the frontend.

Order: persistence, clients, pure transition table, create, transitions, the
three role APIs, notifications, authorization and leakage tests, frontend
foundation, the three role UIs, navigation and RTL tests, local end-to-end test,
final validation.

Conventions for every task:

- Backend paths are relative to `backend/services/application-service/` and
  follow `structure.md`: routers in `app/api/`, logic in `app/services/`,
  outbound calls only in `app/clients/`, models in `app/models/`, schemas in
  `app/schemas/`.
- Exactly one Alembic revision is added (task 1.3), generated with autogenerate
  and reviewed by hand. Apply it to an empty database to prove it runs alone.
- Never import another service's code. Nothing referral-related goes into
  `backend/shared/`.
- Every new setting goes into `.env.example`.
- Every user-facing frontend string uses `t('referrals.*')` keys with EN, AR and
  HE entries.
- A backend task is done when `uv run ruff check .`, `uv run ruff format
  --check .`, `uv run mypy .` and `uv run pytest` pass in each affected
  service. A frontend task is done when `npm run lint && npm run format:check
  && npm run typecheck && npm run test && npm run build` pass in `frontend/`.
- Property-based tests use Hypothesis with `@settings(max_examples=100)` and a
  comment `# Feature: referral-requests, Property N: ...`.

## Tasks

- [x] 1. Application-service: enums, models and the single Alembic revision
  - [x] 1.1 Verify the Job_Read_Contract exposes `source` and `posted_by`
    - Inspect `backend/services/job-service/app/schemas/job_contract.py`: `JobContractRead` already carries `source` and `posted_by`, so no job-service change is expected
    - Only if either field is missing, add it as an additive change under the contract's existing version and confirm every existing consumer's contract test still passes
    - Record the outcome in the task's commit message
    - _Requirements: 11.2, 11.12_

  - [x] 1.2 Add enums and the ReferralRequest and ReferralRequestHistoryEntry models
    - Add `ReferralStatus` and `ReferralActorKind` to `app/models/enums.py`
    - Create `app/models/referral_request.py` with both models, the columns, `uq_referral_request_candidate_job` and the indexes from the design
    - Make `candidate_account_id` and `job_id` immutable after set (ORM listener), and make the history model raise on update and delete
    - Export both models from `app/models/__init__.py` so Alembic autogenerate sees them
    - _Requirements: 2.1, 2.5, 2.7, 3.11, 4.2, 4.8, 11.1_

  - [x] 1.3 Generate and review the Alembic revision
    - Run autogenerate for `referral_request` and `referral_request_history`, then review by hand: status CHECK constraint, partial index on `owning_referrer_account_id`, history FK
    - Verify upgrade on an empty database and downgrade
    - Extend `tests/test_migrations.py` to assert both tables and the unique constraint exist
    - _Requirements: 2.5, 11.1_

  - [ ]* 1.4 Write unit tests for the models
    - Immutability of `candidate_account_id` and `job_id`
    - History entries cannot be updated or deleted
    - Unique constraint rejects a second row for the same pair in every status
    - _Requirements: 2.1, 2.5, 2.7, 4.2_

- [x] 2. Application-service: typed client additions and contract tests
  - [x] 2.1 Extend the job client with `source` and `posted_by`
    - Add `source: str` and `posted_by: UUID` to `JobSnapshot` and `_JobRead` in `app/clients/job.py`, and to `to_snapshot`
    - Treat a missing field or wrong type as `JobUnavailableError`, with no inferred default
    - Update existing fakes in `tests/fakes.py` so current tests still pass
    - _Requirements: 1.3, 7.1, 7.4, 11.2, 11.8_

  - [x] 2.2 Add `get_candidate_summary` to the candidate client
    - Add a single-identifier method to `CandidateClient` and `HttpCandidateClient` that calls the existing lookup contract with one id and returns the full name and candidate record id
    - Return an explicit unavailable outcome on timeout, unreachable, error or malformed response
    - Do not persist or log the name
    - _Requirements: 6.5, 8.4, 11.3, 11.5, 11.8, NFR 2.2_

  - [x] 2.3 Add `get_hl_recipients` to the identity client
    - `app/clients/identity.py` has `get_contact` but no HL recipients call; add `get_hl_recipients()` calling the existing `GET /internal/v1/hl-recipients` of identity-service, returning `Recipient` items with account id, email and locale
    - Apply the configured timeout; map timeout, unreachable, error and malformed responses to `IdentityUnavailableError`
    - Add the fake implementation to `tests/fakes.py`
    - _Requirements: 9.1, 9.4, 11.4, 11.5, 11.8, 11.12_

  - [x] 2.4 Add contract fixtures and client tests
    - Extend `tests/contracts/job_read_contract_v1.json` with `source` and `posted_by` and add fixtures for the candidate lookup and HL recipients responses
    - Client tests for success, timeout, unreachable, error status and malformed body for each of the three clients
    - Assert the unavailable result and that no internal address or key appears in any raised message
    - _Requirements: 11.5, 11.6, 11.7, 11.8, 11.11, 13.8_

- [x] 3. Application-service: pure transition table
  - [x] 3.1 Implement `app/services/referral_transitions.py`
    - `TRANSITIONS` as data with the five permitted triples, `TERMINAL`, `ACTIVE`, `decide(actor, frm, to)` and `allowed_targets(actor, frm)`
    - No FastAPI, database or clock imports
    - _Requirements: 3.1, 3.2, 3.3, 3.8_

  - [x] 3.2 Write the exhaustive 48-combination test
    - Parametrize over all 4 x 4 x 3 combinations of from-status, to-status and actor kind
    - Assert exactly the five table triples return True and the other 43 return False, including same-status and every move out of a terminal status
    - Assert `ReferralActorKind.CANDIDATE` is never permitted
    - _Requirements: 3.2, 3.3, 3.4, 3.8, 13.3_

  - [ ]* 3.3 Write property test for transition table totality and exclusivity
    - **Property 1: Transition table totality and exclusivity**
    - **Validates: Requirements 3.2, 3.3, 3.4, 13.3**

- [x] 4. Application-service: create referral request
  - [x] 4.1 Add referral errors
    - In `app/services/errors.py` add `JobNotReferralJob` and `JobNotOpenForReferral` as `Conflict` subclasses, plus conflict errors for an existing active and an existing answered request carrying the existing id and status
    - Map them in `app/api/errors.py` to the single error envelope with the codes `job_not_referral`, `job_not_open`, `referral_request_active`, `referral_request_answered`
    - _Requirements: 1.7, 1.8, 2.2, 2.3, 10.7_

  - [x] 4.2 Implement `ReferralRequestService.create`
    - Create `app/services/referral_requests.py` with the service holding the session, the three clients and the clock
    - Check in the order of 1.13: lifecycle via `get_own_lifecycle`, job via `get_job`, referral job, open, existing request; call peers before the write and never inside a held transaction
    - Insert the request and its creation history entry in one commit; take actor and candidate id only from the Session
    - Translate `IntegrityError` on `uq_referral_request_candidate_job` into the existing-request conflict by re-reading the surviving row; existing request wins over not-open
    - Map any client unavailability to `DependencyUnavailable` with nothing written
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 1.8, 1.11, 1.12, 1.13, 1.14, 2.2, 2.3, 2.4, 2.8, 2.9, 11.6_

  - [x] 4.3 Write service tests for create
    - Success returns status `Requested`; each lifecycle state other than `Approved_Active` and no candidate record gives forbidden; unknown job, non-referral job, closed job
    - Duplicate in each of the four statuses returns the right conflict code with id and status; a duplicate on a now-closed job returns the duplicate conflict
    - 10 simultaneous identical creates with `asyncio.gather` and separate sessions produce one request, one history entry and 9 conflicts
    - Dependency unavailable leaves no rows and allows a later retry
    - _Requirements: 1.1, 1.5, 1.6, 1.7, 1.8, 1.14, 2.2, 2.3, 2.4, 2.8, 2.9, 13.2_

  - [ ]* 4.4 Write property test for one request per candidate and job
    - **Property 3: One active-or-terminal request per Candidate/Job pair**
    - **Validates: Requirements 2.1, 2.2, 2.3, 2.4, 2.5**

- [x] 5. Application-service: forward, decline and respond transitions
  - [x] 5.1 Implement `forward`, `decline_admin` and `respond`
    - Add the three methods to `ReferralRequestService`, each locking the row with `SELECT ... FOR UPDATE`, evaluating `decide`, applying the status change and appending one history entry in one commit, with `status_changed_at` equal to the history timestamp
    - `forward` reads the job at call time, requires open, Referral source and a `posted_by`, then stores `owning_referrer_account_id` and `forwarded_at`; it does not call the job client when the status already forbids it
    - `decline_admin` and `respond` never call the job client and never require the job to be open; a decline after forwarding keeps `owning_referrer_account_id` and `forwarded_at`
    - Reject a Role not permitted before evaluating the status; reject a repeated or terminal transition with `TransitionNotPermitted` carrying the current status
    - _Requirements: 3.4, 3.6, 3.7, 3.8, 3.9, 3.12, 3.13, 4.1, 7.1, 7.3, 7.4, 7.5, 7.6, 7.7, 7.9, 7.11, 8.8, 8.9, 8.10, 8.11, 8.13_

  - [x] 5.2 Write service tests for transitions
    - Apply all 48 combinations against real rows through the service: the five succeed, the other 43 are rejected with conflict or forbidden, with the status unchanged and no history entry
    - Each success appends exactly one history entry with previous status, new status, actor id, actor kind and a Clock timestamp
    - 2 simultaneous transitions on one request apply exactly one
    - Forward fails closed on a closed job, a non-referral job, a missing `posted_by` and an unavailable job client, leaving the request in `Requested`
    - HL decline after forwarding keeps the owning referrer; a Referrer response succeeds on a closed job
    - _Requirements: 3.4, 3.6, 3.7, 3.12, 4.1, 4.7, 7.3, 7.4, 7.5, 7.7, 8.10, 8.13, 13.3, 13.4_

  - [x] 5.3 Write property test for history entries per transition
    - **Property 2: Creation and every transition appends exactly one history entry**
    - **Validates: Requirements 1.2, 3.6, 4.1, 4.7, 13.4**

- [x] 6. Application-service: Candidate API and schemas
  - [x] 6.1 Add Candidate schemas
    - Create `app/schemas/referral_candidate.py` with `ReferralRequestCreateIn` (`extra="forbid"`, strict boolean consent, valid UUID job id), `ReferralHistoryCandidateRead` and `ReferralRequestCandidateRead`
    - Omit the owning referrer, referral link, `posted_by` and every HL_Admin id from the schemas by construction
    - _Requirements: 1.9, 1.10, 1.15, 4.4, 5.9, 10.6_

  - [x] 6.2 Add Candidate read methods to the service
    - Add `list_own`, `get_own`, `get_own_for_job` and `own_history` to `ReferralRequestService`, scoped by the Session's candidate id and ordered by `status_changed_at` desc then id desc, keyset-paged with a size of 1 to 100 and a default of 20, including `total_count`
    - Enrich with job title and company name through one batched `get_jobs` per page; when the client is unavailable return the rows with `job_details_available = false`
    - Never call the candidate client; return a not-found with an identical body for another candidate's row and for a missing row
    - _Requirements: 4.3, 4.4, 4.5, 5.1, 5.2, 5.3, 5.4, 5.5, 5.6, 5.7, 5.8, 5.10, 5.11, 5.12_

  - [x] 6.3 Add the Candidate router and wiring
    - Create `app/api/candidate_referral_requests.py` with `POST`, list, `by-job/{job_id}` (registered before `/{id}`), detail and history endpoints under a router-level `require_role(Candidate)`
    - Add `get_referral_request_service` to `app/api/deps.py` and include the router in `app/api/router.py`
    - _Requirements: 1.1, 5.1, 5.5, 5.6, 4.4, 10.1, 10.2_

  - [x] 6.4 Write API tests for the Candidate endpoints
    - Create, list, by-job (404 when none), detail and history responses, page size bounds and invalid cursor validation
    - Extra body field, missing, `false` and non-boolean consent, and malformed job id return validation errors naming the field
    - Existing requests remain readable for a Candidate who is no longer `Approved_Active` and while the candidate service is down
    - Another candidate's request and a missing request return identical not-found bodies
    - _Requirements: 1.9, 1.10, 1.15, 5.1, 5.3, 5.4, 5.5, 5.8, 5.10, 5.11, 13.2_

- [x] 7. Application-service: HL Admin API and schemas
  - [x] 7.1 Add HL Admin schemas
    - Create `app/schemas/referral_admin.py` with `ReferralRequestAdminListItem`, `AdminReferralRequestPage` (`total_count`, `requested_count`), `ReferralHistoryAdminRead` and `ReferralRequestAdminDetail`
    - No admin note, one-on-one write-up, assessment, score or referral link field exists on any of them
    - _Requirements: 6.9, 6.10, 4.3_

  - [x] 7.2 Add HL Admin read methods to the service
    - Add `list_admin` with optional AND-combined filters on status, job id, candidate account id and an inclusive created range, a rejected inverted range, keyset paging, and two COUNT queries for `total_count` and `requested_count`
    - Add `get_admin` returning fields, ordered history, job fields and candidate summary
    - Enrich a page with at most one batched job call and one batched candidate lookup; set `job_details_available` and `candidate_details_available` independently when a contract is down or has no record
    - _Requirements: 4.3, 6.1, 6.2, 6.3, 6.4, 6.5, 6.6, 6.7, 6.8_

  - [x] 7.3 Add the HL Admin router
    - Create `app/api/admin_referral_requests.py` with list, detail, `forward` and `decline` endpoints under `require_role(HL_Admin)`; forward and decline bodies are empty and reject any field
    - Include the router in `app/api/router.py`
    - _Requirements: 6.1, 6.5, 7.1, 7.6, 7.8, 7.10, 7.12, 10.1, 10.2_

  - [x] 7.4 Write API tests for the HL Admin endpoints
    - Each filter alone and combined, inverted range, bad status, bad uuid, page size bounds, counts and empty page
    - Batched enrichment makes one job call and one candidate lookup per page; degraded rows carry the right marker and keep history
    - Forward and decline success and every rejection; non-admin Roles get forbidden and the request is unchanged
    - _Requirements: 6.1, 6.2, 6.3, 6.4, 6.7, 6.8, 7.1, 7.6, 7.8, 7.10, 7.11, 7.12_

- [x] 8. Application-service: Referrer API and schemas
  - [x] 8.1 Add Referrer schemas
    - Create `app/schemas/referral_referrer.py` with `ReferralResponseIn` (`Literal["Referred", "Declined"]`, `extra="forbid"`) and `ReferralRequestReferrerRead` carrying only the fields in the design
    - No candidate field other than `candidate_full_name`, no history and no actor id
    - _Requirements: 8.4, 8.12, 8.14, 10.6_

  - [x] 8.2 Add Referrer read methods to the service
    - Add `list_referrer` and `get_referrer` filtering by `owning_referrer_account_id = session.account_id`, optional status filter, ordered by `forwarded_at` desc then id desc, with the same paging rules
    - Enrich with job title and company name and the candidate's full name; return the row with the unavailable markers when a contract fails
    - Return the identical not-found for unforwarded, another referrer's and missing rows
    - _Requirements: 8.1, 8.2, 8.3, 8.4, 8.5, 8.6, 8.7, 10.5_

  - [x] 8.3 Add the Referrer router
    - Create `app/api/referrer_referral_requests.py` with list, detail and `respond` endpoints under `require_role(Referrer)`
    - Provide no Referrer endpoint that lists or reads candidates, applications, history or unforwarded requests
    - Include the router in `app/api/router.py`
    - _Requirements: 4.6, 8.1, 8.4, 8.8, 8.9, 8.12, 8.15, 10.1, 10.2_

  - [ ]* 8.4 Write property test for referrer visibility
    - **Property 4: Referrer visibility is exactly the owning Referrer's forwarded set**
    - **Validates: Requirements 8.1, 8.6, 8.7, 10.2, 10.5**

  - [ ]* 8.5 Write property test for role-restricted fields
    - **Property 5: Role-restricted fields never appear outside their Role**
    - **Validates: Requirements 4.4, 4.6, 5.9, 6.9, 8.14, 8.16, 10.6, 10.8**

  - [x] 8.6 Write API tests for the Referrer endpoints
    - List and detail show only own forwarded requests in every status; terminal requests are read-only
    - Respond with `Referred` and `Declined`, repeated response, response to a non-`Sent_To_Referrer` request, extra field, concurrent responses
    - Unforwarded, other-referrer and missing requests give byte-identical not-found bodies; the history endpoint is forbidden
    - _Requirements: 4.6, 8.1, 8.6, 8.7, 8.8, 8.9, 8.11, 8.12, 8.13, 13.5_

- [x] 9. Application-service: notifications
  - [x] 9.1 Add the referral notifier and templates
    - Create `app/services/referral_notifications.py` with a notifier for the three events: created (each HL recipient), forwarded (owning referrer) and outcome (candidate, `Referred` and `Declined`)
    - Add EN, AR and HE templates following how `application_nudge` is registered; the Declined text is identical whichever Role declined
    - Idempotency key `referral-request:{id}:{to_status}` per recipient; content has no candidate name or email, no referral link and no referrer identity; the outcome email omits job title and company when the job client is unavailable
    - Never log a recipient address; fall back to English for a missing or unsupported locale
    - _Requirements: 9.1, 9.2, 9.3, 9.4, 9.5, 9.6, 9.8, 9.9, 9.12, NFR 2.2_

  - [x] 9.2 Send notifications after commit
    - Call the notifier from `create`, `forward`, `decline_admin` and `respond` only after the commit; a delivery failure, missing recipient or unavailable identity contract is recorded for retry through the shared email capability and never changes the caller's result
    - Add any new settings (link base URL, if not already present) to `.env.example`
    - _Requirements: 9.1, 9.2, 9.3, 9.7, 9.9, 9.10, 9.11, NFR 1.2_

  - [x] 9.3 Write notification tests
    - Exactly one email per recipient on create, forward, Referred and Declined, and none for any other transition
    - Each of EN, AR and HE; retry sends no second email; Declined text identical for HL and Referrer declines
    - Transition stays committed when delivery fails or identity is down; no email body contains the candidate name or email, the referral link or the referrer identity
    - _Requirements: 9.1, 9.2, 9.3, 9.4, 9.5, 9.6, 9.9, 9.10, 9.11, 9.12, 13.7_

- [x] 10. Application-service: authorization and leakage tests
  - [x] 10.1 Write authorization tests across all endpoints
    - Parametrized over every endpoint and every Role: no or invalid session gives unauthenticated before any Role check; a Role not permitted gives forbidden before any row lookup
    - Only HL_Admin can forward or decline for HL; removing the router role check or the service row filter is covered by a separate test for each
    - Identity unavailable during session verification gives `Dependency_Unavailable` and returns no data; a changed owning referrer or Role applies on the next request
    - _Requirements: 10.1, 10.2, 10.3, 10.4, 10.5, 10.11, 10.12, 11.7, 13.5_

  - [x] 10.2 Write leakage, no-thread and OpenAPI tests
    - Candidate payloads never contain the owning referrer, referral link, `posted_by` or an HL_Admin id; Referrer payloads contain no candidate field other than the full name; HL_Admin payloads contain no note, write-up, assessment, score or referral link; errors contain no stack trace, internal address or internal key
    - Negative test: no endpoint, table or field lets a Candidate and a Referrer communicate, creating, forwarding or answering a request creates no thread of any kind, and no Application row is created or changed
    - The OpenAPI schema publishes the three role schemas as separate components referenced by each Role's endpoints (11.10 as amended 2026-12-05)
    - _Requirements: 5.9, 6.9, 8.14, 8.16, 10.6, 10.7, 10.8, 10.9, 10.10, 11.10, 11.11, 13.6_

- [x] 11. Frontend foundation
  - [x] 11.1 Add route constants, types, Zod schemas and the API module
    - Create `lib/referrals/paths.ts`, `schemas.ts` (mirroring the three Read schemas, strict) and `referralsApi.ts` (axios, mirroring `applicationsApi.ts`)
    - Add the six route entries to `lib/routes/routes.ts`
    - _Requirements: 12.15, 11.10_

  - [x] 11.2 Add TanStack Query hooks
    - Create `useCandidateReferralRequests.ts`, `useAdminReferralRequests.ts` and `useReferrerReferralRequests.ts` with list, detail, history and by-job queries and the create, forward, decline and respond mutations
    - Invalidate the affected queries on success and on conflict, forbidden, not-found and unavailable results so the shown status matches the server
    - _Requirements: 12.4, 12.13_

  - [x] 11.3 Add the `referrals` i18n namespace
    - Add the same key set to `en.json`, `ar.json` and `he.json`: status labels (with `requestedCandidate` rendering "With HL"), confirmation copy, empty, loading and error states, filter labels, "details unavailable" and error messages per rejection kind
    - _Requirements: 12.5, 12.14, 12.16_

  - [ ]* 11.4 Write tests for the foundation
    - Zod schemas accept valid payloads and reject extra and missing fields
    - Locale files have identical `referrals` key sets in all three languages
    - Hooks invalidate and refetch after a rejected mutation
    - _Requirements: 12.13, 12.16_

- [x] 12. Candidate UI
  - [x] 12.1 Add shared referral components
    - `components/referrals/ReferralStatusBadge.tsx` reusing `StatusBadge` styling, with a text label for every status and "With HL" for `Requested` in the Candidate view
    - `components/referrals/ReferralHistoryList.tsx` reusing the `ApplicationTimelineList` pattern
    - Wrap job titles, company names and candidate names in `BidiText`
    - _Requirements: 12.5, 12.6, 12.17, 12.18, 12.21_

  - [x] 12.2 Add the Request referral control to the job detail page
    - Create `components/referrals/RequestReferralControl.tsx` with a `ConfirmDialog` stating HL review, name sharing and that the application is made on the company's site; submit job id and consent only on confirm
    - Show it on `CandidateJobDetailPage` next to `ApplyButton` only when lifecycle is `Approved_Active`, the job is a referral job, open, and no request exists; otherwise show the status label
    - Disable the confirm action while submitting; cancel or dismiss submits nothing
    - _Requirements: 12.1, 12.2, 12.3, 12.4, 12.5, 12.13, 12.19_

  - [x] 12.3 Add the Candidate list and detail pages
    - Create `CandidateReferralRequestsPage` and `CandidateReferralRequestDetailPage` using `Page`, `PageStates` and the history list; show the job title, company, status and last change date, and the "details unavailable" placeholder when marked
    - Show no referrer identity or contact control; link to the existing Candidate to HL thread page where a conversation link is shown
    - _Requirements: 12.6, 12.10, 12.11, 12.12, 12.14, 12.20_

  - [x] 12.4 Write Candidate UI tests
    - Control visibility for each combination of lifecycle, referral job, open and existing request; nothing submitted before confirm; cancel submits nothing
    - Loading, empty and error states, the list order, history order and the unavailable placeholder
    - _Requirements: 12.1, 12.2, 12.3, 12.6, 12.12, 12.14, 13.9_

- [x] 13. HL Admin UI
  - [x] 13.1 Add the Admin forward and decline controls
    - Create `components/referrals/ForwardDeclineControls.tsx` with two `ConfirmDialog` steps; Forward enabled only for `Requested`, Decline enabled for `Requested` and `Sent_To_Referrer`, both disabled for terminal statuses; confirm disabled while in flight
    - _Requirements: 12.4, 12.8, 12.13, 12.19_

  - [x] 13.2 Add the Admin queue and detail pages
    - Create `AdminReferralRequestsPage` with `DataTable` and `FilterToolbar` (status, job id, candidate id, created range), pages of 20, the `Requested` count and total count, an empty state with clear filters, and a retry on error
    - Create `AdminReferralRequestDetailPage` showing candidate and job context, the full history and the controls; show the placeholder for each unavailable detail separately
    - _Requirements: 12.7, 12.8, 12.12, 12.14, 12.20, 12.21_

  - [x] 13.3 Write Admin UI tests
    - Filters build the right query; counts render; the controls are enabled only for statuses in the transition table
    - Forward and decline confirmations, in-flight disable, conflict closes the dialog and reloads
    - Loading, empty, error and unavailable-detail states
    - _Requirements: 12.4, 12.7, 12.8, 12.12, 12.13, 12.14, 13.9_

- [x] 14. Referrer UI
  - [x] 14.1 Add the Referrer response controls
    - Create `components/referrals/ReferrerResponseControls.tsx` with "Mark as referred" and "Decline" `ConfirmDialog` steps, shown only while the status is `Sent_To_Referrer` and absent for terminal statuses
    - _Requirements: 12.4, 12.9, 12.13, 12.19_

  - [x] 14.2 Add the Referrer list and detail pages
    - Create `ReferrerReferralRequestsPage` and `ReferrerReferralRequestDetailPage` showing the candidate's full name, job title, company and status label only, with loading, empty, error and unavailable states
    - Show no candidate control or detail beyond the full name; link to the existing Referrer to HL thread page where a conversation link is shown
    - _Requirements: 12.9, 12.10, 12.11, 12.12, 12.14, 12.20, 12.21_

  - [x] 14.3 Write Referrer UI tests
    - Controls present only for `Sent_To_Referrer`; both confirmations; in-flight disable
    - No candidate detail other than the full name is rendered; loading, empty, error and unavailable states
    - _Requirements: 12.4, 12.9, 12.10, 12.12, 12.14, 13.9_

- [x] 15. Navigation, route guards, RTL and accessibility
  - [x] 15.1 Wire routes and navigation
    - Add the six routes to `App.tsx` under the existing `RouteGuard` for each Role and add the three nav entries to `lib/nav/navConfig.ts` next to the applications and jobs entries
    - A Session with a non-permitted Role sees the Not-authorized page without rendering page content (12.15 as amended 2026-12-05)
    - _Requirements: 12.15_

  - [x] 15.2 Extend navigation and guard tests
    - Extend `navConfig.property.test.ts` and `access.property.test.ts` with the new entries; add tests that each Role sees only its own pages and gets the Not-authorized page on the others
    - _Requirements: 12.15, 13.9_

  - [x] 15.3 Write RTL, bidi and accessibility tests
    - Render each of the six pages in `en`, `ar` and `he` and assert `dir` is `rtl` for `ar` and `he`
    - Mixed-script names and titles keep their own order inside `BidiText`; every new control has an accessible name; status is conveyed by text
    - Dialogs move focus in, trap it, close on Escape and return focus to the trigger; no horizontal overflow at 320 px
    - _Requirements: 12.16, 12.17, 12.18, 12.19, 12.20, 13.9_

- [x] 16. Local end-to-end test
  - [x] 16.1 Write the referral end-to-end test
    - Create `backend/tests/e2e/referrals/test_referral_requests_e2e.py` using the shared `harness.py` as `threads/test_threads_e2e.py` does
    - An approved Candidate requests a referral on a Referral_Job, an HL_Admin forwards it, the owning Referrer marks it `Referred`, the Candidate sees `Referred`, and the HL_Admin history has exactly 3 entries in ascending order with actor, Role and timestamp
    - Skip without a local stack; fail within 60 seconds naming the unreachable service when one is down; no AWS credential or resource is used
    - _Requirements: 13.1, 13.10, 13.11, 13.12_

- [x] 17. Final checkpoint - Ensure all tests pass
  - Run `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy .` and `uv run pytest` in `application-service`, and in `job-service`, `candidate-service` and `identity-service` only if task 1.1 changed them
  - Run `npm run lint`, `npm run format:check`, `npm run typecheck`, `npm run test` and `npm run build` in `frontend/`
  - Apply the migration alone to an empty database, run the local end-to-end test, and confirm no AWS resource is required; ask the user if questions arise
  - _Requirements: 13.1, 13.11_

## Notes

- Tasks marked with `*` are optional and can be skipped for a faster MVP. The exhaustive 48-combination test (3.2), the uniqueness and concurrency tests (4.3), the authorization and leakage tests (10.1, 10.2) and the end-to-end test (16.1) are not optional because requirements 13.2 to 13.10 mandate them and they guard the PRD invariants.
- Property tests map to the design: Property 1 in 3.3, Property 2 in 5.3, Property 3 in 4.4, Property 4 in 8.4, Property 5 in 8.5.
- The design says `identity.py` already has `get_hl_recipients`. It does not in application-service (only `get_contact`), so task 2.3 adds it. The identity-service endpoint already exists, so no identity-service change is needed.
- `JobContractRead` already carries `source` and `posted_by`; task 1.1 confirms this and adds a job-service change only if that proves wrong.
- Tasks 4.2, 5.1, 6.2, 7.2, 8.2 and 9.2 all edit `app/services/referral_requests.py`, so they are in separate waves.
- Open questions in `requirements.md` do not block these tasks; assumptions A1 to A7 apply.

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "3.1", "11.1", "11.3"] },
    { "id": 1, "tasks": ["1.2", "2.1", "2.2", "2.3", "3.2", "3.3", "4.1", "11.2"] },
    { "id": 2, "tasks": ["1.3", "1.4", "2.4", "4.2", "6.1", "7.1", "8.1", "9.1", "11.4", "12.1"] },
    { "id": 3, "tasks": ["4.3", "4.4", "5.1", "12.2", "12.3", "13.1", "14.1"] },
    { "id": 4, "tasks": ["5.2", "5.3", "6.2", "12.4", "13.2", "14.2"] },
    { "id": 5, "tasks": ["6.3", "7.2", "13.3", "14.3", "15.1"] },
    { "id": 6, "tasks": ["6.4", "7.3", "8.2", "15.2", "15.3"] },
    { "id": 7, "tasks": ["7.4", "8.3", "9.2"] },
    { "id": 8, "tasks": ["8.4", "8.5", "8.6", "9.3"] },
    { "id": 9, "tasks": ["10.1", "10.2"] },
    { "id": 10, "tasks": ["16.1"] }
  ]
}
```
