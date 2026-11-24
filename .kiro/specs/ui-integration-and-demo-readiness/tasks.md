# Implementation Plan

**Status:** approved (2026-11-23)

## Overview

Tasks follow `design.md` (approved 2026-11-23); section numbers such as "3.7"
refer to it, and `Appendix A` is the page audit. Requirement ids are `R<n>.<m>`
in the design and `<n>.<m>` below. Order: foundation, shell, session, auth
screens, landing pages, candidate-service endpoint, admin pages, candidate
threads, page alignment, configuration and demo tooling, verification.

Conventions for every task:

- Frontend paths are under `frontend/src/`. Every user-facing string goes
  through `t('scope.key')` with keys added to `en.json`, `ar.json` and
  `he.json` in the same task. Use logical (`ms-`, `ps-`, `text-start`) classes.
- Alignment tasks keep requests, response handling, `data-testid` values and
  existing test assertions unchanged (11.8).
- Until task 10 reaches a page, it still renders its own `<main>` and `<h1>`;
  that is expected and is fixed by the alignment tasks.
- A task is done when the checks named in `AGENTS.md` pass for what it touched
  (frontend: lint, format:check, typecheck, test, build; backend: ruff check,
  ruff format --check, mypy, pytest in each affected service).

## Tasks

- [x] 1. Foundation: tokens, components, i18n, routes, status map, patterns
  - [x] 1.1 Replace the typeface and set design tokens
    - Add `@fontsource-variable/noto-sans`, `-noto-sans-arabic`, `-noto-sans-hebrew`; remove `@fontsource-variable/geist` (`frontend/package.json`, lockfile via `npm install`).
    - In `frontend/src/index.css`: `--font-sans` stack, neutral tokens, single accent, `--ring`, `--breakpoint-wide: 641px`, narrow-viewport 2.75rem touch-target base rule with the inline-prose link exemption (3.5).
    - _Requirements: 9.18, 9.19, 9.20, 10.2, 10.3_
  - [x] 1.2 Generate the shadcn components
    - Add `input`, `label`, `table`, `badge`, `alert`, `alert-dialog`, `sheet`, `dropdown-menu`, `breadcrumb`, `separator` to `frontend/src/components/ui/`; strip shadows, gradients and animation; use logical classes and a solid overlay (3.4).
    - _Requirements: 9.7, 10.8_
  - [x] 1.3 Persist the language and fix i18n fallback
    - `frontend/src/i18n/index.ts`: read `htb.language` synchronously before init (valid values only, else `en`), write on `languageChanged`, add `returnNull: false`, `returnEmptyString: false`.
    - Locale files: `language.en/ar/he` become "English", "العربية", "עברית"; add `common.notProvided`, `retry`, `cancel`, `confirm`, `dismiss`, `loadMore`, `reset`.
    - _Requirements: 5.3, 5.4, 5.5, 5.6, 10.11, 10.12_
  - [x] 1.4 Create the route table and drive `App.tsx` from it
    - `frontend/src/lib/routes/routes.ts`: `AppRoute` list for the existing 37 routes with `access`, `titleKey`, `parent`, `navId`; `frontend/src/lib/routes/access.ts`: `canAccess`, `landingPath`, `currentNavId` (3.1, 3.7, 4.1). Route titles added to all three locale files.
    - Refactor `frontend/src/App.tsx` to render from the table, keeping existing guards and `App.test.tsx` passing.
    - _Requirements: 5.12, 5.14, 8.7, 8.12_
  - [x] 1.5 Add the status map and `StatusBadge`
    - `frontend/src/lib/status/statusStyles.ts` (total `Record` per enum, distinct `(tone, emphasis, icon)` per kind) and `frontend/src/components/patterns/StatusBadge.tsx` (3.6).
    - Turn `ApplicationStatusBadge`, `BandBadge`, `CvStatusBadge`, `JobStatusBadge`, `ApprovalStateBadge` into thin wrappers that keep their `data-testid` and `data-status`.
    - _Requirements: 6.10, 9.6, 10.10_
  - [x] 1.6 Add the shared page patterns
    - In `frontend/src/components/layout/` and `components/patterns/`: `Page`, `PageHeader`, `Breadcrumbs`, `Panel`, `DataTable`, `FilterToolbar`, `LoadingState`, `EmptyState`, `ErrorState`, `FormField`, `FormError`, `SubmitButton`, `ConfirmDialog`, `ToastProvider` + `useToast` (3.3). Mount `ToastProvider` in `main.tsx`.
    - _Requirements: 9.1, 9.2, 9.3, 9.4, 9.5, 9.8, 9.9, 9.10, 9.11, 9.12, 9.13, 9.14, 9.15, 9.16, 9.17, 10.4, 10.5, 10.6_
  - [x]* 1.7 Write tests for status map and patterns
    - `statusStyles.test.ts`: totality, distinct triples, labels resolve in all three languages. `DataTable` mirrored under `dir="rtl"`; `ConfirmDialog` focus, Escape, restore; double submit sends one request; toast stays at least 5 s (fake timers).
    - _Requirements: 9.3, 9.6, 9.12, 9.15, 9.16, 9.17_
  - [x]* 1.8 Write property test for route access
    - **Property 3: Route access matches the route table**
    - **Validates: Requirements 5.14, 8.12**

- [x] 2. Application shell and role-aware navigation
  - [x] 2.1 Implement navigation configuration
    - `frontend/src/lib/nav/navConfig.ts` (`NAV_BY_ROLE`, `buildNav`, `formatBadge`) and `frontend/src/lib/nav/useNavContext.ts` using `useCandidateRecord` and `useReferrerProfile` (3.1). Entry labels and unavailable reasons under `nav.*`; the admin badge count is wired in 8.1.
    - _Requirements: 6.7, 8.1, 8.2, 8.3, 8.4, 8.5, 8.6, 8.14, 8.15_
  - [x] 2.2 Build the shell and public layout and wire the route tree
    - `frontend/src/components/layout/`: `AppShell`, `SideNav`, `NavSheet`, `AccountMenu`, `LanguageSwitcher`, `PublicLayout`, `AuthCard` (3.2). Skip link first, one `aria-current`, tab title from the route `titleKey`, focus on `main` per navigation, hash-target scrolling, narrow menu open/close/Escape/focus return.
    - `frontend/src/App.tsx`: `PublicLayout` / `AuthGate` / `AppShell` / `RouteGuard` tree (see Architecture); `AuthNavigationBridge` clears the query cache on sign-out.
    - _Requirements: 5.1, 5.2, 5.3, 5.7, 5.8, 5.9, 5.10, 5.11, 5.12, 5.13, 5.14, 8.7, 8.12, 8.15, 10.7, 10.8_
  - [x]* 2.3 Write property tests for navigation
    - **Property 1: Navigation entries depend on Role only**
    - **Property 2: Badge text**
    - **Validates: Requirements 6.7, 8.1, 8.2, 8.3, 8.4, 8.5, 8.6**
  - [x]* 2.4 Write shell example tests
    - `AppShell.test.tsx`: skip link focus, landmarks, narrow sheet behaviour, account menu, not-authorized inside the shell with no page request.
    - _Requirements: 5.9, 5.10, 5.13, 5.14, 8.12_

- [x] 3. Session renewal and return location
  - [x] 3.1 Implement return location and post-sign-in destination
    - `frontend/src/lib/auth/returnLocation.ts` (`sanitizeReturnLocation`, store/take in `sessionStorage["htb.returnTo"]`); `AuthGate` stores the location on redirect and keeps `state.from` as fallback; destination rule uses `canAccess` and `landingPath` (3.7).
    - _Requirements: 4.4, 4.7, 4.8_
  - [x] 3.2 Implement single-flight renewal
    - `frontend/src/lib/auth/refresh.ts` and `installAuthInterceptors` in `frontend/src/lib/api.ts`: rules 1-7 of 3.7, `endSession("expired")`, `storage` event adoption in `frontend/src/lib/auth/sessionStore.ts`. Add `refresh` to `frontend/src/lib/auth/authApi.ts`.
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.5, 4.6_
  - [x]* 3.3 Write property tests for session logic
    - **Property 4: Return location is safe and permitted**
    - **Property 5: Single-flight session renewal**
    - **Validates: Requirements 4.1, 4.2, 4.3, 4.7, 4.8**

- [x] 4. Authentication screens
  - [x] 4.1 Add auth API wrappers, password policy and verification guard
    - `frontend/src/lib/auth/authApi.ts` (`register`, `verifyEmail`, `resendVerification`, `requestPasswordReset`, `confirmPasswordReset` with timeouts and error mapping), `passwordPolicy.ts` (`unmetRules`), `verification.ts` (one request per token per page load) (3.7). Add `auth.*` keys.
    - _Requirements: 1.2, 1.5, 2.1, 3.7_
  - [x] 4.2 Build `RegisterPage`
    - `frontend/src/pages/RegisterPage.tsx` + route: RHF + Zod, Candidate/Referrer choice only, confirmation view with resend (single request while pending) and sign-in link, 409 / 422 / network handling.
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 1.8, 1.9, 1.10_
  - [x] 4.3 Build `VerifyEmailPage`
    - `frontend/src/pages/VerifyEmailPage.tsx` + route: progress, success, invalid/empty token with resend form, unreachable with retry using the same token.
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7, 2.9_
  - [x] 4.4 Build `ForgotPasswordPage` and `ResetPasswordPage`
    - `frontend/src/pages/ForgotPasswordPage.tsx`, `ResetPasswordPage.tsx` + routes: identical acknowledgement, no request on load, mismatch and rule messages, success clears form state, invalid-token link to the request screen, retryable failures keep the token.
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7, 3.8, 3.9, 3.10, 3.11, 3.12_
  - [x] 4.5 Align `SignInPage`
    - `frontend/src/pages/SignInPage.tsx`: `PublicLayout`, links to register and forgot-password, session-expired notice, resend action for `verification_required`, redirect via the 3.1 rule. Existing error keys and `SignInPage.test.tsx` stay valid.
    - _Requirements: 1.1, 2.8, 3.1, 4.4, 4.7, 4.8_
  - [x] 4.6 Write auth screen tests
    - One success and one failure test per path of requirements 1-3 (register, verify incl. StrictMode single request, forgot, reset, sign-in resend) in `frontend/src/pages/*.test.tsx`.
    - _Requirements: 1.2, 1.4, 1.5, 1.6, 1.7, 1.10, 2.2, 2.3, 2.4, 2.5, 2.7, 2.8, 3.2, 3.3, 3.4, 3.6, 3.7, 3.9, 3.10, 3.12_
  - [x]* 4.7 Write property test for credential validation
    - **Property 6: Credential form validation**
    - **Validates: Requirements 1.4, 1.5, 3.3, 3.7**

- [x] 5. Landing, role home, not-found, not-authorized
  - [x] 5.1 Rewrite the public landing page
    - `frontend/src/pages/HomePage.tsx`: name, purpose sentence, sign-in and register links, language switcher, redirect when signed in; remove the health query and `backend.*` keys. Rewrite `HomePage.test.tsx` for the new behaviour (the only existing test whose assertions change, G10).
    - _Requirements: 1.1, 4.9, 4.11_
  - [x] 5.2 Add role home, not-found and shell-hosted not-authorized pages
    - `frontend/src/pages/RoleHomePage.tsx` (`/home`: admin redirect, no-record Candidate redirect to `/candidate/register`, status badge and next step; `home.*` keys), `NotFoundPage.tsx` (shell when signed in, public layout otherwise), `NotAuthorizedPage.tsx` inside the shell. Add routes.
    - _Requirements: 4.7, 4.10, 5.14, 5.15, 8.2, 8.4_

- [x] 6. Candidate-service admin candidate list
  - [x] 6.1 Implement `GET /admin/candidates`
    - `backend/services/candidate-service/app/schemas/candidate.py` (`CandidatePageAdmin`), `app/services/` (`list_candidates`: `_require_admin`, `visible_records`, current records only, `icontains(autoescape=True)`, keyset cursor on `(created_at, id)`, `total`, `limit=0` without audit, `record_many` for returned items), `app/api/admin_review.py` (`admin_only`, validation) (3.8).
    - _Requirements: 6.1, 6.2, 6.11_
  - [x] 6.2 Write endpoint tests
    - `tests/api/test_admin_candidate_list.py` and `tests/contracts/`: state filter, name search incl. `%` and `_`, paging, stable order, 422 cases, `limit=0`, 401, 403 for Candidate and Referrer, erased and non-current excluded, audit rows, response shape; 403 for Candidate/Referrer on `/admin/meetings` and `/admin/meetings/pending-outcome` if absent.
    - _Requirements: 6.1, 6.2, 6.11, 7.9, 13.7_
  - [x]* 6.3 Write property test for the list contract
    - **Property 7: Candidate list is the ordered, complete, stable match set**
    - `tests/integration/` with Hypothesis, skipped without `DATABASE_URL`.
    - **Validates: Requirements 6.1, 13.7**

- [x] 7. Checkpoint - Foundation, shell, auth and list endpoint
  - Ensure all tests pass, ask the user if questions arise.

- [x] 8. HL_Admin pages
  - [x] 8.1 Add admin candidate API and hooks
    - `frontend/src/lib/candidates/adminApi.ts` (`fetchCandidatePage`, `fetchRegisteredCount`, `CandidatePageAdmin` type), `useCandidateDirectory.ts` (`useCandidatePage`, `useNewRegistrationsCount`, 60 s poll, HL_Admin only); feed the count into `useNavContext`.
    - _Requirements: 6.1, 6.7_
  - [x] 8.2 Build `AdminNewRegistrationsPage`
    - `frontend/src/pages/AdminNewRegistrationsPage.tsx` + route and nav entry: table, per-row pending "Move to review" using `moveToReview`, count and cache updates, toast with review-queue link, 409 `current_status` badge, retryable error, loading and empty states.
    - _Requirements: 6.3, 6.4, 6.5, 6.6, 6.7, 6.9, 6.12, 6.13_
  - [x] 8.3 Build `AdminCandidatesPage`
    - `frontend/src/pages/AdminCandidatesPage.tsx` + route: URL-param search (300 ms debounce) and state select in `FilterToolbar`, `StatusBadge`, row links, "Load more", clear-filters empty state, link to `/admin/search`.
    - _Requirements: 6.8, 6.10, 6.13, 6.14, 11.10_
  - [x] 8.4 Align `AdminReviewQueuePage`
    - `frontend/src/pages/AdminReviewQueuePage.tsx`: `DataTable` with a status column; request unchanged.
    - _Requirements: 6.10, 11.7, 11.8_
  - [x] 8.5 Build the scheduling overview
    - `frontend/src/lib/scheduling/mergeSections.ts` (`mergeMeetingSections`), additions to `schedulingApi.ts`, `frontend/src/pages/AdminSchedulingPage.tsx` + route: awaiting-write-up section, 7-day window with "Show 7 more days", candidate names via `useCandidateRecordAdmin`, row link to `adminCandidatePath` with `#scheduling`, loading / empty / error states; `id="scheduling"` on `AdminSchedulingPanel` (3.9).
    - _Requirements: 7.1, 7.2, 7.3, 7.4, 7.5, 7.6, 7.7, 7.8_
  - [x] 8.6 Replace links on admin home and account page
    - `frontend/src/pages/AdminPage.tsx`: count panel (new registrations, pending referrer approvals, meetings awaiting write-up) as text; `AccountPage.tsx`: email, Role and sign-out only (3.11).
    - _Requirements: 8.11_
  - [x] 8.7 Add record-page links and ranking links
    - `AdminCandidateRecordPage.tsx`: links to file, `#scheduling`, file `#threads`, breadcrumbs, `StatusBadge`; `id="threads"` on the thread panel; `AdminJobsPage.tsx` and `AdminJobDetailPage.tsx`: "Ranking" link to `adminJobRankingPath`; no request changes.
    - _Requirements: 8.8, 8.9, 8.10, 11.5, 11.10, 11.11_
  - [x] 8.8 Write admin page tests
    - Tests for new registrations (move success, 409, failure, empty, badge decrement), directory (filter, search, paging, empty), scheduling overview (sections, states, forbidden path not mounted), admin home panel.
    - _Requirements: 6.3, 6.4, 6.5, 6.6, 6.9, 6.12, 6.13, 6.14, 7.3, 7.5, 7.6, 7.7_
  - [x]* 8.9 Write property test for meeting sections
    - **Property 8: Meeting sections partition the input**
    - **Validates: Requirements 7.3**

- [x] 9. Candidate threads page
  - [x] 9.1 Add `/candidate/threads`
    - `frontend/src/pages/CandidateThreadsPage.tsx` rendering `CandidateThreadsSection` (gap G4) + route and nav entry; `CandidateThreadPage` back link targets the list.
    - _Requirements: 8.2, 11.6_

- [x] 10. Align existing pages (Appendix A; one area per task)
  - [x] 10.1 Candidate area
    - Pages `CandidateRegistrationPage`, `CandidateProfilePage`, `CandidateCvPage`, `CandidateSchedulingPage`, `CandidateFilePage`, `CandidateThreadPage`, `CandidateMatchesPage`, `CandidateJobsPage`, `CandidateJobDetailPage`, `CandidateApplicationsPage`: `Page` + `PageHeader`, breadcrumbs for child pages, shared states and badges, `FilterToolbar` on jobs; unavailable-state nav entries show the existing explanation block.
    - _Requirements: 8.6, 8.7, 8.10, 11.5, 11.7, 11.8, 11.9, 11.11, 11.12_
  - [x] 10.2 Referrer area
    - `ReferrerProfilePage`, `ReferrerJobsPage` (and `ReferrerGate` without its own `<main>`), `ReferrerJobFormPage` (new and edit), `ReferrerThreadsPage`, `ReferrerThreadPage`: layout alignment, breadcrumbs, form pattern.
    - _Requirements: 8.5, 8.7, 8.10, 11.7, 11.8_
  - [x] 10.3 Admin candidate area
    - `AdminCandidateFilePage` (thread panel `id="threads"`), `AdminCandidateThreadPage`, `AdminDeletionRequestsPage`: layout alignment and breadcrumbs.
    - _Requirements: 8.10, 11.7, 11.8_
  - [x] 10.4 Admin referrers and applications
    - `AdminReferrerQueuePage`, `AdminReferrerAccountPage`, `AdminReferrerThreadPage`, `AdminApplicationsPage`, `AdminApplicationDetailPage`: layout alignment, badge wrappers, breadcrumbs.
    - _Requirements: 8.9, 8.10, 11.7, 11.8_
  - [x] 10.5 Admin jobs, search and ranking
    - `AdminJobsPage`, `AdminJobFormPage` (new and edit), `AdminJobDetailPage`, `AdminJobRankingPage`, `AdminSearchPage`: layout alignment, form pattern, breadcrumbs; requests and displayed data unchanged.
    - _Requirements: 8.10, 11.3, 11.7, 11.8, 11.10, 11.11_

- [x] 11. Checkpoint - Frontend pages
  - Ensure all tests pass, ask the user if questions arise.

- [x] 12. Configuration, demo tooling and documents
  - [x] 12.1 Reconcile `.env.example` files and add env tests
    - Demo values per 4.5 in identity, job and ai-matching `.env.example` (comments name the standalone alternative); per service `tests/test_env_example.py` (keys equal `Settings` fields) in all five services; `backend/tests/config/test_shared_keys.py` (shared-key equalities, `*_SOURCE_KIND=http`); check `frontend/.env.example` covers every `VITE_` name.
    - _Requirements: 12.1, 12.2, 12.16_
  - [x] 12.2 identity-service `demo-purge`
    - `backend/services/identity-service/app/cli.py` and `app/services/`: refuses unless `APP_ENV=dev`; removes accounts matching `demo.%@example.org` and their rows in one transaction; no-op when empty. Tests incl. metadata-table completeness.
    - _Requirements: 12.8, 12.10, 12.13_
  - [x] 12.3 candidate-service `demo-purge`
    - `backend/services/candidate-service/app/cli.py`: `demo-purge --account-ids`, same rules; tests incl. metadata-table completeness.
    - _Requirements: 12.8, 12.10, 12.13_
  - [x] 12.4 job-service `demo-purge`
    - `backend/services/job-service/app/cli.py`: same rules; tests incl. metadata-table completeness.
    - _Requirements: 12.8, 12.10, 12.13_
  - [x] 12.5 application-service `demo-purge`
    - `backend/services/application-service/app/cli.py`: same rules; tests incl. metadata-table completeness.
    - _Requirements: 12.8, 12.10, 12.13_
  - [x] 12.6 ai-matching-service `demo-purge`
    - `backend/services/ai-matching-service/app/cli.py`: same rules; tests incl. metadata-table completeness.
    - _Requirements: 12.8, 12.10, 12.13_
  - [x] 12.7 Create the `backend/demo/` project with guard and preflight
    - `backend/demo/pyproject.toml` (httpx, python-docx), `demo/__main__.py`, `guard.py` (`APP_ENV == dev` for each service, loopback URLs, exit 2), `preflight.py` (health plus migrated-table probes, messages naming service and fix), `.env.example` (`DEMO_PASSWORD`, base URLs) (4.6).
    - _Requirements: 12.9, 12.10, 12.16_
  - [x] 12.8 Implement the seed command
    - `backend/demo/demo/seed.py` and `dataset.py`: idempotent `ensure_*` steps in the order of 4.6 through public contracts only; fictional names incl. Arabic and Hebrew script; generated DOCX CV; polling with 60 s limits; completion report.
    - _Requirements: 12.4, 12.5, 12.6, 12.7, 12.8, 12.14_
  - [x] 12.9 Implement the purge command
    - `backend/demo/demo/purge.py`: collect demo account ids from identity admin `GET /accounts`, run each service's `demo-purge` in order (application, job, ai-matching, candidate, identity), stop at first failure.
    - _Requirements: 12.8, 12.10, 12.13_
  - [x] 12.10 Add the mail sink profile and generalize the e2e harness
    - `docker-compose.yml`: optional `mailpit` service under profile `mail`; move `backend/tests/e2e/threads/conftest.py` logic to `backend/tests/e2e/harness.py` starting all five services; threads e2e imports it.
    - _Requirements: 12.11, 12.15_
  - [x] 12.11 Write demo tool unit tests
    - `backend/demo/tests/`: guard and preflight messages, `ensure_*` twice with `httpx.MockTransport` creates nothing the second time, no secret-looking strings in demo files.
    - _Requirements: 12.9, 12.10, 12.14, 12.16_
  - [x]* 12.12 Write property test for the demo guard
    - **Property 9: Demo guard refuses any non-dev environment**
    - **Validates: Requirements 12.10**
  - [x]* 12.13 Write the demo end-to-end test
    - `backend/tests/e2e/demo/`: seed twice with equal counts, assert dataset through public APIs, add a non-demo account, purge, assert only demo data is gone.
    - _Requirements: 12.4, 12.5, 12.6, 12.13, 12.14_
  - [x] 12.14 Write README section and demo script
    - `README.md` "Run the full local demo" (ordered steps, ports, mail sink and link opening); `docs/demo/demo-script.md` (credentials table, one flow each for Candidate, HL_Admin, Referrer; note that "awaiting write-up" fills after a meeting time passes).
    - _Requirements: 12.3, 12.11, 12.12, 12.15, 12.16_
  - [x] 12.15 Update steering and roadmap
    - `.kiro/steering/structure.md`: one line for `backend/demo/`; `docs/roadmap.md`: row for this spec.
    - _Requirements: 12.8_

- [x] 13. Verification
  - [x] 13.1 Navigation per Role test
    - `frontend/src/components/layout/AppShell.nav.test.tsx`: for each Role the rendered entry labels equal the ordered list in 8.2-8.4 and no other-Role entry; no dashboard, pipeline or analytics entry; Candidate has "My matches", HL_Admin has "Candidate search and ranking".
    - _Requirements: 8.2, 8.3, 8.4, 8.14, 11.9, 11.10, 13.1_
  - [x] 13.2 i18n parity and source-scan test
    - `frontend/src/i18n/i18n.test.ts`: key parity across three locales, source scan for unresolved key literals, English fallback for a missing key, Noto code-point coverage of locale characters.
    - _Requirements: 9.18, 10.11, 10.12, 13.5_
  - [x] 13.3 Direction and persistence test
    - `frontend/src/i18n/direction.test.tsx`: `en` sets `ltr`; `ar` and `he` set `rtl` and `lang`; choice persists and is applied before first render; default English.
    - _Requirements: 5.4, 5.5, 5.6, 13.6_
  - [x] 13.4 Page_Audit consistency check
    - `frontend/src/lib/routes/pageAudit.test.ts`: parse the table between `page-audit:start/end` in `design.md` Appendix A and compare with `routes.ts`; fail naming the route for a missing row, an orphan row, or a "Reached via" that is not an existing `nav:` entry, parent route, `public`, `menu:account` or `redirect`.
    - _Requirements: 11.1, 11.3, 11.4, 11.6, 13.8_
  - [x] 13.5 Session renewal tests
    - `frontend/src/lib/api.refresh.test.ts`: concurrent 401s send one renewal and retry each once; rejected renewal clears tokens and shows sign-in with the notice; unreachable renewal keeps the session; second 401 ends the session; sign-out clears tokens when revocation fails.
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.5, 4.6, 13.3, 13.4_
  - [x] 13.6 Static accessibility and config checks
    - `frontend/src/test/static.test.ts`: `<h1` only in `PageHeader`, `AuthCard`, `NotFoundPage`; every `VITE_` name used is in `frontend/.env.example`; WCAG contrast of token pairs from `index.css` (text 4.5:1, focus ring and boundaries 3:1).
    - _Requirements: 10.2, 10.3, 10.7, 12.1_
  - [x] 13.7 Manual demo checklist
    - `docs/demo/manual-checklist.md`: one numbered journey per Role against the Demo_Dataset, expected result and pass/fail per step, each language exercised on at least one page per Role, tester name and date fields.
    - _Requirements: 13.9, 13.10_

- [x] 14. Final checkpoint - Run all checks
  - From `frontend/`: `npm run lint && npm run format:check && npm run typecheck && npm run test && npm run build`.
  - In each of `identity-service`, `candidate-service`, `job-service`, `application-service`, `ai-matching-service` and `backend/demo`: `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy .`, `uv run pytest`.
  - Ensure all tests pass, ask the user if questions arise.
  - _Requirements: 13.11, 13.12_

## Notes

- Tasks marked `*` are optional. Example tests required by requirement 13 are not optional; property tests and the demo end-to-end test are.
- Property numbers refer to the Correctness Properties in `design.md`. Frontend property tests use fast-check (add as a dev dependency in the first task that uses it); backend ones use Hypothesis.
- Do not implement `Appendix B` open points beyond their approved resolutions: 7-day meeting window, per-service `demo-purge`, inline-prose link exemption, the two new pages and admin-home panel, steering and roadmap updates, rewriting `HomePage.test.tsx`.

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "6.1", "12.1"] },
    { "id": 1, "tasks": ["1.2", "6.2", "12.2", "12.3", "12.4", "12.5", "12.6"] },
    { "id": 2, "tasks": ["1.3", "6.3", "12.7"] },
    { "id": 3, "tasks": ["1.4", "12.8"] },
    { "id": 4, "tasks": ["1.5", "12.9"] },
    { "id": 5, "tasks": ["1.6", "12.10", "12.11"] },
    { "id": 6, "tasks": ["1.7", "1.8", "2.1", "12.12", "12.13", "12.14", "12.15"] },
    { "id": 7, "tasks": ["2.2"] },
    { "id": 8, "tasks": ["2.3", "2.4", "3.1"] },
    { "id": 9, "tasks": ["3.2"] },
    { "id": 10, "tasks": ["3.3", "4.1"] },
    { "id": 11, "tasks": ["4.2"] },
    { "id": 12, "tasks": ["4.3"] },
    { "id": 13, "tasks": ["4.4"] },
    { "id": 14, "tasks": ["4.5"] },
    { "id": 15, "tasks": ["4.6", "4.7", "5.1"] },
    { "id": 16, "tasks": ["5.2"] },
    { "id": 17, "tasks": ["8.1"] },
    { "id": 18, "tasks": ["8.2"] },
    { "id": 19, "tasks": ["8.3"] },
    { "id": 20, "tasks": ["8.4"] },
    { "id": 21, "tasks": ["8.5"] },
    { "id": 22, "tasks": ["8.6"] },
    { "id": 23, "tasks": ["8.7"] },
    { "id": 24, "tasks": ["8.8", "8.9", "9.1"] },
    { "id": 25, "tasks": ["10.1"] },
    { "id": 26, "tasks": ["10.2"] },
    { "id": 27, "tasks": ["10.3"] },
    { "id": 28, "tasks": ["10.4"] },
    { "id": 29, "tasks": ["10.5"] },
    { "id": 30, "tasks": ["13.1", "13.2", "13.3", "13.4", "13.5", "13.6", "13.7"] }
  ]
}
```
