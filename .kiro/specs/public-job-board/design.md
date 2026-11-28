# Design Document

**Status:** approved (2026-11-28)

## Overview

The front page becomes a public list of open jobs. A Visitor reads jobs without an
account, chooses one, registers or signs in, and lands back on that job (roadmap slice
11i). The work is small on the backend and mostly in the Frontend:

- **job-service** owns jobs, so it gains a public, read-only API: a page of Open_Jobs
  and one Open_Job, each carrying only the Public_Job_Fields, with a per-address rate
  limit. No session is needed and none is read.
- **ai-matching-service** shows a Candidate their own Matches once their CV is
  confirmed, also before HL approves them (decision 2, Requirement 3.9). Today it shows
  nothing until Approved_Active.
- **frontend**: the HomePage shows the board to Visitors; a new public job page at
  `/jobs/:jobId`; the existing return-after-sign-in mechanism keeps the chosen job; the
  candidate job page handles a not-yet-approved Candidate.
- **candidate-service, application-service, identity-service**: unchanged.

No table, migration, worker, dependency or service is added. Applying is unchanged: an
approved Candidate only, on the company's site, and the application link never reaches a
Visitor. The colours and layout are the current brand theme (brand-theme spec); this
feature adds no new colour.

### PRD addendum

PRD §5.2 says Registered Candidates cannot browse. With these requirements approved
(2026-11-28), the PRD gets an addendum line: "Open jobs are public (title, company,
location, seniority, closing date, referral marker). Applying and referrals still need an
approved Candidate." The addendum is added to `docs/prd-v0.2.md` §13 by task 5.1.

## Architecture

```mermaid
flowchart LR
  V[Visitor browser] -->|GET /public/jobs<br/>GET /public/jobs/{id}| JS[job-service<br/>PublicJobService]
  C[Candidate browser] -->|GET /candidate/jobs/...| JS
  C -->|GET /matches/me ...| AIM[ai-matching-service<br/>MatchService]
  JS --> JDB[(job DB)]
  AIM --> ADB[(match_result,<br/>candidate_snapshot)]
```

The public routes sit next to the existing ones in job-service, under the single public
API origin the frontend already uses (tech.md). No cross-service call is added: a public
read needs nobody's lifecycle state.

### Flows

1. **Visitor browses.** `/` renders `PublicJobBoard` (Visitor only; a signed-in user is
   redirected to their landing page as today, 5.1). It pages through
   `GET {JOBS}/public/jobs` with the search and filters (1.1–1.7).
2. **Visitor opens a job.** `/jobs/:jobId` renders `PublicJobPage` from
   `GET {JOBS}/public/jobs/{id}`; 404 shows the "no longer open" view (2.1–2.5).
3. **Visitor chooses an action.** Both buttons call
   `rememberReturnLocation("/candidate/jobs/{id}", {force: true})`, then navigate to the
   register or sign-in screen (3.1, 3.2). Google sign-in already carries `returnTo`.
4. **After sign-in.** `SignInPage` already calls `postSignInDestination(role,
   takeReturnLocation())`. `canAccess` lets a Candidate open `/candidate/jobs/...`, so a
   Candidate lands on the job (3.3); a Referrer or HL_Admin cannot open it, so they get
   their landing page (3.7). A stored value that is not a same-origin path is dropped by
   `sanitizeReturnLocation` (3.8).
5. **After registering.** Registration leads to email verification and then the
   candidate profile. The stored location is kept in `sessionStorage` through those
   steps; `CandidateRegistrationPage`, on success, navigates to
   `takeReturnLocation() ?? <current next step>` only when the profile step is done
   (3.4). If verification happens in another tab, the stored value is not there and the
   Candidate lands on their home page; the job is one click away on the board.
6. **Candidate opens the job.** `CandidateJobDetailPage` asks job-service as today.
   Approved_Active: the existing page with apply (3.5). `403 browsing_not_available`:
   the page reads the public job instead, shows its public fields, the "applying opens
   after HL approves you" message with the next step, and no apply action (3.6); and it
   asks ai-matching-service for the Candidate's own Match for the job (3.9, 3.10).

## Components and Interfaces

### job-service

#### Configuration (`app/core/config.py`, `.env.example`)

| Setting | Default | Meaning |
|---------|---------|---------|
| `PUBLIC_JOBS_RATE_LIMIT_PER_MINUTE` | `120` | Requests per client address per minute on the public routes (4.5). |
| `PUBLIC_JOBS_TRUSTED_PROXY_HOPS` | `0` | How many `X-Forwarded-For` hops to trust when finding the client address; 0 uses the socket address. Set by infra-baseline behind the load balancer. |

#### `app/schemas/job_public.py`

```python
class JobPublicRead(BaseModel):
    id: uuid.UUID
    title: str
    company_name: str
    location: str
    is_remote: bool
    employment_type: EmploymentType
    seniority: Seniority
    description: str
    required_skills: list[str]
    expiry_date: date
    referral_available: bool

class JobPublicListItem(BaseModel):   # the board's card: no description or skills
    id: uuid.UUID
    title: str
    company_name: str
    location: str
    is_remote: bool
    seniority: Seniority
    expiry_date: date
    referral_available: bool
```

A separate schema, never `JobCandidateRead` with fields blanked (structure.md). It has no
field for the application link, salary, nice-to-have skills, source, poster, revision,
history or any count (4.1, 4.2). `referral_available` is `source == Referral`.

#### `app/services/public_jobs.py` — `PublicJobService`

```python
class PublicJobService:
    async def list_jobs(self, filters: PublicJobFilters, page: PageRequest) -> Page[JobPublicListItem]
    async def read(self, job_id: uuid.UUID) -> JobPublicRead   # NotFound unless open
```

Uses the existing `job_queries` open predicate (status Open and `expiry_date` not passed
in the business day) and the existing keyset page (newest first, tie-break by id), so
the public list and the candidate list can never disagree about what is open (1.4).
`PublicJobFilters`: `q` (title, company or skill words, the existing search), `location`
(free text, case-insensitive contains), `is_remote`, `seniority`. No `status`, `source`,
`posted_by` or `is_open` parameter exists (4.4).

#### `app/api/public_jobs.py`

| Route | Auth | Response | Requirement |
|-------|------|----------|-------------|
| `GET /public/jobs?q&location&is_remote&seniority&limit&cursor` | none | `Page[JobPublicListItem]` | 1.1–1.7, 4.1 |
| `GET /public/jobs/{job_id}` | none | `JobPublicRead`; 404 `job_not_open` for paused, closed, expired or unknown | 2.1, 2.4, 4.1 |

Both depend on `public_rate_limit`, which answers `429 too_many_requests` with
`Retry-After` (4.5). The routes read no `Authorization` header and set no cookie
(NFR 2.1). Responses carry `Cache-Control: public, max-age=60`. Search words are not
logged; the access log keeps the path without the query string for these routes
(NFR 2.2).

#### `app/core/rate_limit.py`

An in-process fixed-window counter keyed by client address and minute, in a bounded
dictionary pruned each minute. Good enough for one task in dev; with several tasks the
limit is per task, and infra-baseline may add a load-balancer or WAF rule for the
global limit. Unit-tested with a settable clock.

### ai-matching-service

`MatchService.list_self` and `get_self` today return nothing unless
`lifecycle_state == Approved_Active` (matching-and-scoring 3.8). They change to
`lifecycle_state in MATCH_VISIBLE_STATES`, where `MATCH_VISIBLE_STATES = {Registered,
Under_Review, One_on_One_Scheduled, Approved_Active}`. Placed and Declined keep seeing
nothing. The confirmed-CV rule is unchanged: before a confirmed CV the routes answer
`cv_not_confirmed` (3.10). Scores already exist for these candidates (the snapshot's
`eligible` flag is any non-Declined record with confirmed facts), so no scoring is added.
This amends matching-and-scoring 3.8; the amendment is recorded in that spec's
requirements by task 2.1.

### Frontend

| File | Change | Requirement |
|------|--------|-------------|
| `src/lib/jobs/publicJobsApi.ts` (same `JOBS` prefix as `jobsApi.ts`) | `fetchPublicJobs(filters, cursor)`, `fetchPublicJob(id)`; `usePublicJobs` (infinite query), `usePublicJob` | 1.1, 2.1 |
| `src/components/jobs/PublicJobCard.tsx` | card: title, company, location or remote, seniority, closing date, "Referral available" chip | 1.2, 1.3 |
| `src/components/jobs/PublicJobBoard.tsx` | search box, location / remote / seniority filters, list, "Load more", empty state with register and sign-in, HL sentence | 1.4–1.8 |
| `src/pages/HomePage.tsx` | Visitors: the current hero, shortened to one sentence and the two actions, then `PublicJobBoard`; signed-in: unchanged redirect | 1.1, 1.8, 5.1 |
| `src/pages/PublicJobPage.tsx` at `/jobs/:jobId` | public fields, "Register to apply", "I have an account, sign in", "no longer open" view; page title "{title} · {company}"; a signed-in Candidate is redirected to `/candidate/jobs/:jobId` | 2.1–2.5, 3.1, 3.2, 6.4 |
| `src/lib/routes/access.ts` | `/jobs/:jobId` public | 2.5 |
| `src/pages/CandidateRegistrationPage.tsx` | after the profile step, `takeReturnLocation()` first | 3.4 |
| `src/pages/CandidateJobDetailPage.tsx` | on `browsing_not_available`: public fields, approval message with the next step (upload CV, book the one-on-one), no apply; the own Match band when there is one, or the upload-CV invitation | 3.5, 3.6, 3.9, 3.10 |
| `src/i18n/{en,ar,he}.json` | `publicJobs.*` keys | 6.1 |

Job text is shown as written, with `dir="auto"` on the title and description so a
Hebrew or English job reads correctly inside an Arabic page (6.2). Cards use the
existing `minmax(0,1fr)` grid and `break-words` rules from the mobile pass, so 375 px has
no sideways scroll (6.3). Every control has a label; the list is a `ul` of links; "Load
more" is a button; focus moves to the first new card after loading (NFR 3.1).

The board uses the existing brand tokens and components only. No colour changes.

## Data Models

No new tables. The public schemas above are read models over the existing `job` and
`job_skill` tables.

## Error Handling

| Case | Response | UI |
|------|----------|----|
| Job not open or unknown | 404 `job_not_open` | "This job is no longer open" with a link to the board (2.4) |
| Bad filter or cursor | 422 | the board resets its filters and shows the first page |
| Too many requests | 429 with `Retry-After` | "Too many requests, try again in a minute" (4.5) |
| job-service down | 503 | the board shows the error state with retry, and still shows register and sign-in |
| ai-matching-service down on the candidate job page | the job shows without the band | a short "match unavailable" line |

## Testing Strategy

- **job-service unit:** rate limiter windows, pruning and trusted hops; filter parsing.
- **job-service integration (`DATABASE_URL`):** only Open, unexpired jobs listed, newest
  first, paging stable; filters and search; paused, closed, expired and unknown give 404;
  response keys are exactly the public schema's (no `application_link`, `salary`,
  `posted_by`, `source`, counts) for an HL job and a Referral job; no `Authorization`
  needed and none read; 429 after the limit; no `Set-Cookie`; OpenAPI inventory updated.
- **ai-matching-service integration:** a Registered candidate with a confirmed CV sees
  their matches and one job's match; without a confirmed CV, `cv_not_confirmed`; Placed
  and Declined see none; another account's match is never returned.
- **Frontend (Vitest):** board renders cards, referral chip, filters call the API with
  the right parameters, empty state, load more, error state; public job page actions
  store the return location and navigate; "no longer open" view; a signed-in Candidate
  on `/jobs/:id` is redirected; sign-in returns a Candidate to the job and an HL_Admin
  to their home; registration returns to the job after the profile step; the candidate
  job page for a not-approved Candidate shows the message, no apply, and the band; RTL
  rendering; three locale files have the same keys.
- **End to end (`backend/tests/e2e`):** with all services, a Visitor lists the board,
  opens a job, signs in as a Registered candidate with a confirmed CV and reads the job
  with its band but no apply action.
- **Performance:** a pytest marked `slow` with 1,000 open jobs checks the list answers
  within 1 second at the 95th percentile (NFR 1.1).

## Requirements Traceability

| Requirement | Design element |
|-------------|----------------|
| 1.1 | HomePage for Visitors, public list route without session |
| 1.2, 1.3 | `JobPublicListItem`, `PublicJobCard` |
| 1.4 | shared open predicate and keyset order |
| 1.5 | `PublicJobFilters`, board filters |
| 1.6 | cursor paging, "Load more" |
| 1.7 | empty state with actions |
| 1.8 | shortened hero with HL sentence and actions |
| 2.1 | `PublicJobPage`, `GET /public/jobs/{id}` |
| 2.2 | the two actions |
| 2.3 | no link field in `JobPublicRead` |
| 2.4 | 404 `job_not_open`, "no longer open" view |
| 2.5 | `/jobs/:jobId` public route |
| 3.1, 3.2 | `rememberReturnLocation` before register or sign-in |
| 3.3 | `postSignInDestination` |
| 3.4 | registration consumes the stored location after the profile step |
| 3.5 | existing candidate job page |
| 3.6 | `browsing_not_available` branch on the candidate job page |
| 3.7 | `canAccess` sends Referrer and HL_Admin to their landing page |
| 3.8 | `sanitizeReturnLocation` |
| 3.9 | `MATCH_VISIBLE_STATES`, band on the candidate job page |
| 3.10 | `cv_not_confirmed`, upload-CV invitation |
| 4.1, 4.2 | separate public schemas |
| 4.3 | public routes return no candidate data or match |
| 4.4 | server-side schemas and fixed filters |
| 4.5 | `public_rate_limit`, 429 |
| 5.1 | HomePage redirect unchanged for signed-in users |
| 5.2 | only the browsing branch and match states change |
| 6.1 | `publicJobs.*` keys, language switch already in the header |
| 6.2 | `dir="auto"`, no translation |
| 6.3 | existing responsive grid rules |
| 6.4 | page title on `PublicJobPage` |
| NFR 1.1 | keyset paging on indexed columns, slow test |
| NFR 2.1 | no session read, no cookie |
| NFR 2.2 | access log without query strings on public routes |
| NFR 3.1 | labelled controls, list semantics, focus after load more |
