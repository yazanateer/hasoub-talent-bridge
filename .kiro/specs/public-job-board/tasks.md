# Implementation Plan

**Status:** approved (2026-11-28)

## Overview

Tasks follow `design.md` (approved 2026-11-28). Requirement ids are `<n>.<m>` as in
`requirements.md`; `NFR n.m` refers to the non-functional requirements. Order: the
job-service public API first, because the Frontend reads it; then the ai-matching-service
change; then the Frontend; then the end-to-end check, the PRD addendum and wiring. Every
task leaves its service's checks passing.

Conventions for every task:

- A backend task is done when `uv run ruff check .`, `uv run ruff format --check .`,
  `uv run mypy .` and `uv run pytest` pass in each service it touches.
- A frontend task is done when `npm run lint && npm run format:check && npm run typecheck && npm run test && npm run build` pass.
- Public routes read no session, set no cookie and return only the public schemas
  (4.1–4.4, NFR 2.1).
- No new table, migration, worker, dependency or colour (design, Overview).
- Every user-facing string is a `publicJobs.*` key in `en.json`, `ar.json` and `he.json`.

## Tasks

- [x] 1. job-service: the public read API
  - [x] 1.1 Public schemas and the rate limiter
    - `app/schemas/job_public.py` with `JobPublicRead` and `JobPublicListItem` as in the design; `app/core/rate_limit.py` (fixed window per client address, bounded and pruned, trusted proxy hops); settings `PUBLIC_JOBS_RATE_LIMIT_PER_MINUTE` and `PUBLIC_JOBS_TRUSTED_PROXY_HOPS` in `Settings` and `.env.example`.
    - Tests: schema field sets are exactly the public fields; `referral_available` from the source; limiter allows up to the limit, refuses after, resets next minute, prunes, honours trusted hops only.
    - _Requirements: 4.1, 4.2, 4.5_
  - [x] 1.2 PublicJobService and routes
    - `app/services/public_jobs.py` reusing the open predicate and keyset paging of `job_queries`; filters `q`, `location`, `is_remote`, `seniority`; router `app/api/public_jobs.py` at `/public/jobs` with the rate-limit dependency, `Cache-Control`, no query string in the access log; included in `app/api/router.py`.
    - Integration tests: only Open, unexpired jobs, newest first, stable paging; each filter and the search; 404 `job_not_open` for paused, closed, expired and unknown; response keys exact for an HL job and a Referral job; works with no `Authorization` and ignores one; no `Set-Cookie`; 429 with `Retry-After`; OpenAPI inventory updated.
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 2.1, 2.3, 2.4, 4.1, 4.2, 4.3, 4.4, 4.5, NFR 2.1, NFR 2.2_

- [x] 2. ai-matching-service: matches before approval
  - [x] 2.1 Match visibility by lifecycle state
    - `MATCH_VISIBLE_STATES` in `app/services/matching.py` used by `list_self` and `get_self`; record the amendment of matching-and-scoring 3.8 in that spec's `requirements.md`.
    - Tests: Registered, Under_Review and One_on_One_Scheduled with a confirmed CV see their matches and one job's match; no confirmed CV gives `cv_not_confirmed`; Placed and Declined see none; another account's match is never returned.
    - _Requirements: 3.9, 3.10, 5.2_

- [ ] 3. Frontend: the board and the public job page
  - [ ] 3.1 API hooks and the job card
    - `src/lib/jobs/publicJobsApi.ts` with `usePublicJobs` (infinite) and `usePublicJob`; `src/components/jobs/PublicJobCard.tsx` with the referral chip and `dir="auto"` text.
    - Tests: hooks call the right path and parameters; the card shows each field, the chip only for referral jobs, and no link to the company.
    - _Requirements: 1.2, 1.3, 6.2_
  - [ ] 3.2 PublicJobBoard on the HomePage
    - `src/components/jobs/PublicJobBoard.tsx` (search, location, remote and seniority filters, list, "Load more" with focus on the first new card, empty and error states with register and sign-in); `HomePage.tsx` shows the shortened hero and the board to Visitors, redirect unchanged for signed-in users.
    - Tests: filters change the request; empty state; error state keeps the actions; load more appends and moves focus; signed-in redirect unchanged; RTL rendering; 375 px has no horizontal overflow class issues.
    - _Requirements: 1.1, 1.4, 1.5, 1.6, 1.7, 1.8, 5.1, 6.1, 6.3, NFR 3.1_
  - [ ] 3.3 PublicJobPage and the return to the job
    - `src/pages/PublicJobPage.tsx` at `/jobs/:jobId` (public in `access.ts`): fields, the two actions storing `/candidate/jobs/:jobId` with `rememberReturnLocation(…, {force: true})` before navigating, "no longer open" view, page title, redirect of a signed-in Candidate; `CandidateRegistrationPage` consumes the stored location after the profile step.
    - Tests: each action stores the location and navigates; sign-in returns a Candidate to the job and an HL_Admin or Referrer to their home; a foreign value is ignored; registration returns after the profile step; "no longer open" view; page title.
    - _Requirements: 2.1, 2.2, 2.4, 2.5, 3.1, 3.2, 3.3, 3.4, 3.7, 3.8, 6.4_

- [ ] 4. Frontend: the candidate job page before approval
  - [ ] 4.1 Not-yet-approved branch
    - `CandidateJobDetailPage.tsx`: on `browsing_not_available` read the public job, show the approval message with the next step and no apply action; show the own Match band from `/matches/me/jobs/:id`, or the upload-CV invitation on `cv_not_confirmed`, or "match unavailable" on error.
    - Tests: Approved_Active unchanged with apply; not approved shows the message, no apply, the band; no confirmed CV shows the invitation; matching down shows the job without a band; RTL rendering.
    - _Requirements: 3.5, 3.6, 3.9, 3.10, 5.2_

- [ ] 5. Cross-service checks and wiring
  - [ ] 5.1 End-to-end, performance and the PRD addendum
    - In `backend/tests/e2e`: a Visitor lists the board, opens a job, signs in as a Registered Candidate with a confirmed CV and reads the job with its band and no apply action.
    - A pytest marked `slow` in job-service with 1,000 open jobs: the list answers within 1 second at the 95th percentile.
    - Add the addendum line to `docs/prd-v0.2.md` §13 and set the roadmap row of slice 11i to `done`.
    - _Requirements: 1.1, 3.3, 3.6, 3.9, NFR 1.1_
