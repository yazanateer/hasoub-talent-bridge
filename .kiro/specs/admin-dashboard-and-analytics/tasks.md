# Implementation Plan

**Status:** approved (2026-11-27)

## Overview

Tasks follow `design.md` (approved 2026-11-27). Requirement ids are `<n>.<m>` as in
`requirements.md`; `NFR n.m` refers to the non-functional requirements. Order: the
`application-service` contracts first, because `candidate-service` and `job-service`
consume them; then each service's own dashboard routes; then the Frontend pages; then
the cross-service tests and wiring. Every task leaves its service's checks passing.

Conventions for every task:

- A backend task is done when `uv run ruff check .`, `uv run ruff format --check .`,
  `uv run mypy .` and `uv run pytest` pass in each service it touches.
- A frontend task is done when `npm run lint && npm run format:check && npm run typecheck && npm run test && npm run build` pass.
- Every new route is HL_Admin-only at the router (`require_role`) and in the service;
  every internal route checks `X-Internal-Api-Key` before any read (7.1-7.3, NFR 2.1).
- No new table, migration, worker or dependency (design, Overview).
- New response schemas carry no contact detail and no Internal_Content (7.4, 6.8).
- Every user-facing string is a `dashboard.*` key in `en.json`, `ar.json` and `he.json`.

## Tasks

- [x] 1. application-service: dashboard reads and the two internal contracts
  - [x] 1.1 Configuration, schemas and the stalled-application rule
    - Add `DASHBOARD_APPLICATION_ATTENTION_DAYS` (default 14) to `Settings` and `.env.example`.
    - Add `app/schemas/dashboard.py` with `ApplicationAttentionItem`, `ApplicationStatusCounts`, `JobApplicationCounts`, `JobApplicationCountsIn/Read` and `CandidateActivityIn/Read` as in design "Data Models" (`extra="forbid"`, 1 to `MAX_BATCH_IDS` ids on the inputs).
    - Add a pure function for the stalled rule (status in Submitted, Interviewing, Offer and `status_changed_at` at least the threshold ago; whole days rounded down) with unit tests for all nine statuses and the 14-day boundary.
    - _Requirements: 2.1, 2.5, 2.7, 6.8_
  - [x] 1.2 Admin dashboard routes
    - `ApplicationDashboardService.attention_applications` and `.status_counts` in `app/services/dashboard.py`; router `app/api/admin_dashboard.py` at `/admin/dashboard` with `GET /attention/applications` and `GET /analytics/applications`, included in `app/api/router.py`.
    - Job title and candidate name come from the existing lookups the admin list already uses; either is `null` when its service is unavailable.
    - Integration tests: 403 for Candidate and Referrer, 401 without a session, no query run in those cases; Stale and terminal statuses never listed; status counts split active, closed and Stale; response JSON has no contact or note keys.
    - _Requirements: 2.1, 2.5, 2.7, 2.8, 2.9, 6.2, 7.1, 7.2, 7.3, 7.4, NFR 2.1, NFR 2.2_
  - [x] 1.3 Internal contracts for job counts and candidate activity
    - `POST /internal/v1/job-application-counts` and `POST /internal/v1/candidate-activity` behind `require_internal_api_key`, following `app/schemas/contract.py` (v1 in the path, additive changes only).
    - Job counts: `interested` excludes Stale; `submitted` counts a set submission marker; every requested id answered, zero when empty. Candidate activity: newest timeline entry with `actor_kind = Candidate` per account; accounts without one are omitted.
    - Tests: wrong or missing key 401 with no read; 101 ids 422; zeros for a job without applications; Stale excluded; an HL override is not candidate activity.
    - _Requirements: 2.2, 2.3, 5.2, 5.3, 7.5, NFR 2.1_

- [x] 2. candidate-service: queues, Today, pipeline and candidate analytics
  - [x] 2.1 Configuration and the business day
    - Add `DASHBOARD_CANDIDATE_INACTIVE_DAYS` (14), `BUSINESS_DAY_TIMEZONE` (`Asia/Jerusalem`), `CANDIDATE_ACTIVITY_SOURCE_KIND`, `CANDIDATE_ACTIVITY_TIMEOUT_SECONDS` to `Settings` and `.env.example`; an unknown timezone fails at start-up.
    - Pure helpers: the UTC window of "today" in the business timezone (zoneinfo), and the calendar month of an instant in it. Unit tests on both 2026 daylight-saving change dates and for a 23:30 local meeting.
    - _Requirements: 3.1, 6.3, NFR 3.2_
  - [x] 2.2 CandidateActivitySource client
    - `app/clients/application_activity.py`: `http` and `unavailable` kinds, batches of 100, fixed-message `CandidateActivityUnavailableError`, mirroring `job-service/app/clients/referral_counts.py`. Unit tests with a fake transport for batching, timeout and a malformed body.
    - _Requirements: 2.2, 7.6_
  - [x] 2.3 Registered queue, inactive candidates and Today
    - `DashboardService.registered_queue`, `.inactive_candidates`, `.today` in `app/services/dashboard.py`; router `app/api/admin_dashboard.py` at `/admin/dashboard` with `GET /queue/registered`, `GET /attention/candidates`, `GET /today`.
    - Queue oldest first by the latest entry into Registered. Inactive: Approved_Active, current, not erased, last Candidate_Activity (timeline entries by the Candidate, or the activity source) or else the Approved_Active entry older than the threshold; `503 activity_unavailable` when the source fails. Today: Confirmed meetings starting inside today's window, by start time, with the candidate name.
    - Integration tests: ordering including a re-registered record; HL actions do not reset activity; a cancelled meeting and one on the next local day are excluded; role and session refusals; no contact or note keys in any response.
    - _Requirements: 1.1, 1.4, 2.2, 2.5, 2.8, 3.1, 3.2, 3.3, 3.5, 7.1, 7.2, 7.3, 7.4, 7.6_
  - [x] 2.4 Pipeline counts and pages
    - `.pipeline_counts` and `.pipeline_page` with `GET /pipeline/counts` and `GET /pipeline` (`state`, `q`, `include_declined`, `limit`, `cursor`). Keyset paging as in `list_candidates`; counts over the whole filter without the cursor; Declined hidden unless asked; `entered_state_at`, `last_activity_at` and `activity_partial`. No File_View_Audit entry is written.
    - Integration tests: with 120 records across every state the counts equal the sum over all pages, with and without Declined; name search; `activity_partial` when the source is down.
    - _Requirements: 4.1, 4.3, 4.5, 4.6, 4.7, 4.8, 7.6_
  - [x] 2.5 Candidate analytics
    - `.candidate_analytics` with `GET /analytics/candidates?from=&to=`: by state, placed per month (every month of the period, zeros included), median days from the latest approval before placement to placement, `null` below three placements; `422 invalid_period` for an end before the start or a period over 36 months; default the last twelve months.
    - Unit tests for the median (odd, even, under three, approved twice) and integration tests for the month series.
    - _Requirements: 6.1, 6.3, 6.4, 6.6, 6.9_

- [ ] 3. job-service: job attention, Jobs_View and referral ranking
  - [ ] 3.1 Configuration and JobApplicationCountSource client
    - Add `DASHBOARD_JOB_NO_INTEREST_DAYS` (7), `DASHBOARD_JOB_EXPIRING_DAYS` (7), `BUSINESS_DAY_TIMEZONE`, `JOB_APPLICATION_COUNT_SOURCE_KIND` and its timeout to `Settings` and `.env.example`.
    - `app/clients/job_application_counts.py` with `http` and `unavailable` kinds, batches of 100 and a fixed-message error, as `referral_counts.py`. Unit tests with a fake transport.
    - _Requirements: 2.3, 5.2, 7.6_
  - [ ] 3.2 Dashboard routes
    - `JobDashboardService` in `app/services/dashboard.py`; router at `/admin/dashboard` with `GET /attention/jobs`, `GET /jobs` (`source`, `status`, `sort`) and `GET /analytics/referral-jobs`.
    - No-interest rule (Open, created at least the threshold ago, `interested == 0`, `503` for that rule when counts fail) and expiring rule (Open, expiry within the window in the business timezone; still answered when counts fail); a job matching both appears once per rule. Overview: every job with title, company, source, status, `expired` from `is_open`, Referrer name from the existing standings lookup, expiry and the two counts (`null` with `counts_available: false` when unavailable); `413 too_many_jobs` above 2,000. Referral ranking ordered by `submitted`.
    - Integration tests for each rule boundary, the expired mark, sorting by expiry and by each count, counts unavailable, identity unavailable, and role and session refusals.
    - _Requirements: 2.3, 2.4, 2.5, 2.6, 2.8, 2.9, 5.1, 5.2, 5.3, 5.4, 5.6, 6.5, 7.1, 7.2, 7.3, 7.6_

- [ ] 4. Frontend: the four Admin_Workspace pages
  - [ ] 4.1 Dashboard data layer and CSV helper
    - `src/lib/dashboard/`: `types.ts` mirroring the schemas, `dashboardApi.ts` (axios calls), `useDashboard.ts` (one TanStack Query hook per endpoint, refetch on window focus), `businessDay.ts` (formatting with `VITE_BUSINESS_DAY_TIMEZONE`, documented in `.env.example`) and `csv.ts` (`toCsv`, `neutralise`, quoting, UTF-8 BOM).
    - Tests for `csv.ts`: neutralises `=`, `+`, `-`, `@`; quotes commas, quotes and newlines; BOM present; parsing the output returns the input rows.
    - _Requirements: 6.7, 6.10, NFR 3.2_
  - [ ] 4.2 Home_Dashboard
    - Rewrite `src/pages/AdminPage.tsx`, keeping the Brand_Band above the page: three queue panels (registered, referrers from the existing queue hook, write-ups from the existing pending-outcome hook), the Needs_Attention panel merging the three attention queries with a rule filter, and Today with the owner's email (or "You") from the existing accounts read. Each panel has its own loading, error ("unavailable") and empty state; links only, no mutation.
    - Tests: one rejected query shows "unavailable" in its panel and the other four render; empty queues show zero; links to the candidate record and the referrer page; the rule filter; no dashboard module imports `useMutation`; Hebrew and Arabic render right to left.
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 1.8, 2.5, 2.6, 2.9, 3.2, 3.4, 3.6, 7.6, NFR 3.1, NFR 4.1_
  - [ ] 4.3 Pipeline_View
    - `src/pages/AdminPipelinePage.tsx` at `/admin/pipeline` with a `navConfig.ts` entry: counts per state, board and table views (choice kept in `localStorage`), state filter, name search, "show declined", "Load more", rows linking to the candidate file, no transition control.
    - Tests: the choice survives a remount; counts stay correct while paging; the link target; RTL rendering.
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.5, 4.6, 4.7, 4.8, NFR 3.1_
  - [ ] 4.4 Jobs_View
    - `src/pages/AdminJobsOverviewPage.tsx` at `/admin/jobs/overview` with a nav entry: the overview table through `DataTable`, source and status filters, sort by expiry and each count (count sorts disabled when counts are unavailable), expired mark, rows linking to `/admin/jobs/{id}/ranking`.
    - Tests: filters and sorts, counts unavailable, expired mark, link target.
    - _Requirements: 5.1, 5.2, 5.4, 5.5, 5.6, 7.6_
  - [ ] 4.5 Analytics_View and CSV export
    - `src/pages/AdminAnalyticsPage.tsx` at `/admin/analytics` with a nav entry: period picker (default twelve months), candidates per state, applications per status with Stale apart, placements per month as a bar list with printed values and a hidden table, median or "not enough data", referral jobs by submitted; one "Export CSV" per metric serialising exactly the rendered rows.
    - Tests: CSV content equals the rendered rows for each metric; the median's empty state; numbers present as text; RTL rendering.
    - _Requirements: 6.1, 6.2, 6.3, 6.4, 6.5, 6.6, 6.7, 6.8, 6.9, 6.10, NFR 1.2, NFR 3.1, NFR 3.2, NFR 4.1_

- [ ] 5. Cross-service checks and wiring
  - [ ] 5.1 Cross-service tests
    - In `backend/tests/e2e`, with all five services: an Application left in Submitted past the threshold appears in the applications attention list; an Approved_Active Candidate who changes an application status leaves the inactive list; stopping `application-service` makes only the dependent parts unavailable.
    - _Requirements: 2.1, 2.2, 2.8, 7.5, 7.6_
  - [ ] 5.2 Performance check and wiring
    - A pytest marked `slow` per service that seeds the NFR 1 volumes and checks the Home_Dashboard routes answer within 2 seconds at the 95th percentile.
    - Enable the `http` source kinds in the local `.env.example` files and the demo setup so the demo shows real figures; set the roadmap row of slice 11 to `done`; remove any stub left behind.
    - _Requirements: NFR 1.1, NFR 1.2, 7.5_
