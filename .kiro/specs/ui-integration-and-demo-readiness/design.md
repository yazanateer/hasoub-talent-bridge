# Design Document

**Status:** approved (2026-11-23)

Feature: `ui-integration-and-demo-readiness`. Requirements: `requirements.md`
(approved 2026-11-23). Statements below are based on the code in the repository
on the date of writing; requirement and criterion numbers are written `R<n>.<m>`.

## Overview

The work is almost entirely in the Frontend. The backend changes are one
additive read endpoint in candidate-service, small per-service additions for
the demo, and configuration. No domain rule of any service changes.

Findings that shape the design (from the code, not from the requirements):

- `lib/api.ts` handles 401 by clearing the session and redirecting. There is no
  refresh call, although identity-service has `POST /auth/refresh`, which
  **rotates** the refresh token (`rotate_refresh_token`). Two concurrent
  refreshes with the same token would make the second fail, so single-flight is
  required for correctness, not only for tidiness.
- Every page renders its own `<main className="min-h-screen ...">` and its own
  `<h1>`. Inside a shell these would nest `<main>` landmarks and duplicate the
  level-one heading (R10.7). All 37 existing routes therefore need at least a
  layout alignment (Appendix A).
- Only `components/ui/button.tsx` exists from shadcn. Inputs use a per-file
  `inputClass`; badges are five unrelated local components with their own tone
  maps; native `<select>` is used in filters.
- The language is not persisted (`i18n/index.ts` hard-codes `lng: "en"`), the
  switcher exists only in `HomePage`, and `language.en/ar/he` are "EN/AR/HE".
- The font is Geist (`index.css`), which has no Arabic or Hebrew glyphs.
- `HomePage` calls the health endpoint (R4.11 forbids it).
- Candidate-service `GET /admin/review-queue` lists only `Under_Review` records,
  has no paging, and records one `file` view per listed record.
- The meeting-listing contract is `GET /admin/meetings/pending-outcome` and
  `GET /admin/meetings?day=&utc_offset_minutes=` (one day per request).
  `MeetingAdmin` carries `record_id` but no candidate name.
- All five `.env.example` files already list every field of the service's
  `Settings` (checked by script). The mismatches are values, not missing keys
  (section 4.5).

Owning services: Frontend (all UI); candidate-service (list endpoint, demo
purge); identity-service, job-service, application-service, ai-matching-service
(consumed through existing contracts; env values; demo purge command); a new
non-service tool `backend/demo/` (demo seed and removal orchestration).

## Architecture

```mermaid
flowchart TB
  subgraph FE[Frontend]
    RT[routes.ts: one route table<br/>id, path, access, titleKey, parent, navId]
    NV[navConfig.ts: role -> ordered entries]
    PL[PublicLayout: language switcher, centered card]
    SH[AppShell: header, side nav / sheet, main]
    PG[Pages + shared patterns]
    AX[api.ts: axios + single-flight refresh]
    RT --> PL & SH
    NV --> SH
    SH --> PG --> AX
  end
  AX -->|/api/identity| ID[identity-service]
  AX -->|/api/candidates| CA[candidate-service]
  AX -->|/api/jobs| JO[job-service]
  AX -->|/api/applications| AP[application-service]
  AX -->|/api/ai| AI[ai-matching-service]
  DEMO[backend/demo CLI: seed / purge] -->|public REST only| ID & CA & JO & AP & AI
  DEMO -.->|runs owning service's own purge command| PURGE[(per-service demo-purge)]
```

Decisions:

- **One route table** (`lib/routes/routes.ts`) drives `App.tsx`, the guards,
  document titles, breadcrumbs, the current-entry rule and the Page_Audit check.
  Each route has `access: "public" | "any" | Role[]`, `titleKey`, optional
  `parent` (route id) and optional `navId`. A route with no `navId` inherits the
  nearest ancestor's, so child pages mark their parent entry current (R8.7).
- **Two layouts.** `PublicLayout` (landing, sign-in, register, verify, forgot,
  reset; language switcher outside the shell navigation, R5.7). `AppShell` for
  everything signed-in. `RouteGuard` (existing, kept) sits inside the shell so a
  disallowed role sees the not-authorized page with its own navigation visible
  (R5.14) and the page component, hence its queries, is never mounted (R8.12).
- **Navigation is a usability aid.** Authorization stays in the services (R8.13).
- **No direct `/api` calls outside `lib/`**: new endpoints are added to
  `lib/auth/authApi.ts`, `lib/candidates/adminApi.ts`,
  `lib/scheduling/schedulingApi.ts` next to the existing ones.

Route tree:

```tsx
<Routes>
  <Route element={<PublicLayout />}>        {/* "/", sign-in, register, verify-email, forgot-password, reset-password */}
  <Route element={<AuthGate />}>            {/* session required, else remember return location -> /sign-in */}
    <Route element={<AppShell />}>          {/* header, nav, <main id="main-content"> */}
      /account /not-authorized /home
      <Route element={<RouteGuard roles=[...] />}> ...role routes... </Route>
    </Route>
  </Route>
  <Route path="*" element={<NotFoundRoute />} />  {/* shell if signed in, else PublicLayout */}
</Routes>
```

## Components and Interfaces

### 3.1 Navigation configuration (R5, R8)

`lib/nav/navConfig.ts` is the only place that maps a Role to entries.

```ts
interface NavEntryDef {
  id: string;                    // "candidate.jobs"
  labelKey: string;              // "nav.candidate.jobs"
  to: string;                    // path constant from lib/*/paths.ts
  icon: LucideIcon;
  availability?: "candidateBrowsing" | "referrerApproved";
  badge?: "newRegistrations";
}
export const NAV_BY_ROLE: Record<Role, readonly NavEntryDef[]>;   // order = R8.2-8.4
export interface NavItem extends NavEntryDef { unavailableReasonKey?: string; badgeText?: string }
export function buildNav(role: Role, ctx: NavContext): NavItem[];
export function formatBadge(count: number | undefined): string | undefined; // R6.7
```

- `NavContext = { candidateState?: LifecycleState | null; referrerApproval?:
  ApprovalState | null; newRegistrations?: number }`. `buildNav` never removes
  or reorders entries; context only sets `unavailableReasonKey` and `badgeText`.
- Unavailable (R8.5, R8.6) is derived from facts the server already enforces:
  `candidateBrowsing` is unavailable when the own Candidate_Record exists and is
  not `Approved_Active` (job-service `job_access.py` and application-service
  `applications.py` both test `Approved_Active`), or when no record exists.
  `referrerApproved` is unavailable unless `approval_state === "Approved"`.
  While the context query is loading the entry is shown as available. The entry
  still links to its page, which already explains the state
  (`browsing-not-available` block in `CandidateJobsPage`, `ReferrerGate`).
  The reason is rendered as visible text under the label and wired with
  `aria-describedby`; the link is not `aria-disabled`.
- Context comes from `useNavContext(role)`: `useCandidateRecord()` (key
  `["candidates","me"]`, already cached by other pages), `useReferrerProfile()`,
  and, for HL_Admin, `useNewRegistrationsCount()` (section 3.5).
- Current entry: `currentNavId(pathname)` in `lib/routes/access.ts` uses
  `matchRoutes` on the route table and walks `parent` until a `navId` is found.
  Exactly one `NavLink` gets `aria-current="page"` (R5.11, R8.7). Prefix
  matching is not used (`/admin` would match everything).
- Entry ids: `candidate.{home,profile,file,cv,jobs,applications,matches,scheduling,threads}`,
  `admin.{home,new-registrations,review,candidates,scheduling,jobs,referrers,applications,search,deletion-requests}`,
  `referrer.{home,profile,jobs,threads}`. Candidate order follows R8.2 (Home, My
  profile, My file, My CV, Jobs, My applications, My matches, My one-on-one,
  Threads); Referrer follows R8.4. Candidate "My one-on-one" is `/candidate/scheduling`,
  "My matches" `/candidate/matches`, "My file" `/candidate/file`, "My CV" `/candidate/cv`.
- Admin entries: Admin home `/admin`, New registrations `/admin/new-registrations`,
  Review queue `/admin/review`, Candidates `/admin/candidates`, Scheduling
  `/admin/scheduling`, Jobs `/admin/jobs`, Referrers `/admin/referrers`,
  Applications `/admin/applications`, Candidate search and ranking
  `/admin/search`, Deletion requests `/admin/deletion-requests`. No dashboard,
  pipeline or analytics entry (R8.14).
- Candidate "Threads" has no destination today (the list is a section of the
  file page). A new `/candidate/threads` page renders the existing
  `CandidateThreadsSection` (gap G4).

### 3.2 App shell (R5)

`components/layout/`:

| File | Responsibility |
|------|----------------|
| `AppShell.tsx` | skip link first in DOM (R5.13), `<header>`, `<nav aria-label>`, `<main id="main-content" tabIndex={-1}>`; on route change sets the tab title from the route's `titleKey` (R5.12) and focuses `main` without scrolling; clears nothing else |
| `SideNav.tsx` | renders `buildNav()`; used inline on wide viewports and inside the sheet on narrow ones |
| `NavSheet.tsx` | shadcn `sheet` (Base UI dialog): menu button with text label, closes on Escape / button / entry selection, returns focus to the menu button for the first two (R5.9, R5.10) |
| `AccountMenu.tsx` | shadcn `dropdown-menu`: email (`BidiText dir=ltr`), Role label, link to `/account`, sign out (R5.2) |
| `LanguageSwitcher.tsx` | three buttons labelled "English", "العربية", "עברית" with `aria-pressed` and a check icon on the current one (R5.3). Used by `AppShell` and `PublicLayout` |
| `PublicLayout.tsx` | header with name and switcher, centered content card; `AuthCard` holds the one `<h1>` of auth screens |
| `Page.tsx` | content wrapper: `width="content"` (`max-w-5xl`) or `width="form"` (`max-w-2xl`), `gap-6`, `p-4 wide:p-6` (R9.2) |

- Wide/narrow breakpoint: R5.8 defines Narrow as ≤ 640 px, Tailwind's `sm` is
  ≥ 640 px. `index.css` adds `@theme { --breakpoint-wide: 641px }` and the shell
  uses the `wide:` variant, so 640 px is narrow. Visibility is CSS-only (no
  `matchMedia`), which keeps jsdom tests deterministic.
- Language persistence (R5.4-5.6): `i18n/index.ts` reads `localStorage["htb.language"]`
  synchronously before `init` (valid values only, else `"en"`) and writes it on
  `languageChanged`. `applyDocumentDirection` already sets `lang` and `dir`.
  `fallbackLng: "en"` already implements R10.12; `returnNull: false` and
  `returnEmptyString: false` are added so an empty value falls back too.
- `AuthNavigationBridge` additionally clears the TanStack Query cache whenever
  the session store goes from signed-in to signed-out, so one user's cached
  records never show to the next user in the same tab.

### 3.3 Shared page patterns (R9)

All in `components/layout/` and `components/patterns/`; they wrap existing
primitives and add the shadcn components listed in 3.4.

| Component | Contract |
|-----------|----------|
| `PageHeader` | `{title, description?, breadcrumbs?, actions?, documentTitle?}`; the only `<h1>` on signed-in pages; actions use `ms-auto` so they sit at the end in both directions (R9.1); sets the tab title when `documentTitle` differs from the route default (dynamic names) |
| `Breadcrumbs` | built from route `parent` chain plus optional dynamic last label; `<nav aria-label>` + `<ol>`; chevron icon uses `rtl:rotate-180` (R8.10, R10.8) |
| `Panel` | bordered `<section aria-labelledby>` with `<h2>`; one border style, no shadow |
| `DataTable<T>` | `{columns:{id, header, cell, align?}[], rows, rowKey, caption}`; shadcn `table` inside a focusable `role="region"` with `overflow-x-auto`, so the page body never scrolls horizontally (R9.3, R9.4); text uses `text-start`, so RTL mirrors by `dir` alone |
| `FilterToolbar` | `{children, onReset, resetDisabled}`; `role="search"`; every control has a visible `<label>`; reset button (R9.5). Native `<select>` stays (as in `JobFilters`) |
| `StatusBadge` | `{kind, value, testId?}`; one map, see 3.6 |
| `LoadingState`, `EmptyState`, `ErrorState` | `LoadingState`: `role="status"` + same `common.loading` text; no focus move (R9.8). `EmptyState`: `{title, description, action?}` (R9.9). `ErrorState`: `{messageKey, onRetry}`; plain message, no codes (R9.10) |
| `FormField` | label, required marker (`*` + `aria-required`), helper text, error text with `id`, wired through `aria-describedby`/`aria-invalid`; `FormError` (`role="alert"`) and `SubmitButton` (disabled + pending label while submitting, R9.11-9.13). Built on RHF `register`; Zod schema per form; on invalid submit RHF `shouldFocusError` focuses the first invalid control (R10.5) |
| `ConfirmDialog` | shadcn `alert-dialog`: `{trigger, objectName, actionLabel, onConfirm}`; confirm button labelled with the action, cancel button, Escape cancels, focus returns to trigger (R9.14-9.16, Base UI provides focus trap and restore) |
| `ToastProvider`, `useToast` | small own provider, no new dependency: list rendered in `<div role="region" aria-live="polite" aria-label>` (errors `role="alert"`), auto-dismiss ≥ 5 s, dismiss button, does not trap focus (R9.17) |

`QueryView` is intentionally not added. Existing pages keep their own request
and response handling (R11.8); only their loading/error/empty markup is
replaced by the shared components, keeping text, roles and `data-testid`.

### 3.4 shadcn components to add

`input`, `label`, `table`, `badge` (base only; styling comes from `StatusBadge`),
`alert`, `alert-dialog`, `sheet`, `dropdown-menu`, `breadcrumb`, `separator`.
They are generated into `components/ui/` on `@base-ui/react` (already installed,
style `base-nova`, `rtl: true`). After generation: remove `shadow-*`, gradient
and `animate-*` classes (R9.7); dialogs use a solid `bg-black/40` overlay;
physical `left/right/ml/mr` classes are replaced by logical ones. Not added:
`select` (native stays), `sonner` (own toast), `tabs`, `skeleton`.

### 3.5 Typeface and tokens (R9.18, R9.19)

- Typeface: **Noto Sans** (Latin), **Noto Sans Arabic**, **Noto Sans Hebrew**,
  via `@fontsource-variable/noto-sans`, `-noto-sans-arabic`, `-noto-sans-hebrew`
  (OFL-1.1, permissive). Fontsource variable packages ship per-script
  `unicode-range` subsets, so the browser downloads only the scripts a page
  uses. `--font-sans: "Noto Sans Variable", "Noto Sans Arabic Variable", "Noto
  Sans Hebrew Variable", system-ui, sans-serif`. `@fontsource-variable/geist` is
  removed. One family per script from one design system keeps weights and x-heights
  consistent when scripts mix on a line.
- Tokens: **superseded by B.5 A1** (screenshots arrived at implementation).
  Original text, kept for history: no screenshots were available (see requirements
  Assumptions), so this follows R9 text. If screenshots arrive, this section is
  reconciled before approval. White `--background`; `--muted`/`--sidebar`
  neutral grey (`oklch(0.97 0 0)`); border `oklch(0.9 0 0)`; **one accent**
  `--primary: oklch(0.42 0.12 255)` (a deep blue, ≥ 7:1 against white text);
  `--destructive` stays as the only other hue and is used for errors and
  negative states. Radius `0.5rem`. No gradients, no shadow utilities, no
  decorative animation. Focus ring `ring-3 ring-ring` with `--ring` darkened to
  ≥ 3:1 on white. The `.dark` block is left untouched and unused.
- Touch targets (R9.20): below the narrow breakpoint, a base-layer rule sets
  `min-block-size: 2.75rem` on `button`, `[role=button]`, `input`, `select`,
  `textarea` and on `a` inside `nav`, `table` and `[data-actions]`. Links inside
  running prose are exempt (WCAG 2.5.8 inline exception). R9.20 does not state
  this exception; see open point O3.

### 3.6 Status_Badge and the state map (R9.6, R10.10)

`lib/status/statusStyles.ts`:

```ts
type Tone = "neutral" | "accent" | "danger";
type Emphasis = "solid" | "soft" | "outline" | "dashed";
interface StatusStyle { tone: Tone; emphasis: Emphasis; icon: LucideIcon }
export const STATUS_STYLES: {
  lifecycle: Record<LifecycleState, StatusStyle>;   // label key candidate.states.*
  job: Record<JobStatus, StatusStyle>;               // jobs.status.*
  application: Record<ApplicationStatus, StatusStyle>; // applications.status.*
  referrer: Record<ApprovalState, StatusStyle>;      // referrer.state.*
  meeting: Record<MeetingStatus, StatusStyle>;       // scheduling.meetingStatus.*
  cv: Record<ParseStatus, StatusStyle>;              // cv.status.*
  band: Record<Band, StatusStyle>;                   // matching.bands.*
};
```

`Record<EnumUnion, StatusStyle>` makes the map total at compile time. Within one
kind no two values share the same `(tone, emphasis, icon)` triple, which is the
"differs from every other value" rule; the label text and the icon carry meaning
so colour is never the only signal. Existing components (`ApplicationStatusBadge`,
`BandBadge`, `CvStatusBadge`, `JobStatusBadge`, `ApprovalStateBadge`) stay as
thin wrappers that render `StatusBadge` with their existing `data-testid` and
`data-status`, so their tests pass unchanged (R11.8). The application map
reuses the icons already chosen in `ApplicationStatusBadge`.

### 3.7 Authentication screens and session (R1-R4)

New contract wrappers in `lib/auth/authApi.ts` (paths relative to `/identity/auth`):

| Function | Request | Success | Failures handled |
|----------|---------|---------|------------------|
| `register` | `POST /register {email,password,role}`, timeout 30 s | 201 `AccountRead` | 409 `conflict` → email error; 422 `validation_error` with `field` → that field; 403 `forbidden` (role) → form error; other/timeout → form error + retry |
| `verifyEmail` | `POST /verify-email {token}`, timeout 15 s | 200 `AccountRead` | 400 `invalid_token` → "link unusable" + resend form; network/5xx/timeout → retry with same token |
| `resendVerification` | `POST /resend-verification {email}` | 202 `{status:"accepted"}` | always show the same acknowledgement on 202; other error → retryable |
| `requestPasswordReset` | `POST /password-reset/request {email}` | 202 | network/5xx → retryable, keep email, no acknowledgement |
| `confirmPasswordReset` | `POST /password-reset/confirm {token,password}` | 204 | 400 `invalid_token` → link message + link to `/forgot-password`; 422 field `password` → rule message; other → retryable, keep token |
| `refresh` | `POST /refresh {refresh_token}` | 200 `TokenResponse` | see below |

Error codes are read with the existing `errorCode()` helper. The envelope is
`{error:{code,message,field,fields}}`.

**Screens** (pages in `pages/`, forms use RHF + Zod + `FormField`):

- `RegisterPage` `/register`: email (≤ 254, syntax), password, Role radio group
  (Candidate, Referrer only; HL_Admin is rejected by the service as well).
  Success replaces the form with a confirmation showing the address, a "resend"
  button (disabled while in flight, R1.10) and a sign-in link.
- `VerifyEmailPage` `/verify-email?token=`: a module-level `Map<token, Promise>`
  in `lib/auth/verification.ts` guarantees one request per page load even under
  React StrictMode's double effect (R2.1); the retry action deletes the entry.
  Missing or empty token renders the invalid-token view without a request (R2.4).
- `ForgotPasswordPage` `/forgot-password`, `ResetPasswordPage`
  `/reset-password?token=`: the reset form sends nothing until submitted (R3.5);
  the success view clears form state (R3.9).
- `SignInPage` (existing, aligned): adds links to register and forgot-password,
  the "session expired" notice, and for `verification_required` a resend action
  using the entered email (R2.8). Existing error keys are kept.
- Password policy: identity-service enforces `AUTH_PASSWORD_MIN_LENGTH` (default
  12), non-blank, ≤ 1024 (`passwords.py`) but does not publish it (gap G5).
  `lib/auth/passwordPolicy.ts` mirrors these three rules as constants and a
  `unmetRules(password)` function used by the Zod schema; a server 422 on
  `password` is shown with the same rule list, so a drifted constant degrades to
  the server's verdict, never to a wrong acceptance.

**Single-flight refresh** (`lib/auth/refresh.ts`, wired in `installAuthInterceptors`):

```mermaid
sequenceDiagram
  participant R1 as Request A
  participant R2 as Request B
  participant I as Interceptor
  participant ID as identity-service
  R1->>I: 401 (sent with token T1)
  R2->>I: 401 (sent with token T1)
  I->>ID: POST /auth/refresh (R1 starts the single flight)
  Note over I: R2 awaits the same promise
  ID-->>I: access T2, refresh R2'
  I->>I: setTokens(T2, R2')
  I->>R1: retry once with T2
  I->>R2: retry once with T2
```

Rules:

1. On a 401 from a non-credential request that is not marked `_retried`:
   if the token the request was sent with differs from the current stored
   access token, another request already renewed it: retry once with the current
   token, no new refresh. Else join or start `inflight = refreshOnce()`.
2. `refreshOnce` calls the bare `axios` (not `api`, so no interceptors) with the
   stored refresh token read at call time, stores the new pair (keeping the old
   refresh token when the response carries none), and clears `inflight` in
   `finally`.
3. Outcomes: no refresh token stored (`AUTH_REFRESH_TOKEN_ENABLED=false`) or
   refresh answered 400/401/403 → `endSession("expired")`: `rememberReturnLocation`,
   `clearSession`, navigate to `/sign-in` with `state.reason="expired"`, reject
   the original request (R4.4). Network error, timeout or 5xx → keep session and
   tokens, reject the original request unchanged so the page shows its retryable
   error (R4.5).
4. A retried request that returns 401 again → `endSession("expired")`, no second
   refresh (R4.2).
5. Credential endpoints (`login`, `refresh`, `logout`) stay excluded
   (`CREDENTIAL_PATHS`). The 403 handling and `PAGE_HANDLED_FORBIDDEN_CODES` are
   unchanged.
6. `sessionStore` listens to the `storage` event so a token rotated by another
   tab is adopted instead of causing a failed refresh with a revoked token.
7. Sign-out (`useSession.signOut`) already clears locally first and then
   best-effort calls `/logout`; this satisfies R4.6 unchanged.

**Return location and landing** (`lib/auth/returnLocation.ts`,
`lib/routes/access.ts`):

- `sanitizeReturnLocation(raw): string | null` accepts only a same-origin
  absolute path: starts with a single `/`, not `//` or `/\`, no scheme, ≤ 2048
  characters, and not `/sign-in`, `/register`, `/verify-email`, `/forgot-password`,
  `/reset-password`. `AuthGate` stores `pathname+search+hash` in
  `sessionStorage["htb.returnTo"]` on redirect (the existing `state.from` is kept
  as a fallback so `SignInPage.test.tsx` still passes); the interceptor stores
  `window.location` on session end.
- After sign-in: `dest = taken && canAccess(role, pathnameOf(taken)) ? taken : landingPath(role)`.
  `canAccess` runs `matchRoutes` on the route table and tests `access`.
  `landingPath`: Candidate and Referrer `/home`, HL_Admin `/admin` (R4.7-4.8).
  `/home` (`RoleHomePage`) redirects HL_Admin to `/admin`, a Candidate with no
  record to `/candidate/register` (R4.10), and otherwise shows the lifecycle or
  approval `StatusBadge` and one plain-language next step per state (new i18n
  keys `home.*`). Public `/` redirects a signed-in user to `landingPath` (R4.9).
- Public landing (`HomePage`): name, purpose sentence (existing `app.tagline`),
  sign-in and register links, language switcher; the health query and
  `backend.*` keys are removed (R4.11).

### 3.8 Admin candidate discovery (R6)

**Backend, candidate-service (additive, read-only).** New route in
`app/api/admin_review.py` (router prefix `/admin`; the Frontend reaches it as
`/api/candidates/admin/candidates`):

```
GET /admin/candidates?state=<LifecycleState>&q=<1..100 chars>&limit=<0..100, default 25>&cursor=<opaque>
200 CandidatePageAdmin { items: CandidateRecordAdmin[], next_cursor: string | null, total: int }
401 / 403 (not HL_Admin) / 422 (bad state, q empty or > 100 chars, limit out of range, bad cursor)
```

- Auth: router `Depends(admin_only)` and `CandidateService.list_candidates`
  calls `_require_admin(session)` and builds the query through
  `visible_records(...)`; both layers, per structure rules. `visible_records`
  also excludes erased records.
- Filter: `state` is the `LifecycleState` enum (single value); `q` matches
  `full_name` with `icontains(q, autoescape=True)` so `%` and `_` are literal;
  only `is_current` records are listed, so a re-registered Candidate does not
  appear twice (decision D3).
- Order: `created_at ASC, id ASC`. Cursor is base64url of `(created_at, id)`,
  same style as `file_audit.encode_cursor`; keyset comparison
  `(created_at, id) > (c, i)` makes repeated requests stable (R6.1).
- `total` counts all rows matching `state` and `q`, ignoring the cursor.
- `limit=0` returns `items=[]` and `total` only, and records no view. The badge
  uses it, so polling never writes audit rows.
- View audit (R6.11): for `limit>0`, the returned items are recorded as `file`
  views with `FileViewAuditService.record_many`, exactly as `list_review_queue`
  does, then committed.
- Schema `CandidatePageAdmin` in `app/schemas/candidate.py`; `CandidateRecordAdmin`
  is reused unchanged, so admin-only fields match R6.11.
- No migration. An index on `(lifecycle_state, created_at, id)` is not added:
  the table is small for V1 and `ILIKE '%q%'` could not use it anyway.

**Frontend.**

- `lib/candidates/adminApi.ts` adds `fetchCandidatePage({state,q,limit,cursor})`
  and `fetchRegisteredCount()` (`state=Registered&limit=0`, returns `total`).
- `lib/candidates/useCandidateDirectory.ts`: `useCandidatePage(filters)`
  (`useInfiniteQuery`, key `["candidates","admin","list",{state,q}]`) and
  `useNewRegistrationsCount()` (key `["candidates","admin","count","Registered"]`,
  `refetchInterval: 60_000`, refetch on window focus, `enabled` only for HL_Admin).
- `AdminNewRegistrationsPage` `/admin/new-registrations`: `DataTable` (name,
  location, years, registered date via `useFormatDateTime`, "Move to review"),
  empty values show `common.notProvided`. Row action calls the existing
  `moveToReview(recordId)` through a per-row `useMutation` (the existing
  `useMoveToReview(recordId)` binds one id per hook call, so it is not used in a
  list). Per-row pending set disables the button (R6.4). On success: remove the
  row from the cached pages, `setQueryData` count − 1 then invalidate, invalidate
  the review queue key, toast "{name} moved to review" with a link to
  `/admin/review` (R6.5). On 409 `transition_not_permitted` the envelope carries
  `current_status`; show a `StatusBadge` for it in the toast area and refetch
  (R6.6); any other failure keeps the row and shows a retryable error (R6.12).
- `AdminCandidatesPage` `/admin/candidates`: `FilterToolbar` with a search input
  and a state `<select>` ("All" + six states), values held in URL search params
  (`?q=&state=`) so back/forward and links work; typing is debounced 300 ms;
  `StatusBadge` per row; links to `adminCandidatePath` and
  `adminCandidateFilePath`; "Load more" fetches the next 25; page action links to
  `/admin/search`. The empty-result state offers "Clear filters" (R6.14).
- `AdminReviewQueuePage` adds a status column using the same `StatusBadge` and
  `DataTable` (R6.10); its request is unchanged.
- Shared labels: `candidate.states.*` is reused everywhere.

### 3.9 Scheduling overview (R7)

`AdminSchedulingPage` `/admin/scheduling` uses only existing contracts
(`schedulingApi.fetchPendingOutcome`, `schedulingApi.fetchMeetingsOnDay`):

- Section "Awaiting write-up": `GET /admin/meetings/pending-outcome`. The
  service query is exactly R7.3's definition (Confirmed, started, no outcome),
  oldest first.
- Section "Upcoming and recent": `useQueries` over a window of days starting
  today, each `GET /admin/meetings?day=YYYY-MM-DD&utc_offset_minutes=<viewer offset>`
  (`utcOffsetMinutes()` already exists in `lib/scheduling/time.ts`). The window
  starts at 7 days with a "Show 7 more days" button. Meetings already in the
  first section are removed by id, the rest sorted by `start` ascending.
- Candidate name: `MeetingAdmin` has only `record_id` (gap G2). Names are
  resolved with the existing `GET /admin/candidates/{record_id}` through the
  cached `useCandidateRecordAdmin(recordId)`, one request per distinct record
  (`staleTime` 5 min). Each is recorded by candidate-service as a `file` view,
  consistent with the review-queue rule. While a name loads the cell shows a
  placeholder; if the lookup fails the cell shows the "Candidate record" link
  text only and the row stays usable (R7.8, no behaviour added).
- Row: name (link to `adminCandidatePath(recordId)`), start formatted with
  `formatInstant` in the viewer's zone, `StatusBadge kind="meeting"`, format
  label. Selecting a row opens `adminCandidatePath(recordId)` with hash
  `#scheduling`; `AdminSchedulingPanel` gets `id="scheduling"` and the shell
  scrolls to a hash target on navigation (react-router declarative mode does not).
- States: any pending query → `LoadingState`; any failed query → one
  `ErrorState` whose retry refetches the failed queries and hides stale rows
  (R7.7); no meetings in both sections → `EmptyState` (R7.5).
- Forbidden for non-admins: already enforced by `admin_only` in
  `admin_scheduling.py`; R7.9 is covered by an existing-contract test (Testing Strategy).

### 3.10 Matching navigation (R11.9-11.11)

No request or data change. Candidate "My matches" → `/candidate/matches`.
Admin "Candidate search and ranking" → `/admin/search`; `AdminCandidatesPage`
links to the same page; `AdminJobsPage` rows and `AdminJobDetailPage` get a
"Ranking" link to `adminJobRankingPath(jobId)` (today only
`CandidateMatchesPanel` links to it).

### 3.11 Admin home, account page, record page links (R8.8, R8.9, R8.11)

- `AdminPage` loses its six links. It shows `PageHeader` and a plain-text
  "Waiting for you" panel with three counts from audit-free existing calls:
  new registrations (`limit=0` total), pending referrer approvals
  (`/identity/admin/referrers/queue` length), meetings awaiting write-up
  (`pending-outcome` length). Counts are text, not links. The review queue is not
  called (it would write one view per queued record). Spec 11 replaces this page.
- `AccountPage` loses its role links and keeps email, Role and sign-out.
- `AdminCandidateRecordPage` adds links to the file page, to `#scheduling`, and
  to `adminCandidateFilePath(id)#threads` (the candidate thread panel lives on
  the file page; `AdminCandidateThreadsPanel` section gets `id="threads"`).
- `AdminReferrerAccountPage` already lists that Referrer's threads through
  `ReferrerThreadsSection`; the audit only adds breadcrumbs.

## Data Models

### 4.1 Frontend types

```ts
type AccessRule = "public" | "any" | readonly Role[];
interface AppRoute { id: string; path: string; access: AccessRule; titleKey: string;
                     parent?: string; navId?: string; element: ComponentType }
interface CandidatePageAdmin { items: CandidateRecordAdmin[]; next_cursor: string | null; total: number }
interface RegisterInput { email: string; password: string; role: "Candidate" | "Referrer" }
```

`CandidateRecordAdmin` already exists in `lib/candidates/adminApi.ts`.

### 4.2 Browser storage

| Key | Store | Content |
|-----|-------|---------|
| `htb.accessToken`, `htb.refreshToken` | localStorage | existing |
| `htb.language` | localStorage | `en` \| `ar` \| `he` |
| `htb.returnTo` | sessionStorage | sanitized path + search + hash, removed when used |

### 4.3 i18n additions

New top-level scopes, each in `en.json`, `ar.json`, `he.json`: `nav` (entries,
unavailable reasons), `shell` (skip link, menu, account menu), `auth`
(register, verify, forgot, reset, expired), `home`, `states` (empty/error
copy), `registrations`, `directory`, `schedulingOverview`, `notFound`.
`language.en/ar/he` become "English", "العربية", "עברית"; `common` gains
`notProvided`, `retry`, `cancel`, `confirm`, `dismiss`, `loadMore`, `reset`.

### 4.4 Candidate-service

No table, column or migration. One new response schema (`CandidatePageAdmin`)
and one service method. Data ownership is unchanged: the Frontend never reads
another service's tables, and the list returns only candidate-service data.

### 4.5 Local demo configuration (R12.1-12.3, R12.11)

Ports: identity 8001, candidate 8002, job 8003, application 8004, ai-matching
8005, Frontend 5173 (from `backend/README.md` and `vite.config.ts`).

Reconciliation of `.env.example` (only changed values listed; keys are already
complete for all five services):

| Service | Key | Now | Demo value | Why |
|---------|-----|-----|-----------|-----|
| identity | `TOKEN_NOTIFIER` | `logging` | `email` | `logging` does not send the link through Email_Capability; `email` sends it, and `EMAIL_LOCAL_SINK_MODE=console` writes the whole message, link included, to the identity-service log (R12.11, R12.15) |
| identity | `SEED_ADMIN_EMAIL`, `SEED_ADMIN_PASSWORD` | `admin@example.com`, placeholder | `demo.admin@example.org`, the documented local demo password | `seed-admin` is the only way to create the first HL_Admin (existing owning-service command) |
| job | `REFERRAL_COUNT_SOURCE_KIND` | `unavailable` | `http` | R12.2; uses `APPLICATION_SERVICE_BASE_URL` and `APPLICATION_INTERNAL_API_KEY` already listed |
| ai-matching | `JOB_SOURCE_KIND` | `fixture` | `http` | R12.2; uses `JOB_SERVICE_BASE_URL`, `JOB_SERVICE_INTERNAL_API_KEY` |
| ai-matching | `NOTES_SOURCE_KIND` | `none` | `http` | R12.2; uses `INTERNAL_AI_NOTES_TOKEN` |
| application, candidate | none | | | already consistent |

Shared keys that must be equal were checked: `IDENTITY_INTERNAL_API_KEY` (identity,
candidate, job, application), `JOB_INTERNAL_API_KEY` = ai `JOB_SERVICE_INTERNAL_API_KEY`
= application `JOB_INTERNAL_API_KEY`, `APPLICATION_INTERNAL_API_KEY` (job,
application), candidate `INTERNAL_SERVICE_KEY` = ai `INTERNAL_SERVICE_KEY` =
application `CANDIDATE_INTERNAL_KEY`, candidate `INTERNAL_AI_NOTES_TOKEN` = ai
`INTERNAL_AI_NOTES_TOKEN`. A new check keeps them equal (Testing Strategy).
Comments in each file state the other value (`fixture`, `none`, `unavailable`)
as the standalone alternative. `frontend/.env.example` is already complete
(`VITE_API_ORIGIN`, `VITE_THREAD_POLL_INTERVAL_SECONDS`).

### 4.6 Demo tool `backend/demo/`

A uv project (`hasoub-demo`), not a service and not `backend/shared/`: it holds
no domain logic and imports no service code (same black-box rule as
`backend/tests/e2e`). `.kiro/steering/structure.md` needs one line to list it
(open point O5). Dependencies: `httpx` (BSD-3), `python-docx` (MIT, already used
by ai-matching-service; builds the sample CV in memory). Commands, from
`backend/demo/`: `uv run python -m demo seed`, `uv run python -m demo purge`.

**Guard (R12.10).** No service exposes its `APP_ENV` over HTTP (gap G8), so the
tool reads `APP_ENV` for each targeted service from the process environment,
else `backend/services/<svc>/.env`; every value must be exactly `dev`.
Additionally every service base URL must resolve to a loopback host. Failure
prints the setting and required value, exits 2, and performs no request.

**Preflight (R12.9).** Before any write: for each of the five services,
`GET /health/ready` (fails → "service X is not reachable: start it") and one
authenticated read that needs migrated tables (identity login of the demo admin,
candidate `/admin/review-queue`, job `/admin/jobs`, application
`/admin/applications`, ai `/admin/candidates/{any uuid}/matches` expecting 200/404
and not 500). A 500 means "not migrated: run `uv run alembic upgrade head` in
<service>". Steps are `ensure_*`: look up first, create only if absent, so a
failed run leaves records a later run completes (R12.14).

**Seed order and contracts used (all public):**

| Step | Service | Contract |
|------|---------|----------|
| accounts (Candidate × 6, Referrer × 2) | identity | admin sign-in, `POST /accounts` (created Active, no email verification); exists → sign-in works → skip |
| referrer profiles; approve one | identity | `POST /referrers/me/profile` as the Referrer; `POST /admin/referrers/{id}/approve` |
| candidate records | candidate | `POST /candidates` as each Candidate |
| states | candidate | `POST /admin/candidates/{id}/review`; propose slots `POST /admin/candidates/{id}/scheduling-requests`; Candidate `POST /candidates/me/scheduling-requests/{id}/select` → One_on_One_Scheduled; `POST /admin/candidates/{id}/approve`; `POST /admin/candidates/{id}/decline` |
| CV | candidate (+ ai-matching) | `POST /candidates/me/cv` (generated DOCX), poll `GET /candidates/me/cv` until Parsed (60 s), `POST /candidates/me/cv/versions/{id}/confirm` |
| jobs | job | admin `POST /admin/jobs` (HL job), approved Referrer `POST /referrer/jobs` (referral job) |
| applications | application | Candidate `POST /candidate/applications` (Interested), then `POST /candidate/applications/{id}/status` to Submitted for a second job |
| thread | candidate | admin `POST /admin/candidates/{id}/threads`, Candidate `POST /candidates/me/threads/{id}/messages` |
| matches | ai-matching | poll Candidate `GET /matches/me`; if empty after 60 s call admin `POST /jobs/{id}/ranking/recompute` once, then poll again |

Dataset (R12.5-12.7): accounts use `demo.<role>.<n>@example.org`; names are
fictional, two in Arabic script and two in Hebrew script; one candidate per
state `Registered`, `Under_Review`, `One_on_One_Scheduled`, `Approved_Active`,
`Declined` plus one more `Registered` (so the badge shows 2). All demo accounts
share one documented local password from `backend/demo/.env.example`
(`DEMO_PASSWORD`, ≥ 12 characters, labelled local-only); the guard makes it
unusable outside `dev`. `Placed` is not seeded (R12.5 does not require it).

**Removal (R12.13) and gap G7.** No service has a public contract that deletes
accounts, jobs, applications or threads (candidate erasure leaves an inert
shell and a tombstone by design). Each service therefore gets one operator
command in its own `app/cli.py` (identity already has one): `demo-purge
--account-ids <csv>` (identity matches `email LIKE 'demo.%@example.org'`
instead), refusing unless its own `APP_ENV` is `dev`, deleting in one transaction
only rows owned by the given account ids, in foreign-key order. The tool collects
the demo account ids through identity's admin `GET /accounts`, then runs the
commands in dependency order (application, job, ai-matching, candidate,
identity) with `uv run` in each service directory, as the e2e harness does. This
keeps R12.8: each service deletes only its own tables. Risk: a table added by a
later spec is missed. Mitigation: a per-service test lists the metadata tables
and fails if one is neither handled nor listed as ignorable.

**Mail sink (R12.11, R12.15).** Default is the console sink (log of
identity-service). An optional `mailpit` service (MIT image, compose profile
`mail`, SMTP 1025, UI 8025) is added to `docker-compose.yml`, used with
`EMAIL_LOCAL_SINK_MODE=smtp`; the README documents both.

**Docs.** README section "Run the full local demo" (ordered steps from R12.3),
`docs/demo/demo-script.md` (credentials table, one flow per Role, R12.12) and
`docs/demo/manual-checklist.md` (numbered steps, expected result, pass/fail,
tester, date, language coverage; R13.9-13.10).

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system-essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

Only pure logic and the list contract are expressed as properties. Layout,
copy, focus and wiring criteria are covered by example tests (Testing Strategy).
Reflection: the per-role entry list, the unavailable derivation and the
"no entry of another role" rule are one property over `buildNav`; the access
decision and the post-sign-in destination are kept apart because they test
different functions.

### Property 1: Navigation entries depend on Role only

*For any* Role and *for any* `NavContext` (any candidate state or none, any
referrer approval or none, any count including undefined), `buildNav` returns
exactly the ordered entry ids defined for that Role in R8.2-8.4, contains no
entry defined for another Role, and the context changes only
`unavailableReasonKey` and `badgeText`. `candidateBrowsing` entries are
unavailable iff the candidate state is not `Approved_Active`; `referrerApproved`
entries are unavailable iff the approval is not `Approved`.

**Validates: Requirements 8.1, 8.2, 8.3, 8.4, 8.5, 8.6, 13.1**

### Property 2: Badge text

*For any* non-negative integer `n`, `formatBadge(n)` is `undefined` for 0, the
decimal string for 1 to 99, and `"99+"` for `n > 99`; `formatBadge(undefined)` is
`undefined`.

**Validates: Requirements 6.7**

### Property 3: Route access matches the route table

*For any* Role and *for any* route in the route table with arbitrary parameter
values, query string and hash, `canAccess(role, path)` is true iff the route's
`access` is `"any"` or includes the Role; `"public"` routes are not signed-in
routes.

**Validates: Requirements 5.14, 8.12**

### Property 4: Return location is safe and permitted

*For any* string `raw`, `sanitizeReturnLocation(raw)` is `null` or a path with a
single leading `/`, no scheme, no `//` or `/\` prefix, at most 2048 characters
and not an auth screen. *For any* Role and any stored location, the
post-sign-in destination is the stored location only when `canAccess` allows it,
otherwise `landingPath(role)`.

**Validates: Requirements 4.7, 4.8**

### Property 5: Single-flight session renewal

*For any* number `N` (1 to 20) of concurrent requests that receive 401 for the
same expired token, and *for any* arrival order relative to the renewal, exactly
one renewal request is sent, and every request is sent at most twice
(initial and one retry) and receives the retried result when renewal succeeds.

**Validates: Requirements 4.1, 4.2, 4.3, 13.3**

### Property 6: Credential form validation

*For any* string as email or password, the register, reset and sign-in
schemas accept it iff it satisfies the stated rules (email syntax and ≤ 254
characters; password not blank, ≥ the policy length, ≤ 1024), and for a rejected
password `unmetRules` lists exactly the rules it breaks.

**Validates: Requirements 1.4, 1.5, 3.3, 3.7**

### Property 7: Candidate list is the ordered, complete, stable match set

*For any* set of Candidate_Records (any states, names containing `%`, `_` and
mixed case, tied `created_at`), *for any* optional state, optional search text
and page size 1 to 100: the concatenation of pages obtained by following
`next_cursor` equals the unpaged result; it contains exactly the current,
non-erased records whose state equals the filter and whose name contains the
text case-insensitively; it is ordered by `(created_at, id)` with no
duplicates; `total` equals its length; and a repeated request returns the same
sequence.

**Validates: Requirements 6.1, 13.7**

### Property 8: Meeting sections partition the input

*For any* pending-outcome list and *for any* list of meetings from the day
queries (possibly overlapping by id), `mergeMeetingSections` returns an
awaiting section equal to the pending list in its given order, and an other
section that contains no id from the first, is sorted by `start` ascending, and
together they contain every input meeting id exactly once.

**Validates: Requirements 7.3**

### Property 9: Demo guard refuses any non-dev environment

*For any* `APP_ENV` value other than `dev` for any targeted service, the demo
`seed` and `purge` commands refuse, name the setting and the required value,
exit non-zero, and make zero requests.

**Validates: Requirements 12.10**

## Error Handling

Frontend, shared rule: user messages come from i18n keys; codes are mapped,
never shown (R9.10). `errorCode()` reads `{error:{code}}`.

| Situation | Behaviour |
|-----------|-----------|
| 401, refresh possible | single-flight renewal, retry once (3.7) |
| 401, refresh rejected or absent | `endSession("expired")`: remember location, clear tokens and query cache, `/sign-in` with notice |
| Refresh unreachable / 5xx / timeout | session kept, original request rejected, page shows `ErrorState` with retry (R4.5) |
| 403 with `browsing_not_available`, `referrer_not_approved`, `apply_not_available` | unchanged: the page explains (existing `PAGE_HANDLED_FORBIDDEN_CODES`) |
| Any other 403 | navigate to `/not-authorized` inside the shell (existing behaviour) |
| 422 from register/reset | `fields`/`field` mapped to the control with an i18n rule message |
| 409 `conflict` on register | email field error, password cleared (R1.6) |
| 400 `invalid_token` on verify/reset | "link cannot be used" view (R2.3, R3.10) |
| 409 `transition_not_permitted` on Move to review | uses `current_status` from the envelope for the badge; refetch (R6.6) |
| List/meeting request fails | `ErrorState` + retry, stale rows hidden (R6.13, R7.7) |
| candidate-service cannot reach identity-service | the existing `dependency_unavailable` 503 on the list route; shown as the retryable generic error |
| Meeting name lookup fails | row stays, link text only |
| Browser storage unavailable | existing in-memory fallback in `sessionStore`; language and return location fall back to defaults |

Cross-service failure behaviour of the new endpoint: it needs identity-service
only to resolve the caller (`get_current_session`: 401 invalid token, 503 when
identity-service is unavailable). It calls no other service.

Demo tool exit codes: 0 done; 1 a step failed (prints service, step and the
fix, leaves earlier records, safe to re-run); 2 guard or preflight refused
before any write. `purge` runs each service's command in one transaction and
stops at the first failure; re-running is safe because a purge with nothing left
is a no-op.

## Testing Strategy

PBT applies to the pure functions and the list contract (Properties 1-9). It
does not apply to layout, styling, focus or wiring, to the demo's multi-service
flow, or to configuration; those use example, component and one end-to-end
test. Libraries: **fast-check** (MIT) for the Frontend, **Hypothesis** (already
a dev dependency of candidate-service) for the backend and the demo tool. Every
property test runs at least 100 iterations and carries the tag comment
`Feature: ui-integration-and-demo-readiness, Property N: <text>`. Each property
is one test.

**Frontend (Vitest + Testing Library)**

- Properties 1-6, 8 as above, in `lib/nav`, `lib/routes`, `lib/auth`, `lib/scheduling`.
- Auth screens: at least one success and one failure test per path of R1-R3
  (register: success, invalid email, weak password, 409, network error, resend
  once; verify: success, invalid, empty token, unreachable + retry, StrictMode
  single request; forgot and reset: all of R3.2-3.12). Satisfies R13.2.
- Session: concurrent 401s (Property 5), rejected renewal clears tokens and
  shows sign-in (R13.4), unavailable renewal keeps the session, sign-out when
  logout fails.
- Shell: skip link first and moves focus; landmarks; one `aria-current`;
  narrow sheet open/close/Escape/focus return; account menu; language switch
  sets `dir` and `lang` for `en`, `ar`, `he` and persists (R13.6); not-authorized
  inside the shell with no page request; not-found.
- Patterns: `DataTable` mirrored under `dir="rtl"`; `ConfirmDialog` focus and
  Escape; double submit sends one request; toast ≥ 5 s with fake timers.
- Status map: iterate each enum; totality, distinct triples, labels resolve in
  all three languages and are not the key.
- i18n: existing parity test kept; new source scan fails on any key literal that
  starts with a known scope and does not resolve (dynamic ``t(`scope.${x}`)``
  keys require at least one key under the prefix); missing-key fallback shows
  English; code-point coverage test for the three font families (R9.18).
- Contrast: compute WCAG ratios for the token pairs used by text, badges and
  focus ring from `index.css` (R10.2, R10.3).
- Static: `<h1` appears only in `PageHeader`, `AuthCard`, `NotFoundPage`
  (R10.7); every `import.meta.env.VITE_*` name is in `frontend/.env.example`.
- **Page_Audit check** (R13.8): parses the table between the
  `page-audit:start/end` markers in Appendix A and compares it with
  `routes.ts`. It fails and names the route for: a route with no row, a row with
  no route, a row whose "Reached via" is not `nav:<id>` of an existing
  `navConfig` entry, `parent:<route>` of an existing route, or one of the allowed
  tokens `public`, `menu:account`, `redirect`.
- Existing tests: unchanged except those whose behaviour R4.11 and R4.2 change
  (`HomePage.test.tsx`, see O6). `api.test.ts` 401 cases stay valid because the
  test sessions have no refresh token.

**candidate-service**

- `tests/api/test_admin_candidate_list.py` (examples): state filter, name
  search incl. `%`/`_`, paging with cursor, stable order across repeated calls,
  invalid state/limit/cursor 422, `limit=0` returns total only, 401, 403 for
  Candidate and Referrer sessions, erased and non-current records excluded.
- Audit: items of a page produce `file` view rows; `limit=0` produces none.
- Property 7 in `tests/integration/` (skipped without `DATABASE_URL`).
- `tests/contracts/`: response fields equal `CandidateRecordAdmin` plus
  `next_cursor` and `total`; the Frontend `CandidatePageAdmin` fixture matches.
- R7.9: a test that `GET /admin/meetings` and `/admin/meetings/pending-outcome`
  return 403 for Candidate and Referrer (added only if not already present).

**Configuration and demo**

- Per service `tests/test_env_example.py`: `.env.example` keys equal the
  `Settings` fields (turns today's manual check into a regression guard).
- `backend/tests/config/test_shared_keys.py` (stdlib): the shared-key equalities
  listed in 4.5 hold across the five `.env.example` files, and demo values of
  `*_SOURCE_KIND` are `http`.
- `backend/demo/tests/`: Property 9; preflight messages; every `ensure_*`
  step called twice against `httpx.MockTransport` issues no create on the second
  call; no secret-looking string in demo files.
- Integration (R12.4-12.14): the e2e harness in
  `backend/tests/e2e/threads/conftest.py` is generalized to
  `backend/tests/e2e/harness.py` and extended to start all five services; the
  threads e2e imports it. New `backend/tests/e2e/demo/`: run `seed` twice (same
  record counts, no duplicates), assert the dataset through public APIs
  (states, jobs, applications, thread, matches), create one non-demo account,
  run `purge`, assert demo accounts and records are gone and the non-demo
  account untouched.
- Per-service purge tests: rows for given account ids are removed, other rows
  remain, refuses when `APP_ENV` is not `dev`, metadata-table completeness test.

**Manual**: `docs/demo/manual-checklist.md` on a clean checkout (R13.9, R13.10).

Checks for completion (R13.11, R13.12): Frontend `npm run lint`, `format:check`,
`typecheck`, `test`, `build`; `ruff check`, `ruff format --check`, `mypy .`,
`pytest` in candidate-service, identity-service, job-service,
application-service, ai-matching-service (each gets a CLI command and an env
test) and `backend/demo`.

## Requirements Traceability

| Requirement | Design |
|-------------|--------|
| R1 registration | 3.7 (`register`, `RegisterPage`), P6, Error Handling |
| R2 verification | 3.7 (`verifyEmail`, `VerifyEmailPage`, sign-in resend), P6 |
| R3 password reset | 3.7 (`ForgotPasswordPage`, `ResetPasswordPage`), P6 |
| R4 session and landing | 3.7 (single flight, return location, landing, public landing), 3.2 (cache clear), P4, P5 |
| R5 app shell | 3.2, 3.1 (current entry), Architecture route tree, P3 |
| R6 new candidates | 3.8, 3.5 (badge), P2, P7 |
| R7 scheduling overview | 3.9, P8, gaps G2, G3 |
| R8 navigation | 3.1, 3.10, 3.11, Appendix A, P1, P3 |
| R9 UI system | 3.3, 3.4, 3.5, 3.6 |
| R10 accessibility and RTL | 3.2 (breakpoint, switcher, i18n fallback), 3.3, 3.5, Testing Strategy |
| R11 page audit | Appendix A, 3.10, Testing Strategy (audit check) |
| R12 local demo | 4.5, 4.6, Testing Strategy, P9 |
| R13 verification | Testing Strategy |

---

## Appendix A: Page_Audit (R11)

All 37 existing routes are classified; none is `keep as-is`, because every
page renders its own `<main>` and `<h1>` (nested landmarks inside the shell,
R10.7). "Layout alignment" always means: replace the page's `<main
className="min-h-screen ...">` and `<h1>` with `Page` + `PageHeader` (and
breadcrumbs for child pages); replace inline loading/error/empty markup with
`LoadingState`/`ErrorState`/`EmptyState` keeping text, roles and `data-testid`;
replace local badges with `StatusBadge` wrappers; no request or response change
(R11.8). "Reached via": `nav:<id>`, `parent:<route>`, `public`, `menu:account`
or `redirect`.

<!-- page-audit:start -->
| Route | Roles | Audit_Class | Reached via | Work needed |
|-------|-------|-------------|-------------|-------------|
| `/` | public | layout alignment required | public | Purpose sentence and sign-in/register links; remove health query; redirect signed-in users to landing (R4.9, R4.11); rewrite its test (O6) |
| `/sign-in` | public | layout alignment required | public | `PublicLayout`; links to register and forgot-password; expired notice; resend for unverified; return location |
| `/register` | public | missing page | public | R1 |
| `/verify-email` | public | missing page | public | R2 (email link) |
| `/forgot-password` | public | missing page | public | R3.1 |
| `/reset-password` | public | missing page | public | R3.5-3.12 (email link) |
| `/auth/google/callback` | public | missing page | public | google-sign-in 5.3: Google sends the browser back here |
| `/auth/google/role` | public | missing page | public | google-sign-in 5.3: Role choice after a first Google sign-in |
| `/jobs/:jobId` | public | missing page | public | public-job-board 2: one open job for Visitors, with register and sign-in |
| `/job-alerts/stop` | public | missing page | public | job-alerts 4.2: the Stop_Link from a Job_Alert email; one POST on load, the confirmation or the neutral message |
| `*` | public, any | missing page | public | Not-found page (R5.15) |
| `/account` | any | layout alignment required | menu:account | Remove role links (R8.11); email via `BidiText` |
| `/not-authorized` | any | layout alignment required | redirect | Render inside the shell with the user's nav |
| `/home` | Candidate, Referrer | missing page | nav:candidate.home | Role landing (3.7, gap G4); also `nav:referrer.home` |
| `/candidate/register` | Candidate | layout alignment required | redirect | Registration form in `Page width=form`; reached by redirect from `/home` and `/candidate/profile` |
| `/candidate/profile` | Candidate | layout alignment required | nav:candidate.profile | Lifecycle `StatusBadge` (keep `data-testid="lifecycle-state"`) |
| `/candidate/cv` | Candidate | layout alignment required | nav:candidate.cv | `CvStatusBadge` wrapper |
| `/candidate/scheduling` | Candidate | layout alignment required | nav:candidate.scheduling | `StatusBadge` for meeting status |
| `/candidate/file` | Candidate | layout alignment required | nav:candidate.file | Panels for sections |
| `/candidate/threads` | Candidate | missing page | nav:candidate.threads | Render `CandidateThreadsSection` (gap G4) |
| `/candidate/threads/:threadId` | Candidate | layout alignment required | parent:/candidate/threads | Breadcrumbs; back link target becomes the thread list |
| `/candidate/matches` | Candidate | navigation integration required | nav:candidate.matches | Add entry; layout alignment; no request change |
| `/candidate/skills` | Candidate | new page | nav:candidate.skills | skill-gap-insights 5.3: `CandidateSkillInsightsPage` |
| `/candidate/jobs` | Candidate | layout alignment required | nav:candidate.jobs | Unavailable-state entry (R8.6); `FilterToolbar`; keep `browsing-not-available` block |
| `/candidate/jobs/:jobId` | Candidate | layout alignment required | parent:/candidate/jobs | Breadcrumbs |
| `/candidate/applications` | Candidate | layout alignment required | nav:candidate.applications | Unavailable-state entry (R8.6); `DataTable` only if markup-only |
| `/referrer/profile` | Referrer | layout alignment required | nav:referrer.profile | `ApprovalStateBadge` wrapper |
| `/referrer/jobs` | Referrer | layout alignment required | nav:referrer.jobs | Unavailable-state entry (R8.5); `ReferrerGate` drops its `<main>` |
| `/referrer/jobs/new` | Referrer | layout alignment required | parent:/referrer/jobs | Breadcrumbs; form pattern |
| `/referrer/jobs/:jobId/edit` | Referrer | layout alignment required | parent:/referrer/jobs | Breadcrumbs; form pattern |
| `/referrer/threads` | Referrer | layout alignment required | nav:referrer.threads | `Page` + `PageHeader` |
| `/referrer/threads/:threadId` | Referrer | layout alignment required | parent:/referrer/threads | Breadcrumbs |
| `/admin` | HL_Admin | layout alignment required | nav:admin.home | Replace links with count panel (3.11, R8.11) |
| `/admin/new-registrations` | HL_Admin | missing page | nav:admin.new-registrations | R6.3-6.9, 6.12-6.13 |
| `/admin/review` | HL_Admin | layout alignment required | nav:admin.review | `DataTable`, status column (R6.10); request unchanged |
| `/admin/candidates` | HL_Admin | missing page | nav:admin.candidates | R6.8, 6.13, 6.14; link to `/admin/search` |
| `/admin/scheduling` | HL_Admin | missing page | nav:admin.scheduling | R7 |
| `/admin/candidates/:recordId` | HL_Admin | navigation integration required | parent:/admin/candidates | Links to file, `#scheduling`, `#threads` (R8.8); breadcrumbs; `StatusBadge` |
| `/admin/candidates/:recordId/file` | HL_Admin | layout alignment required | parent:/admin/candidates/:recordId | Breadcrumbs; `id="threads"` on the thread panel |
| `/admin/candidates/:recordId/threads/:threadId` | HL_Admin | layout alignment required | parent:/admin/candidates/:recordId/file | Breadcrumbs |
| `/admin/referrers` | HL_Admin | layout alignment required | nav:admin.referrers | `ApprovalStateBadge` wrapper, `DataTable` if markup-only |
| `/admin/referrers/:accountId` | HL_Admin | layout alignment required | parent:/admin/referrers | Breadcrumbs (thread list already present, R8.9) |
| `/admin/referrer-threads/:threadId` | HL_Admin | layout alignment required | parent:/admin/referrers/:accountId | Breadcrumbs |
| `/admin/deletion-requests` | HL_Admin | layout alignment required | nav:admin.deletion-requests | `Page` + `PageHeader` |
| `/admin/search` | HL_Admin | navigation integration required | nav:admin.search | Add entry and link from `/admin/candidates`; no request change (R11.10-11.11) |
| `/admin/skills` | HL_Admin | new page | nav:admin.skills | skill-gap-insights 5.4: `AdminSkillInsightsPage` |
| `/admin/jobs` | HL_Admin | layout alignment required | nav:admin.jobs | `JobStatusBadge` wrapper; per-row "Ranking" link |
| `/admin/pipeline` | HL_Admin | new page | nav:admin.pipeline | admin-dashboard-and-analytics 4: `AdminPipelinePage` |
| `/admin/jobs/overview` | HL_Admin | new page | nav:admin.jobs-overview | admin-dashboard-and-analytics 5: `AdminJobsOverviewPage` |
| `/admin/analytics` | HL_Admin | new page | nav:admin.analytics | admin-dashboard-and-analytics 6: `AdminAnalyticsPage` |
| `/admin/external-jobs` | HL_Admin | new page | nav:admin.external-jobs | external-job-feed 18.1: `AdminExternalCompaniesPage` |
| `/admin/external-jobs/companies/new` | HL_Admin | new page | parent:/admin/external-jobs | external-job-feed 18.2: `AdminExternalSourceFormPage` (create) |
| `/admin/external-jobs/companies/:companyId` | HL_Admin | new page | parent:/admin/external-jobs | external-job-feed 18.2: `AdminExternalSourceFormPage` (edit, sources, approval) |
| `/admin/external-jobs/runs` | HL_Admin | new page | parent:/admin/external-jobs | external-job-feed 18.3: `AdminExternalIngestionRunsPage` |
| `/admin/external-jobs/review` | HL_Admin | new page | parent:/admin/external-jobs | external-job-feed 19.1: `AdminExternalReviewQueuePage` |
| `/admin/external-jobs/review/:reviewItemId` | HL_Admin | new page | parent:/admin/external-jobs/review | external-job-feed 19.2: `AdminExternalReviewDetailPage` |
| `/admin/jobs/new` | HL_Admin | layout alignment required | parent:/admin/jobs | Breadcrumbs; form pattern |
| `/admin/jobs/:jobId` | HL_Admin | layout alignment required | parent:/admin/jobs | Breadcrumbs; "Ranking" link |
| `/admin/jobs/:jobId/edit` | HL_Admin | layout alignment required | parent:/admin/jobs/:jobId | Breadcrumbs; form pattern |
| `/admin/jobs/:jobId/ranking` | HL_Admin | navigation integration required | parent:/admin/jobs/:jobId | Linked from `/admin/jobs` rows and job detail (R11.10); breadcrumbs; no request change |
| `/admin/applications` | HL_Admin | layout alignment required | nav:admin.applications | `ApplicationStatusBadge` wrapper |
| `/admin/applications/:applicationId` | HL_Admin | layout alignment required | parent:/admin/applications | Breadcrumbs |
| `/candidate/referral-requests` | Candidate | new page | nav:candidate.referrals | referral-requests 12.3: `CandidateReferralRequestsPage` |
| `/candidate/referral-requests/:requestId` | Candidate | new page | parent:/candidate/referral-requests | referral-requests 12.3: `CandidateReferralRequestDetailPage` |
| `/referrer/referral-requests` | Referrer | new page | nav:referrer.referrals | referral-requests 14.2: `ReferrerReferralRequestsPage` |
| `/referrer/referral-requests/:requestId` | Referrer | new page | parent:/referrer/referral-requests | referral-requests 14.2: `ReferrerReferralRequestDetailPage` |
| `/admin/referral-requests` | HL_Admin | new page | nav:admin.referrals | referral-requests 13.2: `AdminReferralRequestsPage` |
| `/admin/referral-requests/:requestId` | HL_Admin | new page | parent:/admin/referral-requests | referral-requests 13.2: `AdminReferralRequestDetailPage` |
<!-- page-audit:end -->

Counts: 37 existing routes plus 10 new routes (`/register`, `/verify-email`,
`/forgot-password`, `/reset-password`, `*`, `/home`, `/candidate/threads`,
`/admin/new-registrations`, `/admin/candidates`, `/admin/scheduling`) = 47 rows.

## Appendix B: Gaps, decisions, open points, dependencies

### B.1 Contract and requirement gaps found

| Id | Gap | Resolution |
|----|-----|------------|
| G1 | No contract lists Candidate_Records by state or name; review queue is `Under_Review` only | One additive read endpoint (3.8) |
| G2 | `MeetingAdmin` has `record_id` but no candidate name | Resolve through existing `GET /admin/candidates/{id}`; each lookup is an audited `file` view like the review queue (R7.8) |
| G3 | Meetings can be listed per day or as pending-outcome only; no range, no history of past Completed/Cancelled meetings | 7-day window with "show more days"; past non-pending meetings are not listed. Needs O1 if a full list is wanted |
| G4 | R8.2/R8.4 name "Home" and R8.2 "Threads" for Candidate, R4.7 names role landing pages; none exists, and R11.4 lists neither as missing | New `/home` and `/candidate/threads` pages, classified `missing page` |
| G5 | Password policy is not published by identity-service | Frontend mirrors 12/blank/1024; server 422 stays authoritative |
| G6 | Removing admin-home links (R8.11) leaves it empty | Count panel from existing audit-free calls (3.11) |
| G7 | No public contract deletes accounts, jobs, applications, threads | Per-service `demo-purge` command (4.6), see O2 |
| G8 | No service exposes `APP_ENV` over HTTP | Guard reads process env / each service's `.env` (4.6) |
| G9 | `OutcomeIn` requires a started meeting and slots must be in the future, so the demo cannot contain a meeting awaiting write-up | "Awaiting write-up" section is empty in the demo; the demo script says it fills once a meeting time passes. Approved candidate uses the existing admin approve action |
| G10 | `HomePage.test.tsx` asserts the health display that R4.11 removes | Rewrite that test; the only exception to R11.8 (O6) |

### B.2 Decisions

D1 one route table drives routing, guards, titles, breadcrumbs, current entry
and the audit check. D2 own toast provider instead of `sonner` (no dependency).
D3 the directory lists only `is_current` records. D4 `limit=0` returns the total
without audit rows, used by the badge. D5 cursor paging, same style as
`file_audit` and job-service pages; the UI uses "Load more". D6 own `StatusBadge`
map with `(tone, emphasis, icon)` instead of colour. D7 `backend/demo/` as a
black-box tool, not a service and not `backend/shared/`. D8 Noto Sans trio.
D9 native `<select>` kept.

### B.5 Amendments made during implementation (2026-11-24)

Implementation exposed these gaps; each is a design change, not a silent
divergence. Requirements are unchanged.

- **A1 Tokens (3.5, O7).** The reference screenshots arrived with the execution
  request. Tokens now use a light grey page (`--background`), white cards, a
  slate-navy `--primary` (oklch 0.279 0.041 260) and one warm accent `--brand`
  (oklch 0.555 0.163 49, darkened from the screenshots' orange so white text and
  orange text on white both reach 4.5:1), with `--brand-soft` tints. `--input`
  and `--ring` reach 3:1 on white; `ring-ring/50` became `ring-ring` everywhere
  because a 50 % ring fails R10.2. Shell layout: the screenshots' top bar
  (name at the start, language switcher and account menu at the end) plus the
  side navigation R5.8 requires. No third-party name, logo or copy is used.
- **A2 Route table (4.1).** `AppRoute` has no `element`; `App.tsx` maps route
  path to page. Putting pages in `routes.ts` created an import cycle
  (`SignInPage` → `access.ts` → `routes.ts` → `SignInPage`). The route path is
  the route id.
- **A3 Breadcrumbs (3.3).** The trail lists ancestors only; the current page is
  the `<h1>` right below it. Repeating it broke an existing assertion
  (`findByText` on the job title), which R11.8 forbids changing.
- **A4 Headings (13.6).** `HomePage` (the public landing hero) also renders its
  page's single `<h1>`; the static check allows it. `PageHeader` renders a
  `<div>`, not `<header>`, so a page has one banner landmark.
- **A5 Session end (3.7 rule 3).** The "session expired" notice is a
  `sessionStorage` flag read once by `SignInPage`, so the interceptor still
  navigates with `navigate("/sign-in")`. The renewal call reuses the failing
  request's adapter when one is set (tests); in the app it is the default
  transport. Reason: `api.test.ts` sessions do carry a refresh token, contrary to
  the Testing Strategy note, and its assertions must stay unchanged.
- **A6 Return location.** An explicit sign-out suppresses storing the return
  location until the next successful sign-in, so the next person in the same
  tab does not land on the previous user's page. The expired-session path still
  stores it (`force`).
- **A7 demo-purge (4.6, G7).** One metadata-driven engine per service
  (`app/services/demo_purge.py`): declared roots, then every row reachable by
  foreign key, deleted children first, reference cycles broken by nulling the
  nullable side. Ids: identity matches `demo.%@example.org`; the others take
  `--account-ids`, `--record-ids`, `--job-ids`, `--cv-version-ids`, collected by
  `backend/demo` through public reads (identity `GET /accounts?email=`,
  candidate `GET /admin/candidates` and `GET /admin/candidates/{id}/cv`, job
  `GET /admin/jobs`). Deliberately left: `email_delivery` (one-way-hashed
  delivery log for deduplication, no address or content) and ai-matching
  `model_invocation` (latency/outcome log, ids only). application-service purges
  only the demo Candidates' own applications. `job_status_history` is
  append-only by trigger (referrers-and-jobs 8.11); the dev-only command
  disables that table's user triggers inside its own transaction and re-enables
  them before commit. A completeness test fails for any table that is neither
  reachable nor listed as ignored.
- **A8 Demo configuration (4.5).** ai-matching-service learns about jobs only
  through its reconciler; at the documented 300 s a fresh demo had no matches
  within the wait. `.env.example` now sets `MATCH_RECONCILE_INTERVAL_SECONDS=30`
  (300 named as the standalone value), and `DEMO_WAIT_SECONDS` is 90. Every
  `.env.example` now starts with a comment, so each key is in a commented block.
- **A9 Demo tool.** `backend/demo` creates the first HL_Admin by running
  identity-service's own `seed-admin` with `SEED_ADMIN_EMAIL=demo.admin@example.org`
  and `DEMO_PASSWORD`. For isolated test stacks, `DEMO_DATABASE_URL_<SERVICE>`
  points a service's own commands at another database. The e2e harness moved to
  `backend/tests/e2e/harness.py`; `start_stack(..., from_env_example=True)`
  passes each service's documented values so a developer's `.env` cannot change
  the result.
- **A10 Mailpit** is pinned to `axllent/mailpit:v1.34`.

### B.3 Open points for the reviewer

- **O1** G3: accept the 7-day window, or approve a small additive range read
  (`from`/`to`) on `GET /admin/meetings` in candidate-service?
- **O2** G7: approve per-service `demo-purge` commands (touches all five
  services' `app/cli.py`), or weaken R12.13 to "disable demo accounts and close
  demo jobs"?
- **O3** R9.20 requires 44 px for every control; the design exempts inline links
  inside prose. Confirm, or the rule applies to them with padding.
- **O4** G4 and G6: confirm the two new pages and the admin-home count panel, or
  amend R4.7/R8.2/R11.4.
- **O5** `.kiro/steering/structure.md` needs one line for `backend/demo/`, and
  `docs/roadmap.md` has no row for this spec.
- **O6** Rewrite of `HomePage.test.tsx` (G10).
- **O7** Screenshots were not available; section 3.5 is reconciled if they are
  supplied.

### B.4 Dependency changes (permissive licences only)

| Package | Where | Licence | Reason |
|---------|-------|---------|--------|
| `@fontsource-variable/noto-sans`, `-noto-sans-arabic`, `-noto-sans-hebrew` | frontend | OFL-1.1 | R9.18; replaces `@fontsource-variable/geist` |
| `fast-check` | frontend dev | MIT | Properties 1-6, 8 |
| `httpx`, `python-docx` | `backend/demo` | BSD-3, MIT | demo HTTP calls; sample CV |
| Mailpit image (optional compose profile) | docker-compose | MIT | optional email viewer, not a code dependency |

shadcn components in 3.4 are generated source on the already-installed
`@base-ui/react`; they add no package.
