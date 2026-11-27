# Implementation Plan

**Status:** approved (2026-11-27)

## Overview

Tasks follow `design.md` (approved 2026-11-27). Requirement ids are `<n>.<m>` as in
`requirements.md`. Order: the pure pieces first (scorer rule made public, Band_Lift_Estimate,
skill labels), then the tables, then the three services and the refresh task, then the API, then
the Frontend, then the demo and performance wiring.

Conventions for every task:

- Backend work is in `backend/services/ai-matching-service/` only. No other service changes.
- A backend task is done when `uv run ruff check .`, `uv run ruff format --check .`,
  `uv run mypy .` and `uv run pytest` pass in ai-matching-service, including its database tests
  against a local Postgres. A Frontend task is done when
  `npm run lint && npm run format:check && npm run typecheck && npm run test && npm run build`
  pass in `frontend/`.
- No insights code path calls the Model_Client_Interface or reads notes.
- Every user-facing string goes through `insights.*` keys in English, Arabic and Hebrew.
- No text promises acceptance, an interview, a referral or a hire.

- [ ] 1. Pure building blocks
  - [x] 1.1 Make the scorer's requirement rule public and add the threshold setting
    - Rename `_requirements` in `app/services/scorer.py` to `requirement_pairs` with no behaviour change; the existing scorer tests stay green.
    - Add `INSIGHTS_SMALL_GROUP_THRESHOLD` (default 5, at least 1) to `app/core/config.py` and `.env.example`.
    - _Requirements: 2.3, 4.4_
  - [x] 1.2 Add `band_lift` and its tests
    - `app/services/insights/band_lift.py`: `requirement_counts(job)` and `lifted_band(components, severity, counts, bands)` as in the design, using the scorer's `WEIGHT_*`, `band_for` and `requirement_pairs`.
    - Unit tests: required and nice-to-have deltas, clamping at 100, each Band edge, `None` for a missing component or a zero count.
    - Property test: for random scorer inputs, adding the Gap skill in practice and re-running `score()` gives the same Band as `lifted_band`, except within 0.02 points of a rounding edge.
    - _Requirements: 2.1, 2.3, 2.4_
  - [x] 1.3 Add skill display labels
    - Optional `labels` block in `app/data/skills.json` with English, Arabic and Hebrew names for the existing canonical skills; `skills.label(token, lang)` falls back to the token.
    - Tests: each language, fallback for an unknown token, matching ignores labels (scorer tests unchanged), an unknown name is never merged with another skill.
    - _Requirements: 3.3, 3.4, 3.5_

- [ ] 2. Tables
  - [x] 2.1 Add the insights and course link models with one Alembic revision
    - `app/models/insights.py`: `CommunitySkillStat`, `InsightsRun`, `CourseLink`, `CourseLinkEvent` with the append-only listener pattern of `OverrideLog`; add `insights_refresh` to `MatchTaskKind` and the `match_task_kind` enum in the same revision.
    - _Requirements: 4.1, 4.7, 5.1, 5.5, 6.2_
  - [x] 2.2 Test the revision and the append-only history
    - Upgrade and downgrade on a scratch database; a `CourseLinkEvent` update or delete raises; `demo-purge` removes the new rows like the other ai-matching tables.
    - _Requirements: 5.5_

- [ ] 3. Services and the refresh task
  - [ ] 3.1 Add `CourseLinkService` with tests
    - `app/services/insights/course_links.py`: `list_all`, `for_skills`, `create`, `update`, `remove`; HL_Admin only for writes; https only with a host, no user-info, at most 2,048 characters; title 1 to 120 characters; at most 3 links per skill; `unknown_skill` when the token is neither in the vocabulary nor in an Open_Job; one `CourseLinkEvent` per change.
    - Tests for every rule and for each refusal changing nothing.
    - _Requirements: 5.1, 5.2, 5.3, 5.4, 5.5, 5.6_
  - [ ] 3.2 Add the insights schemas and `SkillInsightService.for_self`
    - `app/schemas/insights.py` with the Candidate shapes (`SkillInsightsSelf`, `SkillGapOut`, `JobLiftOut`, `CourseLinkOut`, `NotApprovedOut`), each passing `self_checked`.
    - `app/services/insights/candidate.py`: own snapshot only; `NotConfirmed`, `NotApproved`; Gaps of current results for Open_Jobs grouped by token; required and nice-to-have counts; `lifted_band` per Job; Course_Links; order by required count, total, token; `open_jobs`, `computed_at`, `updating`.
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 1.8, 2.1, 2.2, 2.3, 2.4, 3.1, 3.4, 5.1, 6.3, 6.4, 6.6_
  - [ ] 3.3 Test `SkillInsightService` against Postgres
    - Seeded Jobs and Match_Results: counts, ordering, Job lists with lifted Bands, Course_Links; a closed Job drops out; a Stale row sets `updating`; not approved, no CV, no Gaps; two Candidates whose payloads never mention each other.
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 1.8, 2.2, 3.1, 6.3, 6.4, 6.6_
  - [ ] 3.4 Add `CommunityStatsService` and the admin schemas
    - `refresh()` replaces `community_skill_stat` and writes an `InsightsRun` in one transaction, counting only Eligible_Candidates and Open_Jobs; `read()` hides counts from 1 to threshold minus 1 as `below_threshold` with no value, default order by Candidates with a required Gap; `jobs_for_skill()`.
    - `CommunityInsightsOut`, `CommunitySkillOut`, `CountOut` with no per-Candidate field.
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.5, 4.7, 6.4_
  - [ ] 3.5 Test `CommunityStatsService`
    - Counts against a hand-computed fixture; ineligible and not-approved Candidates excluded; 0 shown, 1 to 4 hidden, 5 shown, and the hidden value absent from the serialized payload; closed Jobs excluded after a refresh.
    - _Requirements: 4.1, 4.3, 4.4, 4.7, 6.4_
  - [ ] 3.6 Add the `INSIGHTS_REFRESH` task with tests
    - `app/worker/match_worker.py` runs `CommunityStatsService.refresh()` for the new kind and enqueues one after each `CANDIDATE_CHANGED`, `JOB_CHANGED` or `PAIR` task unless one is pending; `Reconciler.run_once` enqueues one; a failed refresh keeps the last stats and is logged.
    - Tests: one task after several match tasks, none while one is pending, reconciler enqueue, failure keeps the last run; `updating` is true while a refresh is pending.
    - _Requirements: 6.2, 6.3_

- [ ] 4. API
  - [ ] 4.1 Add `app/api/insights.py` and include it in the router
    - `GET /insights/me` (Candidate, `self_checked`); `GET /admin/insights/skills`, `GET /admin/insights/skills/{skill}/jobs`, `GET|POST /admin/insights/course-links`, `PUT|DELETE /admin/insights/course-links/{id}` (HL_Admin); errors `invalid_course_url`, `unknown_skill`, `too_many_course_links`, `not_found` through `app/api/errors.py`.
    - _Requirements: 1.5, 1.6, 1.8, 4.5, 4.6, 5.1, 5.2, 5.3, 5.6_
  - [ ] 4.2 Test the API boundaries
    - Every admin route refuses Candidate and Referrer sessions with no data; course link routes end to end; a spy Model_Client_Interface records zero calls across all insights routes; the insights package imports nothing from `app/clients/notes.py`; OpenAPI lists the new routes.
    - _Requirements: 4.6, 5.6, 6.1, 6.5, 6.6_

- [ ] 5. Frontend
  - [ ] 5.1 Add the insights API client and hooks
    - `frontend/src/lib/insights/insightsApi.ts`, `useInsights.ts` (TanStack Query), `paths.ts` (`/candidate/skills`, `/admin/skills`); tests for each call and for the `not_approved` and `cv_not_confirmed` states.
    - _Requirements: 1.5, 1.6, 4.1, 5.1_
  - [ ] 5.2 Add the `insights.*` strings and the wording test
    - Keys in `frontend/src/i18n/en.json`, `ar.json`, `he.json`; a Vitest test fails if any `insights.*` string in any language promises acceptance, an interview, a referral or a hire, or tells the Candidate to add a skill without experience; every key exists in all three files.
    - _Requirements: 2.5, 3.2, 3.3_
  - [ ] 5.3 Add `CandidateSkillInsightsPage`
    - Components `SkillGapList`, `SkillGapRow` (expands to Jobs with score, Band and the Band if shown, linking to the job page), `CourseLinkList`, `InsightsFreshness`; route, nav entry `candidate.skills` and page title.
    - Tests: the ok, empty, not approved and no CV states; an estimate that is not available; no warning or block on applying; counts as text; Arabic RTL; layout at 360 px.
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 2.1, 2.2, 2.4, 2.6, 5.4, 6.3_
  - [ ] 5.4 Add `AdminSkillInsightsPage`
    - Components `CommunitySkillTable` (sortable by every count, hidden counts sorted as below the threshold and shown as "under 5"), `CourseLinkForm` (create, edit, remove, server errors shown); route, nav entry `admin.skills` and page title.
    - Tests: table, sorting, hidden counts, Job list per skill, Candidate counts not clickable, form errors, Arabic RTL, layout at 360 px.
    - _Requirements: 4.1, 4.2, 4.4, 4.5, 4.7, 5.1, 5.2, 5.3_

- [ ] 6. Demo and wiring
  - [ ] 6.1 Add demo data and the performance check
    - The demo seed adds two example Course_Links and runs one `INSIGHTS_REFRESH`, so both pages show data in Local_Mode; a marked performance test seeds 1,000 Eligible_Candidates and 500 Open_Jobs and asserts `/insights/me` under 2 s and `/admin/insights/skills` under 3 s.
    - _Requirements: 5.1, NFR 1, NFR 3_
  - [ ] 6.2 Wire everything together
    - Check both pages against the running demo, remove any stub left from earlier tasks, add the pages to the page audit in `ui-integration-and-demo-readiness/design.md`, and set row 11g in `docs/roadmap.md` to `done`.
    - _Requirements: all_

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "1.3"] },
    { "id": 1, "tasks": ["1.2", "2.1"] },
    { "id": 2, "tasks": ["2.2", "3.1"] },
    { "id": 3, "tasks": ["3.2", "3.4"] },
    { "id": 4, "tasks": ["3.3", "3.5", "3.6"] },
    { "id": 5, "tasks": ["4.1"] },
    { "id": 6, "tasks": ["4.2", "5.1", "5.2"] },
    { "id": 7, "tasks": ["5.3", "5.4"] },
    { "id": 8, "tasks": ["6.1"] },
    { "id": 9, "tasks": ["6.2"] }
  ]
}
```
