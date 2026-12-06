# Implementation Plan

**Status:** draft

## Overview

Tasks follow `design.md` (approved 2026-12-05). Requirement ids are `<n>.<m>` as in `requirements.md`.
The change is almost entirely in the `frontend`; job-service, ai-matching-service and
application-service get tests only. Order: Intent store and Return_Target first, then the
sign-in paths (email, Google, registration), the CV page gate, the Matches page states, the
pending-approval next-step order, referral gating and its flag, the entries on the board and job
page, i18n, RTL/a11y/375 px tests, the backend-side tests, the two local end-to-end flows, and the
final validation. Each task is about one pull request and leaves its unit's checks passing.

Conventions for every task:

- A frontend task is done when `npm run lint && npm run format:check && npm run typecheck && npm run test && npm run build` pass in `frontend/`.
- A backend task is done when `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy .` and `uv run pytest` pass in each service it touches.
- No new service, table, migration, endpoint, queue or dependency (design, Overview). The only new setting is `VITE_REFERRAL_REQUESTS_ENABLED`.
- Every user-facing string added by a task goes into `en.json`, `ar.json` and `he.json` in that same task. Task 9.1 audits the whole set.
- Example tests named in a task are part of that task. Property tests are separate optional sub-tasks, tagged `Feature: public-job-board-cv-match, Property N: <title>`, with at least 100 iterations.
- The stored Return_Target and Intent never go to a server, a log, an analytics event or a page title (2.3, 12.5, 12.6).

## Tasks

- [x] 1. Frontend: Intent store and Return_Target
  - [x] 1.1 Intent storage and the Return_Target allow-list
    - New `frontend/src/lib/auth/returnIntent.ts` with `INTENTS`, `Intent`, `INTENT_STORAGE_KEY`, `rememberReturnTarget`, `peekIntent`, `clearIntent`, as in the design. `rememberReturnTarget` validates the path and the Intent, then replaces both keys so exactly one pair exists; storage errors are caught.
    - In `returnLocation.ts`: restrict an Intent target to `CANDIDATE_CV_PATH` and `candidateJobPath(id)`; make `suppressReturnLocation(true)` (sign-out) call `clearIntent`; discard unreadable JSON.
    - Tests: unknown Intent stores nothing; unsafe path (scheme, `//`, `/\`, control character, over 2048 characters, authentication screen) stores nothing; a second action replaces the first; `peekIntent` returns the Intent only for its own path; sign-out and `clearIntent` empty storage; storage that throws does not break the caller.
    - _Requirements: 2.3, 2.4, 2.5, 2.6, 3.7, 4.6, 12.5_
  - [ ]* 1.2 Write property tests for Return_Target and Intent storage
    - `returnIntent.property.test.ts` with `fast-check`
    - **Property 1: Return_Target and Intent validation**
    - **Property 2: Exactly one pair, cleared on use**
    - **Validates: Requirements 2.3, 2.4, 2.5, 2.6, 3.7, 4.6, 12.5**
  - [x] 1.3 Continuation function
    - New `frontend/src/lib/auth/continuation.ts` with `matchIntentDestination({ hasRecord, cv })` returning `register`, `cv` or `matches`; `unknown` CV status resolves to `cv`.
    - Tests: each of the combinations of record presence and CV status.
    - _Requirements: 3.1, 3.2, 3.3, 3.9_
  - [ ]* 1.4 Write property test for the continuation destination
    - `continuation.property.test.ts`
    - **Property 3: Continuation destination**
    - **Validates: Requirements 3.1, 3.2, 3.3, 3.6, 3.9**

- [x] 2. Frontend: sign-in, Google and registration keep the target
  - [x] 2.1 Email sign-in and non-Candidate discard
    - `SignInPage.tsx` and `postSignInDestination`: keep the stored pair on a failed or interrupted attempt; call `clearIntent` and discard the target when a Referrer or HL_Admin signs in; pass no `returnTo` to `GoogleSignInButton` when a stored target exists.
    - Tests: failed sign-in shows the existing error within 2 seconds and keeps the pair; a second attempt needs no re-selection; Candidate signs in and lands on the stored target; Referrer and HL_Admin land on their home and the pair is gone; a foreign target is ignored and the home page opens; the sign-in link after an interruption still applies 2.5 and 3.7.
    - _Requirements: 3.5, 3.6, 3.7, 4.1, 4.5, 4.6_
  - [x] 2.2 Google callback and role choice
    - `GoogleCallbackPage.tsx`, `lib/auth/googleLanding.ts` and `GoogleRolePage.tsx`: after `signInWithTokens`, use `takeReturnLocation()` for an existing account; for `new_account` as Candidate go to registration and keep the target. Do not send the stored target to `/auth/google/start`. identity-service and `safe_return_to` are unchanged.
    - Tests: the destination after the Google round trip equals the destination without it; no `return_to` is sent for these flows; cancelled or failed Google returns to the start page within 2 seconds with the existing error and the pair unchanged; Referrer and HL_Admin discard.
    - _Requirements: 3.5, 3.6, 4.2_
  - [x] 2.3 Registration continuation and verification
    - `CandidateRegistrationPage.tsx`: accept a stored target on the Intent allow-list, not only `/candidate/jobs/`, and keep the target and Intent until that page is displayed. `VerifyEmailPage.tsx` unchanged.
    - Tests: after email verification and the profile step a `match_my_cv` Visitor lands on the CV page; a job target still returns to the job; verification in a tab with no target opens the account's home page.
    - _Requirements: 1.4, 3.3, 3.4, 3.8_

- [x] 3. Frontend: CV page gate
  - [x] 3.1 MatchIntentGate
    - New `components/MatchIntentGate.tsx` used by `CandidateCvPage.tsx`: with `peekIntent(CANDIDATE_CV_PATH) === "match_my_cv"`, read `useCandidateRecord` and `useCvDocument`, apply `matchIntentDestination` with `<Navigate replace>`. A 5 second timeout sets the CV status to `unknown`, shows an inline error with retry through `role="alert"` and keeps the Intent. Without the Intent the page behaves as today. No file input outside the signed-in CV page.
    - Tests: no record goes to registration; confirmed CV goes to Matches; unconfirmed CV shows the existing review step without a second upload; no CV shows upload; 5 second timeout shows the error and keeps the pair; session expiry on the CV page prompts sign-in within 2 seconds and returns to the same page; no Intent leaves the page unchanged.
    - _Requirements: 3.1, 3.2, 3.3, 3.9, 4.3, 5.1, 5.3, 14.2_
  - [x] 3.2 Link from confirmation to Matches
    - `CandidateCvPage.tsx` (`ConfirmedSection`): show a link to `CANDIDATE_MATCHES_PATH` within 1 second of a successful confirm; on a failed confirm show the error, no link, and keep the review edits for retry.
    - Tests: link after success; no link after failure and the form values retained; existing upload, parse-failure and retry states unchanged.
    - _Requirements: 5.4, 5.8, 11.1, 11.2_

- [x] 4. Frontend: Matches page states
  - [x] 4.1 Advisory sentence and Intent clearing
    - Move `publicJobs.pending.bandIsGuide` to the shared `matching.bandGuide` key and show it beside every candidate-facing `BandBadge` (`MatchCard`, the pending-approval Match item); call `clearIntent()` when `CandidateMatchesPage` displays; no wording that implies an interview, offer or hire.
    - Tests: the sentence appears with each band (Recommended, Possible fit, Stretch) in en, ar and he; an apply or referral action offered to an eligible Candidate is identical at every band; the Intent is gone after the page shows.
    - _Requirements: 10.3, 10.4, 10.5, 3.4_
  - [x] 4.2 "Being prepared" polling and failure retry
    - `CandidateMatchesPage.tsx` and `lib/matching/matchingApi.ts`: treat an empty list as "being prepared" while the current CV version's `confirmed_at` is under 10 minutes old, poll every 3 seconds as `useCvDocument` does, replace the state with the Matches within 10 seconds of them being ready without reload, then show the existing empty message. Set a 10 second timeout on the Matches call; on error or timeout show a "matches not available now" `ErrorState` with retry, never an empty list or a zero score. Announce states with `role="status"` or `role="alert"`.
    - Tests: fake timers cover polling start, replacement and stop, and the window expiry; `cv_not_confirmed` shows no entries or scores; error and timeout show retry that repeats the call once per activation with a loading indicator; other pages stay usable; no raw error code appears.
    - _Requirements: 5.2, 5.5, 5.9, 11.3, 11.8, 11.9, 14.2_

- [x] 5. Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 6. Frontend: pending-approval explanation and next-step order
  - [x] 6.1 Verify the one-on-one rule in `scheduling_rules.py`
    - Read `backend/services/candidate-service/app/services/scheduling_rules.py` and confirm which lifecycle states mean "book the one-on-one" (`Registered`, `Under_Review`) and which mean "wait" (`One_on_One_Scheduled`). Add a candidate-service test that pins that state set so a later change to the rule fails loudly. If the rule differs from the design, update the mapping in the design's `nextStep` description and say so.
    - _Requirements: 9.2_
  - [x] 6.2 `nextStep` function
    - New `frontend/src/lib/jobs/nextStep.ts` returning one of `register`, `cv`, `scheduling`, `wait`, in that order of first unmet item, using the mapping confirmed in 6.1.
    - Tests: each lifecycle state with and without a record and a confirmed CV.
    - _Requirements: 9.2_
  - [ ]* 6.3 Write property test for the next step
    - `nextStep.property.test.ts`
    - **Property 4: Exactly one next step, first unmet**
    - **Validates: Requirements 9.2**
  - [x] 6.4 PendingApprovalJob messages
    - `components/jobs/PendingApprovalJob.tsx`: message covers both apply and referral; exactly one next step from `nextStep`; a referral line when `referral_available`; the Match, apply availability and referral availability as three separately labelled items, with no apply or referral control or availability text inside the Match item; zero apply and zero referral controls here and in job lists; when approval status or next step cannot be loaded, an error with retry and no controls; after approval the next load shows the controls and removes the message.
    - Tests: each next step; no controls for any non-approved state; error state with retry; approved Candidate unchanged; RTL rendering.
    - _Requirements: 9.1, 9.2, 9.3, 9.4, 9.7, 9.8, 11.6, 11.7_

- [x] 7. Frontend: referral control gating and the setting
  - [x] 7.1 `VITE_REFERRAL_REQUESTS_ENABLED`
    - Add the setting to `frontend/.env.example` with default `true` and a comment, a typed read in the frontend config module (and `vite-env.d.ts` if used), treating only the string `false` as disabled.
    - Tests: unset and `true` read as enabled; `false` reads as disabled.
    - _Requirements: 8.7, 15.10_
  - [x] 7.2 RequestReferralCta component
    - New `components/jobs/RequestReferralCta.tsx`: the action plus the three adjacent statements (account needed, HL reviews each request, applying is done on the company's site) shown without hover or focus; on click `rememberReturnTarget(candidateJobPath(id), "request_referral")` and offer registration and sign-in; disabled with a reason of at most 120 characters when the setting is `false`; not rendered when `referral_available` is missing from the data.
    - Tests: stores the pair and offers both choices; statements always visible; disabled state and reason length; absent when the flag is missing; no Referrer name, contact or link rendered.
    - _Requirements: 7.3, 7.4, 7.5, 7.6, 7.7, 8.7_
  - [x] 7.3 Candidate job page after sign-in
    - `CandidateJobDetailPage.tsx`: when `peekIntent(candidateJobPath(id)) === "request_referral"` and the Candidate is Approved_Active, scroll to the referral section and move focus to the existing `RequestReferralControl` trigger, then `clearIntent()`; never open the dialog or call the API. Show an existing request's status instead of the control; a closed or non-referral Job shows which of the two applies and no control; a failed load or request shows an error with retry and keeps the page.
    - Tests: focus lands on the trigger and no referral request is created until confirm; confirm creates exactly one and shows its status; second visit shows the status; closed job and non-referral job messages; failed confirm creates nothing and keeps the page; an Unapproved_Candidate sees the explanation from 6.4 and no control.
    - _Requirements: 4.4, 8.1, 8.2, 8.3, 8.4, 8.6, 8.8, 8.9, 11.4_

- [x] 8. Frontend: entries on the board and the job page
  - [x] 8.1 Match my CV entry
    - New `components/jobs/MatchMyCvCta.tsx`: one button and an explanation block (account needed, upload and confirm after sign-in, matches only after confirmation), `rememberReturnTarget(CANDIDATE_CV_PATH, "match_my_cv")`, then registration with a sign-in link; no file input, file name or CV content; no wording that promises matches, a score or a percentage; a "sign-in did not complete" notice that keeps the action available. Render it once in `PublicJobBoard.tsx` above the list (outside the list query) and once in `PublicJobPage.tsx`, not for signed-in users.
    - Tests: exactly one per page and within the first viewport; click stores `/candidate/cv` with `match_my_cv`; no file chooser anywhere before sign-in; explanation present without interaction; board error state keeps the action; signed-in user sees the home page with no Visitor action.
    - _Requirements: 1.1, 1.2, 1.3, 1.5, 1.6, 1.7, 1.8, 2.1, 2.2, 2.7, 11.5_
  - [x] 8.2 Request referral entry on the job page
    - `PublicJobPage.tsx`: render `RequestReferralCta` in the existing action group when `referral_available` is true and nothing otherwise; the rest of the page renders when the flag is missing.
    - Tests: exactly one on a Referral_Job; none on an HL-posted job; none and no error when the flag is absent; "Register to apply" and sign-in unchanged; no Referrer detail in the rendered page.
    - _Requirements: 7.1, 7.2, 7.6, 7.7_

- [x] 9. Frontend: i18n audit
  - [x] 9.1 Parity, fallback and language switching
    - Audit that every string added in tasks 3 to 8 exists in `en.json`, `ar.json` and `he.json`, including accessible names; extend `locales.test.ts` for key parity; job text keeps `BidiText`; a missing key falls back to English for that key only.
    - Tests: parity across the three files; no raw key rendered in any of the three languages; switching language after choosing either entry updates strings and direction within 1 second and leaves the stored pair unchanged; job text rendered unaltered.
    - _Requirements: 13.1, 13.3, 13.4, 13.5, 15.9_

- [x] 10. Frontend: RTL, accessibility and 375 px
  - [x] 10.1 RTL, axe and small-screen tests
    - Extend `authScreens.test.tsx` and `referrals.rtl.test.tsx` (or sibling files): each new entry and state (Match my CV, Request referral, gate error, being prepared, Matches error, pending-approval items, referral setting disabled) renders `dir="rtl"` in Arabic and Hebrew and `ltr` in English; axe reports zero violations; no horizontal overflow at 375 px; touch targets of at least 44 by 44 px; one level-1 heading and landmark regions on every changed page; the failed action stays available by keyboard with entered values kept; status messages use `role` and do not move focus.
    - _Requirements: 13.2, 14.1, 14.2, 14.3, 14.4, 14.5, 14.6, 15.9_

- [x] 11. Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 12. Backend-side tests (no application code changes)
  - [x] 12.1 job-service public responses
    - Add to `tests/api/test_public_jobs.py` (or a sibling): for an HL-posted Job and a Referral_Job, the list and one-job responses have exactly the Public_Job_Fields and no Sensitive_Job_Data; `referral_available` expresses a Referral_Job; empty and error results leak nothing; the same "not open" result for unknown, closed, expired and hidden jobs; a request with no session is served and Candidate data, Match and score never appear.
    - _Requirements: 6.5, 7.8, 12.1, 12.2, 12.3, 12.4, 15.4_
  - [ ]* 12.2 Write property tests for public job responses
    - `hypothesis`, in job-service
    - **Property 5: Public job responses carry exactly the Public_Job_Fields**
    - **Property 6: Not-open results are indistinguishable**
    - **Validates: Requirements 6.5, 7.8, 12.1, 12.2, 12.3, 12.4**
  - [x] 12.3 ai-matching-service privacy
    - Add tests: no session, malformed, expired or revoked session gives 401 and no Match data; a Referrer and an HL_Admin get 403 with no data; a Candidate gets only their own Matches including count and paging fields; another Candidate's Match and an unknown id return identical responses; an unconfirmed CV returns `NotConfirmed`, zero Matches and stores none; computing or reading a Match changes no lifecycle state and creates no application.
    - _Requirements: 5.2, 6.1, 6.2, 6.3, 6.4, 6.6, 10.1, 10.2, 15.5_
  - [ ]* 12.4 Write property test for own matches only
    - `hypothesis`, in ai-matching-service
    - **Property 7: Own matches only**
    - **Validates: Requirements 6.2, 6.3**
  - [x] 12.5 application-service approval gate
    - Extend `test_referral_authorization.py` and the apply equivalent: no session is rejected; an Unapproved_Candidate and a missing candidate record get 403 (`apply_not_available`, `referral_not_available`); no application, referral request or timeline entry is created and existing data is unchanged; an approved Candidate is not blocked at any Match band.
    - _Requirements: 9.5, 9.6, 10.3, 15.6_
  - [ ]* 12.6 Write property test for the approval gate
    - `hypothesis`, in application-service
    - **Property 8: Non-approved candidates cannot apply or request a referral**
    - **Validates: Requirements 9.5, 9.6**

- [x] 13. Local end-to-end flows
  - [x] 13.1 Flow A: Match my CV
    - `backend/tests/e2e/public_jobs/test_match_my_cv_e2e.py` using `harness.py`: public board with no session, register, candidate record, CV upload and confirm, own Matches, and an Unapproved_Candidate refused on apply and on referral request. Skip without a local stack; no AWS credential or resource.
    - _Requirements: 2.2, 5.2, 6.2, 9.6, 15.1, 15.7_
  - [x] 13.2 Flow B: Request referral
    - `backend/tests/e2e/public_jobs/test_request_referral_e2e.py`: public Referral_Job, sign-in, an Approved_Candidate can request and an Unapproved_Candidate is refused with nothing created, and no response in the flow contains Referrer name, contact, link or identifier.
    - _Requirements: 7.6, 8.2, 8.3, 8.5, 9.6, 15.1, 15.8_

- [~] 14. Final validation
  - [x] 14.1 Backend checks per affected service
    - Run `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy .` and `uv run pytest` in `job-service`, `ai-matching-service`, `application-service` and `candidate-service`; run the existing referral and public-job contract tests; confirm no migration, endpoint or dependency was added.
    - _Requirements: 15.2, 15.11_
  - [x] 14.2 Frontend checks
    - Run `npm run lint`, `npm run format:check`, `npm run typecheck`, `npm run test` and `npm run build` in `frontend/`; confirm `package.json` is unchanged and `VITE_REFERRAL_REQUESTS_ENABLED` is in `.env.example`. Ask the user if questions arise.
    - _Requirements: 15.10, 15.11_

## Notes

- Tasks marked with `*` are optional property tests. The example tests inside each task are required, because Requirements 15.3 to 15.9 mandate them.
- Property tests map to the design: Properties 1 and 2 in 1.2, Property 3 in 1.4, Property 4 in 6.3, Properties 5 and 6 in 12.2, Property 7 in 12.4, Property 8 in 12.6.
- Flagged design items are explicit tasks: the one-on-one rule check (6.1), the `VITE_REFERRAL_REQUESTS_ENABLED` setting with its `.env.example` entry (7.1), and the Matches "being prepared" polling (4.2). If 4.2 shows the heuristic is too weak, the design says the fix is a response field owned by ai-matching-service; that needs a design update before any code.
- Tasks 3.1, 3.2, 4.1, 4.2, 6.4, 7.2, 7.3, 8.1 and 9.1 all edit the three locale files, and several edit the same page files, so they sit in separate waves.
- Answers to the Open Questions in `requirements.md` do not block these tasks; the current answers apply (no expiry change, no "register interest", no `apply` Intent).

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "6.1", "7.1", "12.1", "12.3", "12.5"] },
    { "id": 1, "tasks": ["1.2", "1.3", "2.1", "6.2", "12.2", "12.4", "12.6"] },
    { "id": 2, "tasks": ["1.4", "2.2", "3.1", "6.3"] },
    { "id": 3, "tasks": ["2.3", "3.2"] },
    { "id": 4, "tasks": ["4.1"] },
    { "id": 5, "tasks": ["4.2"] },
    { "id": 6, "tasks": ["6.4"] },
    { "id": 7, "tasks": ["7.2"] },
    { "id": 8, "tasks": ["7.3"] },
    { "id": 9, "tasks": ["8.1"] },
    { "id": 10, "tasks": ["8.2"] },
    { "id": 11, "tasks": ["9.1", "13.1", "13.2"] },
    { "id": 12, "tasks": ["10.1"] },
    { "id": 13, "tasks": ["14.1", "14.2"] }
  ]
}
```
