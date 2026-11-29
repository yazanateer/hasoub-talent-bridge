# Design Document

**Status:** approved (2026-11-27)

## Overview

This design delivers the Admin_Workspace of `requirements.md`: the Home_Dashboard (queues,
Needs_Attention, Today), the Pipeline_View, the Jobs_View and the Analytics_View, for HL_Admin
accounts only. It replaces the interim three-count `frontend/src/pages/AdminPage.tsx`
(ui-integration-and-demo-readiness design 3.11, whose comment already says "spec 11 replaces
it").

Since `requirements.md` was written, specs 7 and 8 have shipped, so every figure the dashboard
needs already exists in an owning service. The design adds **read-only endpoints in the four
domain services that own the data**, two small **internal batch contracts** in
`application-service`, and five frontend pages. It adds no table, no migration, no worker and no
microservice.

Key decisions, each with the alternative it replaced:

1. **Each service computes its own part; the Frontend composes the page.** The Home_Dashboard is
   built from five independent queries (three queues, Needs_Attention, Today), each from the
   service that owns the data (7.5). A dashboard aggregator (a new service, or one service calling
   all the others) was rejected: the roadmap says "no dashboard microservice by default", and a
   single aggregator would turn one slow service into a blank dashboard, where independent
   queries let each part fail alone (1.8, 7.6).
2. **Rules that need another service's numbers call it through an internal batch contract.**
   "Open job with zero Interested" and "Approved_Active candidate without activity" each need one
   number that `application-service` owns. The owning service of the rule (`job-service`,
   `candidate-service`) calls `application-service` through a typed client, the same pattern as
   the existing Referral_Count_Contract (`job-service/app/clients/referral_counts.py`). Doing the
   join in the browser was rejected: the Pipeline_View pages through thousands of records and
   needs the merged date on the server to page correctly.
3. **No stored dashboard data.** Every figure is computed on read from the owning tables, with
   the indexes that already exist (`ix_application_changed`, the timeline `record_id` index).
   A materialised summary table was rejected: at the NFR 1 volumes (5,000 records, 500 jobs,
   20,000 applications) the queries are single grouped scans, and a copy would break 7.5.
4. **CSV is produced in the browser from the figures on screen.** The Analytics_View already
   holds every row it shows, so the CSV_Export serialises exactly those rows (6.7) and can only
   contain what the aggregate endpoints return: counts, months, medians and Job titles (6.8).
   A server-side export endpoint was rejected: it would compute the figures a second time and
   could disagree with the screen.
5. **Thresholds and the Business_Day_Timezone are configuration.** The open question on
   editable thresholds (Open Question 2) is answered "configuration for V1", which the
   requirements already list as out of scope for the interface. Each rule reads its threshold in
   the service that owns the rule.
6. **The new list schemas carry no contact details**, so listing them is not a file view and
   records no File_View_Audit entry. The existing `GET /admin/candidates` records a view per
   listed record because `CandidateRecordAdmin` includes email and phone (spec 6 design D4);
   reusing it for the Pipeline_View would write thousands of audit rows a day for a page that
   shows names and dates.

### Answers to the Open Questions of `requirements.md`

These are the readings this design builds on. Each is small enough to change in review.

| # | Question | Answer used here |
|---|----------|------------------|
| 1 | Does the review Work_Queue include Under_Review records without a meeting? | No. The Review_Queue_Item stays as approved: Registered records (the "New registrations" page). Under_Review records keep their own page (`/admin/review`), linked from the Home_Dashboard header, so nothing is hidden. |
| 2 | Editable thresholds? | Configuration only in V1 (`DASHBOARD_*_DAYS` settings below). |
| 3 | Does HL activity count as Candidate_Activity? | No. Candidate_Activity is a candidate-timeline entry whose actor is the Candidate, or an Application status change whose `actor_kind` is `Candidate`. HL actions do not reset the clock, so a Candidate HL keeps chasing still shows as inactive. |
| 4 | Will specs 7 and 8 expose the data? | Yes. Specs 7 and 8 are done; this design adds two additive internal contracts to `application-service` (below). |
| 5 | Can an outcome be recorded with an empty write-up? | No. `validate_outcome` in `candidate-service/app/services/slots.py` requires 1 to `MAX_WRITE_UP_LENGTH` characters, so "pending write-up" is exactly the existing `pending_outcome` predicate (confirmed, started, no outcome). |

## Architecture

```mermaid
graph TD
    subgraph Frontend
      HOME[AdminHomePage]
      PIPE[AdminPipelinePage]
      JOBS[AdminJobsOverviewPage]
      ANA[AdminAnalyticsPage]
    end
    subgraph candidate-service
      CDS[DashboardService]
      OUT[OutcomeService pending_outcome]
    end
    subgraph identity-service
      REF[ReferrerService queue]
    end
    subgraph job-service
      JDS[JobDashboardService]
    end
    subgraph application-service
      ADS[ApplicationDashboardService]
      C1[/internal/v1/job-application-counts/]
      C2[/internal/v1/candidate-activity/]
    end

    HOME -->|queues| CDS
    HOME -->|referrer queue| REF
    HOME -->|write-ups| OUT
    HOME -->|needs attention: applications| ADS
    HOME -->|needs attention: candidates| CDS
    HOME -->|needs attention: jobs| JDS
    HOME -->|today| CDS
    PIPE --> CDS
    JOBS --> JDS
    ANA --> CDS
    ANA --> ADS
    ANA --> JDS
    JDS -->|typed client| C1
    CDS -->|typed client| C2
```

Every arrow from the Frontend goes through the single public API origin (`/api`) exactly like
today's admin pages. The two internal routes are service-to-service only, authenticated by
`X-Internal-Api-Key`, and never routed publicly.

## Components and Interfaces

### Configuration

| Service | Setting | Default | Used by |
|---------|---------|---------|---------|
| application-service | `DASHBOARD_APPLICATION_ATTENTION_DAYS` | `14` | 2.1 |
| candidate-service | `DASHBOARD_CANDIDATE_INACTIVE_DAYS` | `14` | 2.2 |
| job-service | `DASHBOARD_JOB_NO_INTEREST_DAYS` | `7` | 2.3 |
| job-service | `DASHBOARD_JOB_EXPIRING_DAYS` | `7` | 2.4 |
| candidate-service, job-service | `BUSINESS_DAY_TIMEZONE` | `Asia/Jerusalem` | 2.4, 3.1, 6.3 |

Each is added to the owning service's `Settings` and `.env.example`. A timezone name that
`zoneinfo` does not know fails at start-up, not on the first request.
*Implementation note (2026-11-28, updated 2026-11-29):* on Windows, `zoneinfo` has no
system time-zone database, so the `tzdata` package is needed there (issue #151). It is now
a dependency of every service that uses `zoneinfo` (ai-matching-service, candidate-service,
identity-service, job-service), and each has a test that loads `Asia/Jerusalem` with the
system database switched off. Linux CI and the AWS images are not affected.
`DASHBOARD_APPLICATION_ATTENTION_DAYS` is separate from the existing `NUDGE_ATTENTION_AFTER_DAYS`
(spec 8): that one sets `needs_attention_since` for Submitted applications only, while 2.1 also
covers Interviewing and Offer.

### candidate-service: DashboardService

- **Responsibility:** the candidate parts of the Admin_Workspace: the Registered queue, the
  inactive-candidate rule, Today, the Pipeline_View and the candidate analytics.
- **Location:** `backend/services/candidate-service/app/services/dashboard.py`, router
  `app/api/admin_dashboard.py` mounted at `/admin/dashboard`.
- **Interface:**

```python
class DashboardService:
    def __init__(self, db: AsyncSession, settings: Settings, clock: Clock,
                 activity: CandidateActivitySource) -> None: ...

    async def registered_queue(self, *, session: Session) -> list[QueueCandidate]: ...
    async def inactive_candidates(self, *, session: Session) -> list[InactiveCandidate]: ...
    async def today(self, *, session: Session) -> list[TodayMeeting]: ...
    async def pipeline_counts(self, *, session: Session, include_declined: bool
                              ) -> dict[LifecycleState, int]: ...
    async def pipeline_page(self, *, session: Session, state: LifecycleState | None,
                            q: str | None, include_declined: bool,
                            limit: int, cursor: str | None) -> PipelinePage: ...
    async def candidate_analytics(self, *, session: Session, period: Period
                                  ) -> CandidateAnalytics: ...
```

- **Routes** (all `require_role(Role.HL_ADMIN)` at router level, and `_require_admin(session)`
  again in the service, as every admin route in this service does):

| Route | Response | Requirement |
|-------|----------|-------------|
| `GET /admin/dashboard/queue/registered` | `list[QueueCandidate]` | 1.1, 1.4 |
| `GET /admin/dashboard/attention/candidates` | `list[InactiveCandidate]` | 2.2, 2.5 |
| `GET /admin/dashboard/today` | `list[TodayMeeting]` | 3.1-3.3, 3.5 |
| `GET /admin/dashboard/pipeline/counts?include_declined=` | `PipelineCounts` | 4.1, 4.6, 4.7 |
| `GET /admin/dashboard/pipeline?state=&q=&include_declined=&limit=&cursor=` | `PipelinePage` | 4.3, 4.5-4.7 |
| `GET /admin/dashboard/analytics/candidates?from=&to=` | `CandidateAnalytics` | 6.1, 6.3, 6.4, 6.9 |

- **Rules:**
  - *Entered-state date*: the `created_at` of the latest timeline entry whose `to_state` equals
    the record's current Lifecycle_State, the same subquery `list_review_queue` already uses
    (`app/services/candidates.py`). Registered records use their Registered/Re-registered entry,
    so the queue orders oldest first by the time each started waiting (1.4).
  - *Last Candidate_Activity*: the greater of (a) the newest candidate-timeline entry whose
    `actor_id` equals the record's `account_identifier`, and (b) the date the
    `CandidateActivitySource` returns for that account. A record with neither has no activity
    date and is measured from the date it entered Approved_Active.
  - *Inactive*: Lifecycle_State Approved_Active, `is_current`, not erased, and the last
    Candidate_Activity (or Approved_Active entry) older than `DASHBOARD_CANDIDATE_INACTIVE_DAYS`.
  - *Today*: Meetings with status Confirmed whose `start_utc` falls inside the current day in
    `BUSINESS_DAY_TIMEZONE`, ordered by `start_utc`. Cancelled and rescheduled-away meetings are
    excluded by the status filter (3.5). The day window is computed with `zoneinfo`, so it is
    correct across daylight-saving changes, unlike the fixed `utc_offset_minutes` of
    `GET /admin/meetings`.
  - *Pipeline*: current, non-erased records; Declined excluded unless `include_declined`. Paging
    is the keyset already used by `list_candidates`; counts are one `GROUP BY lifecycle_state`
    over the same filter without the cursor, so they cover the whole pipeline (4.7).
  - *Placed per month*: timeline entries with `event_type = placed`, grouped by calendar month of
    `created_at` in `BUSINESS_DAY_TIMEZONE`, inside the period (6.3).
  - *Median days to placement*: for each record placed in the period, days from its latest
    `approved` entry before the `placed` entry to the `placed` entry; the median of those. Fewer
    than `MIN_MEDIAN_SAMPLE = 3` placements returns `median_days: null` (6.9).
- **Depends on:** `CandidateActivitySource` (below), the existing models `CandidateRecord`,
  `CandidateTimelineEntry`, `Meeting`.

### candidate-service: CandidateActivitySource (client)

- **Responsibility:** the latest Application status change made by each Candidate, from
  `application-service`. The only way this service learns about application activity.
- **Location:** `backend/services/candidate-service/app/clients/application_activity.py`
- **Interface:**

```python
class CandidateActivitySource(Protocol):
    async def last_activity(self, account_ids: Sequence[str]) -> Mapping[str, datetime]: ...

class CandidateActivityUnavailableError(Exception): ...
```

- Two implementations, selected by `CANDIDATE_ACTIVITY_SOURCE_KIND` (`http` | `unavailable`),
  mirroring `REFERRAL_COUNT_SOURCE_KIND` in job-service. `http` calls
  `POST {APPLICATION_SERVICE_BASE_URL}/internal/v1/candidate-activity` in batches of at most
  100 ids with `APPLICATION_INTERNAL_API_KEY` and a `CANDIDATE_ACTIVITY_TIMEOUT_SECONDS` timeout.
  Any failure raises `CandidateActivityUnavailableError` with a fixed message (no internal URL).
- When the source is unavailable, `inactive_candidates` answers `503` with
  `{"code": "activity_unavailable"}` rather than listing candidates whose activity it could not
  check (7.6). The Pipeline_View still loads and shows the timeline-only date with a
  "partial" flag, because hiding the whole pipeline for one missing date would fail 4.1.

### identity-service

No change. The Home_Dashboard uses the existing `GET /admin/referrers/queue`
(`app/api/admin_referrers.py`), which already returns pending Referrers ordered
`created_at ASC` (`app/services/referrers.py`), for the Referrer_Approval_Item queue (1.2, 1.4).
Items link to `/admin/referrers/{account_id}` (1.5).

### candidate-service: write-up queue

No change. The Home_Dashboard uses the existing `GET /admin/meetings/pending-outcome`
(`app/api/admin_scheduling.py`), oldest first (1.3, 1.4). Items link to
`/admin/candidates/{record_id}` (1.5).

### job-service: JobDashboardService

- **Responsibility:** the job rules of Needs_Attention, the Jobs_View rows and the referral-job
  ranking of the Analytics_View.
- **Location:** `backend/services/job-service/app/services/dashboard.py`, router
  `app/api/admin_dashboard.py` mounted at `/admin/dashboard`.
- **Interface:**

```python
class JobDashboardService:
    def __init__(self, db: AsyncSession, settings: Settings, clock: Clock,
                 counts: JobApplicationCountSource,
                 identity: IdentityClient) -> None: ...

    async def attention_jobs(self, *, session: Session) -> list[JobAttentionItem]: ...
    async def jobs_overview(self, *, session: Session, source: JobSource | None,
                            status: JobStatus | None, sort: JobsSort) -> JobsOverview: ...
    async def referral_ranking(self, *, session: Session) -> list[ReferralJobRank]: ...
```

| Route | Response | Requirement |
|-------|----------|-------------|
| `GET /admin/dashboard/attention/jobs?rule=` | `list[JobAttentionItem]` | 2.3, 2.4, 2.5 |
| `GET /admin/dashboard/jobs?source=&status=&sort=` | `JobsOverview` | 5.1-5.4, 5.6 |
| `GET /admin/dashboard/analytics/referral-jobs` | `list[ReferralJobRank]` | 6.5 |

- **Rules:**
  - *No interest*: status Open, `created_at` at least `DASHBOARD_JOB_NO_INTEREST_DAYS` ago, and
    `interested == 0` from the count source (2.3).
  - *Expiring*: status Open and `expiry_date` between today and today plus
    `DASHBOARD_JOB_EXPIRING_DAYS` days, "today" in `BUSINESS_DAY_TIMEZONE` (2.4). A job matching
    both rules appears once per rule, so filtering by rule (2.6) shows it under each.
  - *Expired mark*: `status == Open and expiry_date < today` sets `expired: true` (5.6). The
    existing `is_open` in `app/services/job_rules.py` already encodes this; the overview reuses it.
  - *Overview size*: all jobs in one response. 500 jobs (NFR 1) is about 100 KB, and sorting by
    a count (5.4) needs every count anyway; paging was rejected because a server sort by a count
    that lives in another service cannot be keyset-paged. Above `MAX_OVERVIEW_JOBS = 2,000` the
    route answers `413 too_many_jobs`, a deliberate limit for a later spec to lift.
  - *Referrer name*: from the batch Referrer standings that `AdminJobService._referrer_standings`
    (`app/services/admin_jobs.py`) already reads through `IdentityClient` to fill
    `JobAdminListItem.referrer`; when identity is unavailable the name is `null`, as in spec 7
    (14.4).
- **Depends on:** `JobApplicationCountSource` (below), existing `Job` model and
  `IdentityClient` (`app/clients/identity.py`).

### job-service: JobApplicationCountSource (client)

- **Location:** `backend/services/job-service/app/clients/job_application_counts.py`
- **Interface:**

```python
class JobApplicationCounts(BaseModel):
    interested: int   # applications that ever existed on the job, Stale excluded
    submitted: int    # of those, the ones whose submission marker is set

class JobApplicationCountSource(Protocol):
    async def get_counts(self, job_ids: Sequence[uuid.UUID]
                         ) -> Mapping[uuid.UUID, JobApplicationCounts]: ...
```

- Same selection and failure model as `referral_counts.py` (`JOB_APPLICATION_COUNT_SOURCE_KIND`,
  batches of 100, fixed-message `JobApplicationCountUnavailableError`). When counts are
  unavailable, the overview still lists every job with `counts: null` and
  `counts_available: false`, and the no-interest rule answers `503 counts_unavailable` for that
  rule only; the expiring rule needs no count and still answers (1.8, 7.6).
- *Implementation note (2026-11-28):* so that "for that rule only" can be observed on one
  route, `GET /attention/jobs` takes an optional `rule` (`job_no_interest` | `job_expiring`).
  Without it both rules are answered and a count failure is `503`; with `rule=job_expiring`
  no count is read. The Home_Dashboard asks for each rule separately. The referral ranking
  (6.5) also answers `503 counts_unavailable` when counts fail, since it is made of counts.

### application-service: ApplicationDashboardService and the two contracts

- **Location:** `backend/services/application-service/app/services/dashboard.py`; admin router
  `app/api/admin_dashboard.py` at `/admin/dashboard`; internal routers
  `app/api/internal_job_application_counts.py` and `app/api/internal_candidate_activity.py`.
- **Interface:**

```python
class ApplicationDashboardService:
    async def attention_applications(self, *, session: Session) -> list[ApplicationAttentionItem]: ...
    async def status_counts(self, *, session: Session) -> ApplicationStatusCounts: ...
    async def job_counts(self, job_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, JobApplicationCounts]: ...
    async def candidate_activity(self, account_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, datetime]: ...
```

| Route | Auth | Response | Requirement |
|-------|------|----------|-------------|
| `GET /admin/dashboard/attention/applications` | HL_Admin | `list[ApplicationAttentionItem]` | 2.1, 2.5, 2.7 |
| `GET /admin/dashboard/analytics/applications` | HL_Admin | `ApplicationStatusCounts` | 6.2 |
| `POST /internal/v1/job-application-counts` | internal key | `JobApplicationCountsRead` | 5.2, 5.3, 2.3 |
| `POST /internal/v1/candidate-activity` | internal key | `CandidateActivityRead` | 2.2, 4.3 |

- **Rules:**
  - *Stalled application*: status in {Submitted, Interviewing, Offer} and `status_changed_at`
    older than `DASHBOARD_APPLICATION_ATTENTION_DAYS` (2.1). Stale, Hired, Rejected,
    Declined_By_Candidate and Withdrawn can never match, because the status set excludes them
    (2.7). Uses `ix_application_changed`.
  - *Job counts*: `interested` = applications on the job whose status is not Stale;
    `submitted` = of those, `submission_marker_at IS NOT NULL` (5.2, 5.3). Every requested id gets
    an entry, zero when there is none (the Referral_Count_Contract convention).
  - *Candidate activity*: per `candidate_account_id`, the newest
    `ApplicationTimelineEntry.created_at` with `actor_kind = Candidate`. Integers and timestamps
    only: no status, job or name leaves the contract.
  - *Status counts*: one `GROUP BY status`; Stale returned in its own field (6.2).
- Both contracts follow `app/schemas/contract.py`: `extra="forbid"`, at most `MAX_BATCH_IDS`
  ids, `v1` in the path, additive changes only, and the key check runs before any read
  (spec 8 11.7).

### Frontend

- **Location:** `frontend/src/pages/AdminPage.tsx` (rewritten as the Home_Dashboard),
  `AdminPipelinePage.tsx`, `AdminJobsOverviewPage.tsx`, `AdminAnalyticsPage.tsx`; data hooks in
  `frontend/src/lib/dashboard/` (`dashboardApi.ts`, `useDashboard.ts`, `csv.ts`,
  `businessDay.ts`); components in `frontend/src/components/dashboard/`.
- **Routes** (added to the `admin` table in `App.tsx`, guarded like every `/admin/*` route):
  `/admin` (Home_Dashboard), `/admin/pipeline`, `/admin/jobs/overview`, `/admin/analytics`.
  `navConfig.ts` gains `admin.pipeline`, `admin.jobs-overview` and `admin.analytics` entries.
  The existing `/admin/jobs` page (job management) is unchanged; the Jobs_View is read-only and
  links each row to `/admin/jobs/{id}/ranking` (5.5).
- **Home_Dashboard composition:** five `useQuery` hooks, one per part. Each part renders its own
  `PageStates` (loading, error, empty) inside a `Panel`, so one failed query shows "unavailable"
  for that part only (1.7, 1.8, 7.6). The Needs_Attention list merges the three attention
  queries; a failed one adds an "Applications/Candidates/Jobs check unavailable" line instead of
  silently shortening the list. The rule filter (2.6) is a `FilterToolbar` select.
- **No actions:** dashboard components contain links only, no mutation hooks (1.6, 2.9, 4.8).
  A test asserts that the dashboard modules import no `useMutation`.
- **Pipeline board/table:** a `role="tablist"` switch; the choice is kept in `localStorage`
  under `hasoub.admin.pipeline.view` (4.2). The board is a horizontal list of columns that wraps
  to stacked sections under the `wide` breakpoint and mirrors in RTL through logical properties.
- **Business_Day_Timezone in the browser:** times are formatted with
  `Intl.DateTimeFormat(locale, { timeZone: VITE_BUSINESS_DAY_TIMEZONE ?? "Asia/Jerusalem" })`
  (NFR 3.2). The server decides which items are "today"; the browser only formats.
- **CSV:** `csv.ts` exports `toCsv(rows: string[][]): string` and `neutralise(cell: string)`,
  which prefixes `'` to any cell starting with `=`, `+`, `-` or `@` (6.10), quotes cells
  containing `,`, `"` or a newline, and prepends a UTF-8 BOM so Excel shows Arabic and Hebrew
  correctly. Each metric panel has its own "Export CSV" button that serialises the rows that
  panel renders for the selected period (6.7). Headers are translated; values are numbers,
  ISO months and Job titles only (6.8).
- **Accessibility (NFR 4):** every figure is a number in text. The two charts (placements per
  month, applications per status) are plain bar lists with the number printed on each bar and a
  visually hidden table equivalent; no figure depends on colour.
- **Meeting owner (3.2):** HL accounts have no display name, so the Today list shows the owner's
  account email from the existing `GET /identity/accounts` (HL_Admin may list accounts), read once
  and cached, and "You" when the owner is the signed-in admin.
- **Strings:** every label under `dashboard.*` in `en.json`, `ar.json` and `he.json`.

## Data Models

No table and no migration. Response schemas (Pydantic, one file per service under
`app/schemas/dashboard.py`; TypeScript mirrors in `frontend/src/lib/dashboard/types.ts`):

```python
# candidate-service
class QueueCandidate(BaseModel):
    record_id: uuid.UUID
    full_name: str
    waiting_since: datetime          # entry into Registered

class InactiveCandidate(BaseModel):
    record_id: uuid.UUID
    full_name: str
    last_activity_at: datetime | None
    days: int                        # days since last activity (or since Approved_Active)

class TodayMeeting(BaseModel):
    meeting_id: uuid.UUID
    record_id: uuid.UUID
    candidate_name: str
    start: datetime
    duration_minutes: int
    format: MeetingFormat            # kind only; no meeting link or address
    owner_admin_account_id: str

class PipelineItem(BaseModel):
    record_id: uuid.UUID
    full_name: str
    lifecycle_state: LifecycleState
    entered_state_at: datetime
    last_activity_at: datetime | None
    activity_partial: bool           # application activity could not be read

class PipelinePage(BaseModel):
    items: list[PipelineItem]
    next_cursor: str | None

class PipelineCounts(BaseModel):
    counts: dict[LifecycleState, int]   # every state present, zero included

class Period(BaseModel):
    start: date                      # inclusive, Business_Day_Timezone
    end: date                        # inclusive; default: last twelve months (6.6)

class MonthCount(BaseModel):
    month: str                       # "YYYY-MM"
    placed: int

class CandidateAnalytics(BaseModel):
    by_state: dict[LifecycleState, int]
    placed_per_month: list[MonthCount]   # every month of the period, zero included
    median_days_to_placed: float | None  # null below MIN_MEDIAN_SAMPLE (6.9)
    placements_in_period: int

# job-service
class JobAttentionItem(BaseModel):
    job_id: uuid.UUID
    title: str
    company_name: str
    rule: Literal["job_no_interest", "job_expiring"]
    days: int                        # age for no_interest, days left for expiring

class JobsOverviewRow(BaseModel):
    job_id: uuid.UUID
    title: str
    company_name: str
    source: JobSource
    status: JobStatus
    expired: bool
    posted_by_name: str | None       # Referrer name; None for HL_Posted
    expiry_date: date
    interested: int | None
    submitted: int | None

class JobsOverview(BaseModel):
    rows: list[JobsOverviewRow]
    counts_available: bool

class ReferralJobRank(BaseModel):
    job_id: uuid.UUID
    title: str
    company_name: str
    submitted: int

# application-service
class ApplicationAttentionItem(BaseModel):
    application_id: uuid.UUID
    job_id: uuid.UUID
    candidate_account_id: uuid.UUID
    job_title: str | None            # from the existing JobSummary lookup; None if unavailable
    candidate_name: str | None       # from the existing candidate lookup; None if unavailable
    status: ApplicationStatus
    days: int

class ApplicationStatusCounts(BaseModel):
    active: dict[ApplicationStatus, int]   # Interested, Submitted, Interviewing, Offer
    closed: dict[ApplicationStatus, int]   # Hired, Rejected, Withdrawn, Declined_By_Candidate
    stale: int

class JobApplicationCountsIn(BaseModel):        # extra="forbid", 1..100 ids
    job_ids: list[uuid.UUID]
class JobApplicationCountsRead(BaseModel):
    counts: dict[uuid.UUID, JobApplicationCounts]

class CandidateActivityIn(BaseModel):           # extra="forbid", 1..100 ids
    account_ids: list[uuid.UUID]
class CandidateActivityRead(BaseModel):
    last_activity: dict[uuid.UUID, datetime]    # accounts with no candidate change are omitted
```

Invariants:

- No schema above has a field for an admin note, a write-up, a decline message, an email, a
  phone number or a meeting link (7.4, 6.8). They are separate schemas, never
  `CandidateRecordAdmin` with fields blanked (structure.md, "Role-restricted response shapes").
- `days` is a whole number of days, rounded down, computed by the server with its clock, so the
  rule that matched and the number shown can never disagree (2.5).

## Sequence / Data Flow

```mermaid
sequenceDiagram
    participant B as Browser (AdminPage)
    participant C as candidate-service
    participant I as identity-service
    participant J as job-service
    participant A as application-service
    par queues
      B->>C: GET /admin/dashboard/queue/registered
      B->>I: GET /admin/referrers/queue
      B->>C: GET /admin/meetings/pending-outcome
    and needs attention
      B->>A: GET /admin/dashboard/attention/applications
      B->>C: GET /admin/dashboard/attention/candidates
      C->>A: POST /internal/v1/candidate-activity (batches of 100)
      B->>J: GET /admin/dashboard/attention/jobs
      J->>A: POST /internal/v1/job-application-counts (batches of 100)
    and today
      B->>C: GET /admin/dashboard/today
    end
    Note over B: each part renders when its own query settles
```

Nothing is cached between loads beyond TanStack Query's in-memory cache; an item that stops
matching disappears on the next load or refresh (2.8). The page refetches on window focus.

## Error Handling

| Situation | Detection | Response | Requirement |
|-----------|-----------|----------|-------------|
| Candidate or Referrer calls any dashboard route | `require_role` on the router, `_require_admin` in the service | `403`, no body data computed | 7.1, 7.2, NFR 2.1 |
| No or invalid session | `get_session` dependency | `401` before any query runs | 7.3 |
| One part's service is down | that part's query fails | That `Panel` shows "unavailable"; the rest of the page renders | 1.8, 7.6 |
| application-service down when computing inactive candidates | `CandidateActivityUnavailableError` | `503 activity_unavailable` for that rule; Needs_Attention shows "candidate check unavailable" | 7.6 |
| application-service down when listing jobs | `JobApplicationCountUnavailableError` | Jobs_View lists jobs with counts "unavailable"; count sorts are disabled; no-interest rule `503` | 5.2, 7.6 |
| identity-service down for a Referrer name | existing `IdentityUnavailableError` | `posted_by_name: null`, shown as "unavailable" | 5.1 |
| Internal contract called without or with a wrong key | `require_internal_api_key` | `401`, no read executed | 7.5, NFR 2.1 |
| More than 100 ids in a contract call | Pydantic `max_length` | `422` | — |
| Period end before start, or longer than 36 months | request validation | `422 invalid_period` | 6.6 |
| Fewer than three placements in the period | count check | `median_days_to_placed: null`, shown as "not enough data" | 6.9 |
| More than 2,000 jobs | count before load | `413 too_many_jobs`; page says the overview is too large | 5.1 |
| Unknown `BUSINESS_DAY_TIMEZONE` | `ZoneInfo` at settings load | service fails to start | 3.1 |

Logging: routers log the route, the result count and the duration only. No name, email or
record id is logged (NFR 2.2), matching the existing admin routers.

## Testing Strategy

- **Unit (pure functions, no database):**
  - Rules: stalled application (each of the nine statuses, threshold boundary at exactly 14
    days), inactive candidate (activity from timeline only, from applications only, from both,
    from neither), no-interest and expiring jobs (boundary days, a job matching both), expired
    mark. (2.1-2.4, 2.7, 5.6)
  - Business day: day window in `Asia/Jerusalem` on the two daylight-saving change dates, and a
    meeting at 23:30 local time on the right day. (3.1, 6.3)
  - Median: odd and even sample sizes, fewer than three returns null, latest `approved` before
    `placed` when a record was approved twice. (6.4, 6.9)
  - `csv.ts`: neutralises `=`, `+`, `-`, `@`; quotes commas, quotes and newlines; BOM present;
    a property test that parsing the output gives back the input rows. (6.7, 6.10)
- **Integration (per service, Postgres, skipped when `DATABASE_URL` is unset):**
  - Every new route returns `403` for Candidate and Referrer sessions and `401` without a
    session, and executes no query in those cases. (7.1-7.3)
  - Pipeline counts equal the sum over all pages for a fixture of 120 records across every
    state, with and without Declined. (4.1, 4.6, 4.7)
  - Queue ordering oldest first, including a record that re-entered Registered. (1.4)
  - Today excludes a cancelled meeting and a meeting on the next local day. (3.1, 3.5)
  - Placed-per-month includes every month of the period with zeros. (6.3)
  - Contracts: wrong key `401`; 101 ids `422`; a job with no applications returns zeros;
    Stale excluded from `interested`; an HL override does not count as candidate activity.
    (5.2, 5.3, 2.2)
  - Response-shape tests: the JSON of each new admin route contains none of the keys `email`,
    `contact_email`, `phone_number`, `write_up`, `note`, `body`, `decline_message`. (7.4, 6.8)
  - Performance check, marked `slow`: Home_Dashboard routes under 2 s at the NFR 1 volumes on the
    local Postgres. (NFR 1.1)
- **Cross-service (`backend/tests/e2e`, existing harness):** with all five services running,
  an Application left in Submitted for 15 simulated days appears in the applications attention
  list; an Approved_Active Candidate who changes an application status disappears from the
  inactive list; stopping application-service makes only the dependent parts unavailable.
  (2.1, 2.2, 7.6)
- **Frontend (Vitest + Testing Library):**
  - Home_Dashboard with one rejected query shows "unavailable" in that panel and renders the
    other four. (1.8)
  - Empty queues show zero, not nothing. (1.7, 3.6)
  - Links go to the candidate record, the referrer page and the ranking page. (1.5, 3.4, 4.4, 5.5)
  - No dashboard module calls `useMutation`. (1.6, 2.9, 4.8)
  - Board/table choice survives a remount. (4.2)
  - Rendering in `he` and `ar` sets `dir="rtl"` and every string comes from the locale file
    (the existing i18n completeness test covers the new keys). (NFR 3.1)
  - CSV download content equals the rows rendered in that panel. (6.7)
- **Manual (demo data):** sign in as `demo.admin@example.org`, check each panel against the
  seeded data, switch to Arabic and Hebrew, export each metric and open it in a spreadsheet.

## Requirements Traceability

| Requirement | Design element(s) |
|-------------|-------------------|
| 1.1 | `GET /admin/dashboard/queue/registered`; Home_Dashboard queue panel |
| 1.2 | Existing `GET /admin/referrers/queue` |
| 1.3 | Existing `GET /admin/meetings/pending-outcome`; Open Question 5 answer |
| 1.4 | `waiting_since` from the latest entry into the state; existing queue orders |
| 1.5 | Frontend links to `/admin/candidates/{id}` and `/admin/referrers/{id}` |
| 1.6 | Dashboard modules have no mutation hooks; test |
| 1.7 | Panels render zero counts; test |
| 1.8 | One query per part, per-panel `PageStates`; test |
| 2.1 | `attention_applications`, `DASHBOARD_APPLICATION_ATTENTION_DAYS` |
| 2.2 | `inactive_candidates`, `CandidateActivitySource`, `/internal/v1/candidate-activity`; Open Question 3 answer |
| 2.3 | `attention_jobs` no-interest rule, `/internal/v1/job-application-counts` |
| 2.4 | `attention_jobs` expiring rule, `BUSINESS_DAY_TIMEZONE` |
| 2.5 | `rule` and `days` on every attention item |
| 2.6 | Rule filter in the Needs_Attention panel |
| 2.7 | Stalled-application status set |
| 2.8 | Computed on read; no stored list |
| 2.9 | Read-only routes; no mutation hooks |
| 3.1 | `today`, zoneinfo day window |
| 3.2 | `TodayMeeting` fields; owner shown by account email from identity |
| 3.3 | Ordered by `start_utc` |
| 3.4 | Link to the candidate record |
| 3.5 | Status Confirmed filter |
| 3.6 | Empty state text |
| 4.1 | `pipeline_counts`, `AdminPipelinePage` |
| 4.2 | Board/table switch, `localStorage` key |
| 4.3 | `PipelineItem.entered_state_at`, `last_activity_at` |
| 4.4 | Link to `/admin/candidates/{id}/file` |
| 4.5 | `state` and `q` parameters |
| 4.6 | `include_declined` parameter, default false |
| 4.7 | Keyset paging; counts without cursor |
| 4.8 | No transition control on the page |
| 5.1 | `jobs_overview`, `JobsOverviewRow` |
| 5.2 | `interested`, `submitted` from the counts contract |
| 5.3 | Stale excluded in `job_counts` |
| 5.4 | `source`, `status`, `sort` parameters |
| 5.5 | Row link to `/admin/jobs/{id}/ranking` |
| 5.6 | `expired` from `is_open` |
| 6.1 | `CandidateAnalytics.by_state` |
| 6.2 | `ApplicationStatusCounts` |
| 6.3 | `placed_per_month` |
| 6.4 | `median_days_to_placed` |
| 6.5 | `referral_ranking` |
| 6.6 | `Period`, default twelve months |
| 6.7 | Browser CSV from the rendered rows |
| 6.8 | Aggregate-only schemas; response-shape tests |
| 6.9 | `MIN_MEDIAN_SAMPLE`, null median |
| 6.10 | `csv.ts` `neutralise` |
| 7.1 | `require_role(HL_ADMIN)` on every new router; admin route guard |
| 7.2 | `403` before computing; tests |
| 7.3 | `401` from the session dependency; tests |
| 7.4 | Schemas without Internal_Content; response-shape tests |
| 7.5 | Each figure from its owning service; no dashboard store |
| 7.6 | Per-part failure; `503` for rules whose source is down |
| NFR 1.1 | Grouped queries on existing indexes; `slow` performance test |
| NFR 1.2 | Browser CSV from loaded rows (no extra request) |
| NFR 2.1 | Server-side role checks on every route and contract |
| NFR 2.2 | Logging of counts and durations only |
| NFR 3.1 | `dashboard.*` keys in three locales; RTL tests |
| NFR 3.2 | `Intl.DateTimeFormat` with the Business_Day_Timezone |
| NFR 4.1 | Numbers in text, bar lists with printed values, hidden tables |
