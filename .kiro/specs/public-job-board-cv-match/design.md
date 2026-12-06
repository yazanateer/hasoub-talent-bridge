# Design Document

**Status:** approved (2026-12-05)

## Overview

A Visitor gets two new entries on the public job board: "Match my CV" (board and job page) and
"Request referral" (job page, Referral_Jobs only). Both record an intent, send the Visitor through
the existing registration or sign-in, and continue into pages that already exist: the CV page, the
Matches page, and the candidate job page with its referral control. The same change tells an
Unapproved_Candidate why applying and referral are not yet open.

The change is almost entirely in the `frontend`. Code inspection found no need for a new service,
table, migration, endpoint, queue or dependency. Two small frontend settings or behaviours that the
requirements assumed to exist do not, and are designed here (see "Gaps found in the code").

### Owning services

| Service | Role in this feature | Change |
|---------|----------------------|--------|
| frontend | entries, Intent storage, continuation, messages, i18n | yes |
| job-service | `GET /public/jobs`, `GET /public/jobs/{id}` (`JobPublicListItem`, `JobPublicRead`) | none; new tests only |
| ai-matching-service | `GET /matches/me`, `GET /matches/me/jobs/{job_id}` | none; new tests only |
| application-service | apply and referral-request endpoints with the Approved_Active gate (`ApplyNotAvailable`, `ReferralNotAvailable`, both 403) | none; new tests only |
| candidate-service | CV upload, parse, confirm; candidate record | none |
| identity-service | sign-in, registration, Google (`/auth/google`, `safe_return_to`) | none |

### Data ownership

No data is created or moved. The CV and the candidate record stay in candidate-service. Matches stay in
ai-matching-service and are read through its existing candidate-facing endpoints. Applications and
referral requests stay in application-service. The only new stored value is the Intent, which lives in
the browser's tab-session storage and never reaches a server.

### Decision: the sign-in gate comes before any file selection

The CV pipeline stores a CV under the uploading Candidate's record and every CV endpoint requires a
session (`cv-upload-and-parsing`). Accepting a file from a Visitor would need an anonymous CV store with
its own retention, erasure and abuse rules, and a later "claim" step. That is a second CV domain. By
asking for sign-in first:

- nothing about a CV exists before an account does, so there is nothing to expire or erase;
- the existing parse, review, confirm and confirmation gate (Invariant 3) apply unchanged;
- the only state held before sign-in is a path and an Intent in the browser (Requirement 2).

The cost is one extra step before the Visitor sees a score. The CTA text says so up front (1.6).

## Architecture

### Flow 1: public board to PublicJobView (unchanged, shown for context)

```mermaid
flowchart LR
  V[Visitor] --> B[PublicJobBoard / PublicJobPage]
  B -->|usePublicJobs / usePublicJob<br/>GET /public/jobs, /public/jobs/id| JS[job-service<br/>PublicJobService]
  JS -->|JobPublicListItem / JobPublicRead| B
```

### Flow 2: Match my CV

```mermaid
flowchart TD
  A[Visitor chooses Match my CV<br/>MatchMyCvCta] --> S[rememberReturnTarget<br/>path=/candidate/cv, intent=match_my_cv]
  S --> AUTH[Register or sign in<br/>email or Google]
  AUTH -->|Referrer / HL_Admin| HOME[own home; Intent and target discarded]
  AUTH -->|Candidate| CV[/candidate/cv<br/>CandidateCvPage + MatchIntentGate/]
  CV -->|no candidate record| REG[/candidate/register/<br/>profile step]
  REG -->|profile saved| CV
  CV -->|CV not confirmed| FLOW[existing upload, parse, review, confirm<br/>candidate-service]
  FLOW -->|confirmed| CV
  CV -->|confirmed CV| M[/candidate/matches<br/>CandidateMatchesPage/]
  M -->|GET /matches/me| AIM[ai-matching-service<br/>own matches only]
```

The Intent is cleared when the Matches page is displayed.

### Flow 3: Request referral

```mermaid
flowchart TD
  A[Visitor chooses Request referral<br/>PublicJobPage] --> S[rememberReturnTarget<br/>path=/candidate/jobs/id, intent=request_referral]
  S --> AUTH[Register or sign in]
  AUTH --> J[CandidateJobDetailPage]
  J -->|Approved_Active| R[RequestReferralControl<br/>confirm dialog, existing]
  J -->|403 browsing_not_available| P[PendingApprovalJob<br/>reason + one next step]
```

### Gaps found in the code

Inspection of the code showed the requirements' table of "already there" is right except for the
following. Each is handled in this design and none needs a backend change.

1. **Google drops the stored target.** `GoogleCallbackPage` calls `googleLanding(account, outcome)`,
   which uses only `outcome.return_to` (the server's echo of the `return_to` the browser sent to
   `/auth/google/start`). `SignInPage` passes `return_to` only from router state `from`, and
   `RegisterPage` passes none. So a target stored by the public page is ignored after Google today.
   Sending it would also break Requirement 2.3 (nothing sent to a server). Design: the callback
   reads the browser-held target instead (`takeReturnLocation()`), and the Google button is not given
   a `returnTo` for these flows. `identity-service` and `safe_return_to` are untouched.
2. **Registration returns only to a job page.** `CandidateRegistrationPage` accepts a stored target
   only if it starts with `/candidate/jobs/`. It is widened to an allow-list (below).
3. **A Candidate without a record cannot use the CV page.** Sign-in returns to `/candidate/cv`
   without checking for a record. `MatchIntentGate` sends such a Candidate to the profile step and
   keeps the target and Intent, which gives Requirement 3.3's order.
4. **No "being prepared" state exists for the Matches list.** `MatchService.list_self` returns `[]`
   both when no Match has been computed yet and when there are no open jobs (or the Candidate is
   Placed or Declined). The page shows `matching.candidate.empty` in both cases. Design: the
   frontend treats an empty list as "being prepared" while the current CV version's
   `confirmed_at` is less than 10 minutes old, and polls every 3 s (the interval `useCvDocument`
   already uses). After that window the existing empty message shows. If this heuristic proves too
   weak in testing, the fix is a field on the `list_self` response owned by ai-matching-service; the
   design does not add it now.
5. **Next-step order differs.** `PendingApprovalJob.NextStep` checks register, CV, scheduling,
   profile. Requirement 9.2 needs register, CV, one-on-one, wait. It is reordered (below).
6. **No "referral unavailable" signal exists** for Requirement 8.7. A Visitor cannot learn it from an
   API. Design: one build-time frontend setting `VITE_REFERRAL_REQUESTS_ENABLED` (default `true`,
   listed in `frontend/.env.example`). When `false`, the action renders disabled with a reason.
7. **"Link to the Public_Job_Board" (4.4) for a signed-in Candidate.** The board redirects signed-in
   users, so the link on the candidate job page's error state goes to the candidate jobs list
   (`CANDIDATE_JOBS_PATH`), as it does today.

## Components and Interfaces

### Return target and Intent (`frontend/src/lib/auth/`)

Existing: `returnLocation.ts` (`RETURN_STORAGE_KEY = "htb.returnTo"`, `sanitizeReturnLocation`,
`rememberReturnLocation`, `takeReturnLocation`, `suppressReturnLocation`, `postSignInDestination`),
`googleFlow.ts`, `googleLanding.ts`.

New `returnIntent.ts`:

```ts
export const INTENTS = ["match_my_cv", "request_referral"] as const;
export type Intent = (typeof INTENTS)[number];
export const INTENT_STORAGE_KEY = "htb.returnIntent"; // JSON {intent, path}

/** Stores path and Intent together, replacing any earlier pair. Stores neither when
 *  either is invalid. */
export function rememberReturnTarget(path: string, intent: Intent): void;
/** The Intent, only if it was stored for this exact path. Does not clear it. */
export function peekIntent(path: string): Intent | null;
export function clearIntent(): void;
```

- `rememberReturnTarget` calls `sanitizeReturnLocation` and checks the Intent against `INTENTS`
  (2.4), then writes `htb.returnTo` (with `force: true`, as `PublicJobPage` does) and the Intent key.
  It replaces both keys, so exactly one pair exists (2.6).
- `takeReturnLocation` is unchanged and clears only the path, because `SignInPage` takes it before the
  destination page needs the Intent. The Intent is bound to its path, so a stale Intent cannot fire on
  another page.
- `clearIntent` is called by: `suppressReturnLocation(true)` (sign-out), a Referrer or HL_Admin
  sign-in, the Matches page on display, the candidate job page after it has acted on `request_referral`,
  and any read that finds invalid JSON (4.6).
- `sanitizeReturnLocation` gains one rule: the stored path must be one of the destinations below, so
  only a known in-app path is ever held (12.5).

Allow-list for Intent targets: `CANDIDATE_CV_PATH` (`match_my_cv`) and `candidateJobPath(id)`
(`request_referral`). The Matches path is reached by `MatchIntentGate`, not stored.

New pure function, `continuation.ts`, so Requirement 3 is testable without a browser:

```ts
type CvStatus = "confirmed" | "not_confirmed" | "unknown";
export function matchIntentDestination(input: {
  hasRecord: boolean; cv: CvStatus;
}): "register" | "cv" | "matches";
// no record -> register; confirmed -> matches; otherwise cv (unknown shows the CV page with an error, 3.9)
```

`postSignInDestination` already sends a Referrer or HL_Admin to their landing page because
`canAccess` refuses the Candidate paths (3.6). The Intent is cleared there too.

### Edits to existing sign-in paths

| File | Change | Requirement |
|------|--------|-------------|
| `pages/SignInPage.tsx` | no change to the destination logic; no `returnTo` passed to `GoogleSignInButton` when a stored target exists; clear Intent for non-Candidates | 3.5, 3.6 |
| `pages/GoogleCallbackPage.tsx`, `lib/auth/googleLanding.ts` | after `signInWithTokens`, use `takeReturnLocation()` for an existing account; for `new_account` as Candidate, go to registration and keep the target | 3.5, 4.2 |
| `pages/GoogleRolePage.tsx` | after the Role choice, same rule as the callback | 3.5 |
| `pages/CandidateRegistrationPage.tsx` | accept a stored target on the Intent allow-list (not only `/candidate/jobs/`) | 3.3, 3.4 |
| `pages/VerifyEmailPage.tsx` | none. It shows a sign-in link; sign-in then takes the target. A new tab has no target, so the home page opens (3.8) | 3.8 |
| `lib/auth/refresh.ts` | none. It already stores the page on session expiry with `force: true`, so a re-sign-in returns to the same page | 4.3 |

### New and changed components

| File | What | Requirement |
|------|------|-------------|
| `components/jobs/MatchMyCvCta.tsx` (new) | button and the explanation block (account needed, upload and confirm after sign-in, matches only after confirmation). On click: `rememberReturnTarget(CANDIDATE_CV_PATH, "match_my_cv")`, then navigate to `REGISTER_PATH`, with a "sign in" link to `SIGN_IN_PATH`. No file input | 1.1 to 1.7, 2.3 |
| `components/jobs/PublicJobBoard.tsx` | render `MatchMyCvCta` once, above the list | 1.1 |
| `pages/PublicJobPage.tsx` | render `MatchMyCvCta` once in the actions section; for `current.referral_available` add `RequestReferralCta` | 1.1, 7.1 to 7.4 |
| `components/jobs/RequestReferralCta.tsx` (new) | "Request referral" action plus the three adjacent statements; `rememberReturnTarget(candidateJobPath(id), "request_referral")` then register or sign in. Disabled with a reason when `VITE_REFERRAL_REQUESTS_ENABLED` is `false`. Not rendered when `referral_available` is missing from the response (7.7) | 7.1 to 7.7, 8.7 |
| `components/MatchIntentGate.tsx` (new) | used in `CandidateCvPage`. Reads `peekIntent(CANDIDATE_CV_PATH)`; with `match_my_cv` it uses `useCandidateRecord` and `useCvDocument` and applies `matchIntentDestination` via `<Navigate replace>`. A 5 s timeout sets `cv: "unknown"` and shows an inline error with retry, keeping the Intent. Without the Intent the page behaves as today | 3.1 to 3.4, 3.9, 5.3 |
| `pages/CandidateCvPage.tsx` (`ConfirmedSection`) | link to `CANDIDATE_MATCHES_PATH` when the current version is Confirmed. A failed confirm already leaves the review form with its edits in `CvReviewForm` | 5.4, 5.8 |
| `pages/CandidateMatchesPage.tsx` | "being prepared" state with 3 s polling (gap 4); error with retry on a failed fetch (already `ErrorState` + `refetch`); `clearIntent()` on display; shared advisory sentence beside each `BandBadge` in `MatchCard` | 5.5, 5.9, 10.4 |
| `components/jobs/PendingApprovalJob.tsx` | message covers apply and referral; `nextStep()` per 9.2; referral line when `referral_available`; three labelled items (Match, apply, referral) | 9.1 to 9.4, 9.7, 11.6, 11.7 |
| `pages/CandidateJobDetailPage.tsx` | when `peekIntent(candidateJobPath(id)) === "request_referral"` and the Candidate is Approved_Active, scroll the referral section into view and move focus to the existing `RequestReferralControl` trigger, then `clearIntent()`. It never opens the dialog or calls the API | 8.1, 8.2 |

`nextStep` is a pure function in `lib/jobs/nextStep.ts`:

```ts
export type NextStep = "register" | "cv" | "scheduling" | "wait";
export function nextStep(input: {
  hasRecord: boolean; cvConfirmed: boolean; lifecycle: LifecycleState | null;
}): NextStep;
// no record -> register; CV not confirmed -> cv;
// Registered or Under_Review -> scheduling; One_on_One_Scheduled -> wait
```

The mapping of lifecycle states to "book the one-on-one" follows `candidate-service`'s scheduling
rules and was confirmed against `scheduling_rules.py` (task 6.1). `decide_propose` accepts a fresh
proposal only in `Under_Review`; in `Registered` it rejects, because HL must first move the record to
review. `One_on_One_Scheduled` means a Meeting exists (a new proposal is a reschedule). So
`Registered` is not yet bookable, but Requirement 9.2 asks for the first unmet item and a `Registered`
Candidate has no one-on-one, so `Registered` and `Under_Review` both map to `scheduling` (the item
stays unmet until a Meeting exists); the UI text must not promise that booking is open in `Registered`.
`One_on_One_Scheduled` maps to `wait`. The state set is pinned by
`tests/services/test_scheduling_rules_bookable_states.py`.

### Consumed interfaces (reused, unchanged)

| Caller | Contract | Used for |
|--------|----------|----------|
| `lib/jobs/publicJobsApi.ts` | `GET /public/jobs`, `GET /public/jobs/{id}`; `Cache-Control: public, max-age=60`; 404 `job_not_open`; 429 | board and job page |
| `lib/matching/matchingApi.ts` | `GET /ai/matches/me` returns `MatchSelf[] \| NotConfirmed`; `GET /ai/matches/me/jobs/{job_id}`; Candidate role required | Matches page, own band |
| `lib/cv/cvApi.ts` | `fetchOwnCv`, upload, correct, confirm, retry | CV page |
| `lib/referrals/...` | `useReferralRequestForJob`, `useCreateReferralRequest`; errors `referral_not_available`, `job_not_open`, `dependency_unavailable` | referral control |
| `lib/applications/...` | apply endpoint; 403 `apply_not_available` | apply control |

### Failure and error behaviour

| Failure | Behaviour | Where |
|---------|-----------|-------|
| Public API timeout or error | existing `ErrorState` with retry; the register, sign-in and Match my CV actions stay on the page (the CTA is outside the list query) | `PublicJobBoard`, `PublicJobPage` |
| Sign-in or Google fails or is cancelled | existing sign-in errors; target and Intent stay stored; Google returns to the start page via `takeGoogleStart` | `SignInPage`, `GoogleCallbackPage` |
| Storage unavailable | `try/catch` as in `returnLocation.ts`; flow continues to the role's home | `returnIntent.ts` |
| Invalid or unreadable target or Intent | discarded silently, role's home | 4.6 |
| CV status check slow (5 s) or failing | CV page with inline error and retry; Intent kept | `MatchIntentGate` |
| CV upload, parse, confirm failures | existing states in `CandidateCvPage`, `CvUploadControl`, `CvReviewForm`; no change | 11.1, 11.2, 5.8 |
| Matches fail, or ai-matching-service slower than 10 s | `ErrorState` with retry on `CandidateMatchesPage`; other pages stay usable. The axios timeout for this call is set to 10 s | 5.9, 11.3 |
| Job closed after sign-in | candidate job page's existing error state (`publicJobs.notOpen`) with a link to the jobs list; Intent cleared | 4.4, 11.4 |
| Unapproved Candidate calls apply or referral directly | application-service 403 (`apply_not_available`, `referral_not_available`); nothing created; UI also shows no control | 9.5, 9.6 |
| Status of the Candidate unknown on the job page | error with retry and no apply or referral control | 9.7 |

Raw codes never reach the UI: messages go through `browsingErrorKey`, `referralErrorKey`,
`applicationErrorKey` and `cvErrorMessage` (11.9).

### Cross-service contracts

No contract is added or changed. The feature consumes the published REST contracts above through the
existing frontend API modules. The frontend talks only to the single public API origin; no internal
address appears in frontend code. No service-to-service call is added, so no new `app/clients/` module
is needed in any service.

## Data Models

### Browser storage (tab session only)

| Key | Value | Written by | Cleared by |
|-----|-------|------------|------------|
| `htb.returnTo` (existing) | same-origin path, at most 2048 chars | `rememberReturnTarget` / existing callers | `takeReturnLocation`, sign-out |
| `htb.returnIntent` (new) | `{"intent": "match_my_cv" \| "request_referral", "path": "<same path>"}` | `rememberReturnTarget` | `clearIntent`, sign-out, tab close |
| `htb.googleFrom` (existing) | start page for a cancelled Google round trip | `rememberGoogleStart` | `takeGoogleStart` |

No candidate data, Match, Referrer detail, job content or user identifier is stored (12.5).

### Server data

None added. Public representations are as defined by the existing schemas:

- `JobPublicListItem`: `id, title, company_name, location, is_remote, seniority, expiry_date, referral_available`.
- `JobPublicRead`: `id, title, company_name, location, is_remote, employment_type, seniority, description, required_skills, expiry_date, referral_available`.

These two field sets are the Public_Job_Fields; tests pin them exactly.

### Settings

| Setting | Service | Default |
|---------|---------|---------|
| `VITE_REFERRAL_REQUESTS_ENABLED` | frontend `.env.example` | `true` |

### i18n

New keys are added to `en.json`, `ar.json` and `he.json` under `publicJobs` (`matchMyCv.*`,
`requestReferral.*`, `pending.*` additions), `matching.candidate` (`preparing`, `bandGuide`) and `cv`
(`goToMatches`, `statusCheckFailed`). The existing `publicJobs.pending.bandIsGuide` text moves to the
shared `matching.bandGuide` key. `lib/…/locales.test.ts` already checks key parity. Job text is
rendered through `BidiText` so each block follows its own script (13.4).

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system-essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

Libraries: `fast-check` (frontend, already in `package.json`) and `hypothesis` (job-service,
ai-matching-service, application-service; already in their `pyproject.toml`).

### Property 1: Return_Target and Intent validation

*For any* string passed as a return path, `rememberReturnTarget` stores a path only if it is a
same-origin absolute path of at most 2048 characters with no scheme, no `//` or `/\` prefix, no control
character or backslash, and not an authentication screen; and *for any* Intent value outside `INTENTS`,
nothing is stored. After a rejected call, storage holds the state it held before the call, or nothing.

**Validates: Requirements 2.4, 3.7, 4.6, 12.5**

### Property 2: Exactly one pair, cleared on use

*For any* sequence of valid and invalid `rememberReturnTarget`, `takeReturnLocation`, `clearIntent` and
sign-out calls, storage holds at most one (path, Intent) pair, that pair is the last valid one stored
since the last clear, and `peekIntent(p)` returns an Intent only when `p` equals the stored path.

**Validates: Requirements 2.3, 2.5, 2.6**

### Property 3: Continuation destination

*For any* combination of role, record presence and CV status: a non-Candidate role resolves to its
landing path; a Candidate with `match_my_cv` resolves to registration when there is no record, to the
Matches page when the CV is confirmed, and otherwise to the CV page; and the result is always one of the
allow-listed in-app destinations.

**Validates: Requirements 3.1, 3.2, 3.3, 3.6, 3.9**

### Property 4: Exactly one next step, first unmet

*For any* candidate record state (absent or any lifecycle state) and CV confirmation flag, `nextStep`
returns exactly one item, and it is the first unmet item in the order register, CV, one-on-one, wait.

**Validates: Requirements 9.2**

### Property 5: Public job responses carry exactly the Public_Job_Fields

*For any* job (either source, any field values including application link, salary, nice-to-have skills,
poster, status, revision and counts), the serialised `JobPublicListItem` and `JobPublicRead` have
exactly their documented key sets, `referral_available` is true exactly for Referral_Jobs, and no
sensitive value of the job appears in the serialised output.

**Validates: Requirements 7.8, 12.1, 12.2, 12.4, 6.5**

### Property 6: Not-open results are indistinguishable

*For any* job that is unknown, paused, closed, expired or hidden, the public single-job request returns
the same status and the same body.

**Validates: Requirements 12.3**

### Property 7: Own matches only

*For any* set of candidates and match rows, listing matches as candidate X returns only rows owned by X,
and reading the match for a job X has no row for returns the same response as an unknown job.

**Validates: Requirements 6.2, 6.3**

### Property 8: Non-approved candidates cannot apply or request a referral

*For any* candidate lifecycle state other than Approved_Active, and for a missing candidate record, an
apply call and a referral-request call return 403 and leave the application and referral-request tables
and the timeline unchanged.

**Validates: Requirements 9.5, 9.6**

## Error Handling

Covered in "Failure and error behaviour" above. Principles: errors are shown through existing i18n
error keys; a failed step never discards the stored target or the user's entered values (4.1, 14.3);
status messages use `role="status"` or `role="alert"` so they are announced without moving focus
(14.2); retry actions repeat the operation once per activation and show the existing loading state
(11.8).

## Testing Strategy

Property-based tests run at least 100 iterations and carry the tag
`Feature: public-job-board-cv-match, Property N: <title>`. Each property is one test.

| Layer | Tests |
|-------|-------|
| Frontend property (`fast-check`) | Properties 1 to 4: `returnIntent.property.test.ts`, `continuation.property.test.ts`, `nextStep.property.test.ts` next to the code |
| Frontend example (Vitest + Testing Library) | `MatchMyCvCta` and `RequestReferralCta` render once, no file input, wording, disabled state; board and job page; email sign-in, Google sign-in (callback reads stored target, no `return_to` sent) and registration each continue to the stored destination; Referrer sign-in discards; cancelled Google and failed sign-in keep the pair; `MatchIntentGate` cases including the 5 s timeout; Matches "being prepared", error, advisory sentence per band in en, ar, he; `PendingApprovalJob` messages, no apply or referral control; `CandidateJobDetailPage` focuses the control and creates nothing |
| Frontend i18n, RTL, a11y | key parity (`locales.test.ts`), `dir="rtl"` for ar and he, axe with zero violations and no overflow at 375 px, extending `authScreens.test.tsx` and `referrals.rtl.test.tsx` |
| job-service (pytest + `hypothesis`) | Properties 5 and 6 added to `tests/api/test_public_jobs.py` or a sibling; exact key sets for HL and referral jobs; no session read |
| ai-matching-service | Property 7; examples: no session 401, wrong role 403, `NotConfirmed` for an unconfirmed CV and nothing stored |
| application-service | Property 8 in the existing `test_referral_authorization.py` and the apply equivalent; no-session and unapproved examples |
| Integration and contract | no contract changes, so existing `test_referral_contracts.py` and public-job contract tests must still pass |
| End-to-end | two black-box tests under `backend/tests/e2e/public_jobs/` using `harness.py`: Flow A (board, register, CV upload and confirm, own matches, unapproved cannot apply or ask for a referral) and Flow B (referral job, sign-in, approved and unapproved outcomes, no Referrer detail in any response) |

Why property tests where used: Properties 1 to 4 are pure functions over large input spaces; 5 to 8
are universal rules over generated records. UI rendering, copy, focus and layout use example tests,
because "for all inputs" statements add nothing there.

Checks per affected unit: from `frontend/`: `npm run lint && npm run format:check && npm run typecheck
&& npm run test && npm run build`; from each of job-service, ai-matching-service and
application-service: `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy .`,
`uv run pytest`.

## Dependency constraints

This design depends on, and does not redesign:

- **`public-job-board` (roadmap 11i):** public API, board, job page, own band for Unapproved_Candidates,
  `browsing_not_available` handling. Edited only as listed above.
- **`cv-upload-and-parsing` (spec 7):** upload, parse, review, confirm and the confirmation gate.
- **`matching-and-scoring` (spec 10):** Matches, bands, `NotConfirmed`, advisory-only scoring.
- **`google-sign-in` (spec 11e):** the start, callback and Role-choice flow. Only the client-side use of
  the stored target after it changes (gap 1).
- **`referral-requests`:** eligibility, the confirm step, one request per Candidate and job. If an
  environment lacks it, `VITE_REFERRAL_REQUESTS_ENABLED=false` disables the entry (8.7).
- **`auth-and-roles`:** session, roles and the `AuthGate`, `RouteGuard` and `canAccess` mechanism.

`public-job-board-v2` (draft) is not used.

## Requirements Traceability

| Requirement | Design element |
|-------------|----------------|
| 1 Match my CV entry | `MatchMyCvCta`, `PublicJobBoard`, `PublicJobPage`; i18n keys; decision section |
| 2 Nothing before sign-in | `returnIntent.ts`; no upload control in the CTA; existing session-required CV endpoints; Properties 1, 2 |
| 3 Continuation | `continuation.ts`, `MatchIntentGate`, `CandidateRegistrationPage`, `GoogleCallbackPage`, `googleLanding.ts`; Properties 1, 3 |
| 4 Interruption and recovery | stored pair kept on failure; `refresh.ts`; job-closed state; gap 7 |
| 5 CV flow and gate | existing CV flow; `ConfirmedSection` link; Matches "being prepared" and error states; gap 4 |
| 6 Matches private | existing `matches.py` (`require_role(CANDIDATE)`); Property 7 and example tests |
| 7 Request referral entry | `RequestReferralCta`; Property 5 |
| 8 Referral after sign-in | `CandidateJobDetailPage` focus, existing `RequestReferralControl`; setting for 8.7 |
| 9 Why not yet available | `PendingApprovalJob`, `nextStep`; application-service gates; Properties 4, 8 |
| 10 Advice only | shared `matching.bandGuide` beside every candidate-facing band; no eligibility input from scores |
| 11 Failure handling | failure table; existing error keys |
| 12 Public responses private | `job_public.py` schemas; Properties 1, 5, 6 |
| 13 Languages and RTL | i18n keys in en, ar, he; `BidiText`; locale and RTL tests |
| 14 Accessibility, small screens | `role` and focus handling; axe and 375 px tests |
| 15 Tests and local operation | Testing Strategy; no cloud resource; `.env.example` entry |
