# Design Document

**Status:** approved (2026-11-15)

## Overview

This design implements `applications-external-flow` (spec 8) as defined by the
approved `requirements.md`. `application-service` owns the Application, its
lifecycle and its timeline. It reuses the conventions already in the repo:

- the `job-service` service layout, error envelope, clock, session dependency,
  internal-key dependency, typed clients and interval trigger;
- the `ai-matching-service` queue shape (`enqueue` / `start` / `stop`, messages
  carry only ids, the database row holds the truth);
- the shared `Email_Capability` (`backend/shared/shared/email`) used by
  `candidate-service`;
- the `candidate-service` lifecycle table and timeline.

Requirements amendment: while designing I appended criteria 7.11 and 7.12 to
`requirements.md`. The HL_Admin list needs the candidate's name and record id
to be usable, and no requirement covered it. Nothing else in the approved
requirements changed.

### Key decisions

1. **One locked-row transition function.** Every status change (Self_Report,
   Override, system) goes through one function that locks the Application row
   (`SELECT … FOR UPDATE`), consults the transition rules held as data, and
   writes the status, the timeline entry and the derived fields in one
   transaction. Alternative: optimistic version column. Rejected because the
   row lock gives the "at most one wins" rule (3.8, 2.2) with less code, and
   contention per application is negligible.
2. **No generic outbox table.** The queue message carries only
   `(kind, application_id, cycle)`. The Application row holds the durable state
   that makes work idempotent: `nudge_email_sent_at`, `nudge_cycle`,
   `placement_status`. A sweep re-enqueues anything still due, so a lost
   message or a crash heals on the next tick. Alternative: a `background_task`
   table. Rejected as extra machinery for two work kinds.
3. **Time-driven state changes run inside the sweep, not the queue.** The
   14-day flag and the 30-day `Stale` move are pure database updates, done
   under row locks in bounded batches (the `job-service` expiry pattern). Only
   work that calls another system (nudge email, Placement_Request) goes through
   the queue and worker, because it needs retry.
4. **External calls never run inside a database transaction.** Job and
   candidate checks happen before the insert. The worker calls the peers first,
   then locks the row and re-verifies before recording the outcome.
5. **Eligibility reuses `GET /candidates/me`.** `job-service` already does this
   with the caller's bearer token. Candidate-service therefore gains only two
   new internal endpoints: the Placement_Request and a batched candidate lookup
   for admin views. No new public candidate-service route.
6. **No job data is stored.** The Application holds `job_id` only. Titles,
   companies, links and `is_open` are read from the Job_Read_Contract per
   request and never cached.
7. **Popup-safe Apply.** The Frontend opens the new tab synchronously on click,
   then navigates it after the server confirms (see Sequence 1). Alternative:
   `window.open` after the response. Rejected because Safari and some mobile
   browsers block it, which would break Requirement 1.3.

## Architecture

```mermaid
graph TD
    SPA[Frontend SPA] -->|/api/applications/*| AS[application-service :8004]
    AS -->|GET /auth/me, GET /internal/v1/accounts/id/contact| IS[identity-service :8001]
    AS -->|GET /candidates/me| CS[candidate-service :8002]
    AS -->|POST /internal/v1/applications/candidates/lookup, POST .../placements| CS
    AS -->|GET and POST /internal/v1/jobs*| JS[job-service :8003]
    JS -->|POST /internal/v1/referral-counts| AS
    AS --> DB[(application DB)]
    AS --> Q[Local queue + worker]
    Q --> EM[Shared email engine / local sink]
```

Services that change:

| Service | Change | Migration |
|---------|--------|-----------|
| `application-service` | Everything new in this spec. | `0002_applications` |
| `candidate-service` | Two internal endpoints (lookup, placement). Reuses existing tables and the `placed` timeline event type. | none |
| `job-service` | New `http` Referral_Count_Source and its settings. No behavior change when the kind stays `unavailable`. | none |
| `backend/shared` | New `application_nudge` template (EN/AR/HE) and registry entry. README consumer list updated. | n/a |
| `identity-service` | None. Existing contracts only. | none |
| `frontend` | New pages, hooks, i18n keys, Apply control on the job detail page. | n/a |

### Data ownership

| Data | Owner | Others access it via |
|------|-------|----------------------|
| Application, Application_Timeline, nudge/placement state | application-service | Referral_Count_Contract (job-service, integers only); public API (SPA) |
| Job fields, Is_Open, Application_Link | job-service | Job_Read_Contract |
| Candidate lifecycle state, record id, name | candidate-service | `/candidates/me`, the two new internal endpoints |
| Email address, preferred locale, session | identity-service | `/internal/v1/accounts/{id}/contact`, `/auth/me` |
| Email delivery records for nudges | application-service (`email_delivery` table) | none |

No service reads another's tables. application-service imports nothing from
another service. It adds `hasoub-shared-notifications` (the same shared library
`candidate-service` uses), which holds no domain code.

## Components and Interfaces

### application-service layout

```
app/
  main.py                   create_app(): settings check, clients, queue, trigger, lifespan
  api/
    router.py               health, candidate, admin, internal
    deps.py                 session, require_role, require_internal_api_key, clients, clock, services
    errors.py               error envelope handlers (same shape as job-service)
    candidate_applications.py   prefix /candidate/applications
    admin_applications.py       prefix /admin/applications
    internal_referral_counts.py prefix /internal/v1/referral-counts
  core/
    config.py               Settings, check_settings
    clock.py                Clock, utcnow
  clients/
    identity.py             resolve_session, get_contact
    job.py                  get_job, get_jobs
    candidate.py            get_own_lifecycle, lookup_candidates, request_placement
  services/
    session.py              Role, Session
    errors.py               domain errors
    transitions.py          status enum, rule tables, decide() (pure)
    nudges.py               threshold math (pure)
    applications.py         ApplicationService (apply, self_report, override, reads)
    sweep.py                SweepService (stale, flag, enqueue due work)
    placement.py            PlacementService (worker side of Placement_Request)
    notifications.py        NudgeNotifier (Logging, Email)
    email_delivery.py       SqlDeliveryStore (same as candidate-service)
    referral_counts.py      ReferralCountService
  worker/
    queue.py                WorkQueue, LocalQueue, build_queue
    handlers.py             WorkHandler.handle(item)
    trigger.py              SweepTrigger (local, disabled, manual test double)
  models/                   application.py, application_timeline.py, email_delivery.py, enums.py
  schemas/                  candidate.py, admin.py, contract.py, common.py
  db/                       base.py, session.py (existing)
```

`app/worker/` is created by this spec because it is the first spec in this
service that needs a worker (structure.md, "Background job").

### Transition rules (`app/services/transitions.py`)

Pure module, no FastAPI or database imports. The tables are data.

```python
class ApplicationStatus(enum.StrEnum):
    INTERESTED = "Interested"; SUBMITTED = "Submitted"; INTERVIEWING = "Interviewing"
    OFFER = "Offer"; HIRED = "Hired"; REJECTED = "Rejected"; WITHDRAWN = "Withdrawn"
    DECLINED_BY_CANDIDATE = "Declined_By_Candidate"; STALE = "Stale"

class ActorKind(enum.StrEnum):
    CANDIDATE = "Candidate"; HL_ADMIN = "HL_Admin"; SYSTEM = "System"

TERMINAL: frozenset[ApplicationStatus]        # Hired, Rejected, Withdrawn, Declined_By_Candidate
ACTIVE: frozenset[ApplicationStatus]          # Interested, Submitted, Interviewing, Offer
SUBMISSION_STATUSES: frozenset[ApplicationStatus]  # Submitted, Interviewing, Offer, Hired
SELF_REPORT: frozenset[tuple[ApplicationStatus, ApplicationStatus]]   # the 16 pairs of Requirement 3.3
SYSTEM_RULES: frozenset[tuple[ApplicationStatus, ApplicationStatus]]  # {(Submitted, Stale)}

def decide(actor: ActorKind, frm: ApplicationStatus, to: ApplicationStatus) -> bool
def allowed_targets(actor: ActorKind, frm: ApplicationStatus) -> frozenset[ApplicationStatus]
```

`decide` rules: `Candidate` uses `SELF_REPORT`; `System` uses `SYSTEM_RULES`;
`HL_Admin` permits any `to` other than `Stale` and other than `frm`. Same-status
requests are handled before `decide` is called (idempotent no-op).

```mermaid
stateDiagram-v2
    [*] --> Interested: Apply
    Interested --> Submitted: I submitted
    Interested --> Withdrawn
    Submitted --> Interviewing
    Submitted --> Rejected
    Submitted --> Withdrawn
    Submitted --> Stale: system, 30 days
    Interviewing --> Offer
    Interviewing --> Rejected
    Interviewing --> Withdrawn
    Offer --> Hired
    Offer --> Declined_By_Candidate
    Offer --> Withdrawn
    Stale --> Submitted: reactivate
    Stale --> Interviewing: reactivate
    Stale --> Offer: reactivate
    Stale --> Rejected: reactivate
    Stale --> Withdrawn: reactivate
```

HL_Admin Override is not drawn: it permits any status except `Stale` from any
status.

### Threshold math (`app/services/nudges.py`)

```python
@dataclass(frozen=True)
class Thresholds:
    email_after: timedelta        # default 7 days
    attention_after: timedelta    # default 14 days
    stale_after: timedelta        # default 30 days

def validate_thresholds(email_days: int, attention_days: int, stale_days: int) -> Thresholds
    # raises ValueError unless 0 < email < attention < stale (8.12)

def due_actions(now: datetime, cycle_started_at: datetime, t: Thresholds) -> DueActions
    # DueActions(email: bool, attention: bool, stale: bool)
```

Pure and deterministic; tested without a database or a clock.

### ApplicationService (`app/services/applications.py`)

```python
class ApplicationService:
    def __init__(self, db: AsyncSession, jobs: JobClient, candidates: CandidateClient,
                 clock: Clock, enqueue: Callable[[WorkItem], Awaitable[None]]) -> None: ...

    async def apply(self, session: Session, credentials: str, job_id: UUID) -> ApplyOutcome
    async def self_report(self, session: Session, application_id: UUID, target: ApplicationStatus) -> ApplicationRow
    async def override(self, session: Session, application_id: UUID, target: ApplicationStatus) -> ApplicationRow
    async def list_own(self, session: Session, cursor: str | None, limit: int) -> PageOut
    async def get_own(self, session: Session, application_id: UUID) -> ApplicationRow
    async def get_own_for_job(self, session: Session, job_id: UUID) -> ApplicationRow
    async def own_history(self, session: Session, application_id: UUID) -> list[TimelineRow]
    async def list_admin(self, session: Session, filters: AdminFilters, cursor: str | None, limit: int) -> AdminPageOut
    async def get_admin(self, session: Session, application_id: UUID) -> AdminDetailOut
```

Every method re-checks `session.role` and applies the row filter itself, in
addition to the router dependency (12.1).

The shared private step:

```python
async def _transition(self, db, app: Application, target, actor: Actor, *, is_override: bool) -> bool:
    """Caller holds the row lock. Returns False for a same-status no-op."""
```

It does, in order:

1. `target == app.status` → return `False` (4.4, 5.4); nothing written.
2. `decide(actor.kind, app.status, target)` false → raise `TransitionNotPermitted(app.status)`.
3. Set `status`, `status_changed_at = clock()`.
4. Set `submission_marker_at = now` when `target in SUBMISSION_STATUSES` and it is null (3.9). Never cleared (9.11, 11.11).
5. Nudge fields:
   - `target == Submitted`: `nudge_cycle += 1`, `cycle_started_at = now`, `nudge_email_sent_at = None`, `nudge_email_attempts = 0`, `needs_attention_since = None` (8.5, 9.7).
   - otherwise: `cycle_started_at = None`, `needs_attention_since = None` (8.3, 9.8).
6. `target == Hired` and `placement_status is None` → `placement_status = Pending` (10.1).
7. Append one `ApplicationTimelineEntry` (3.7, 6.1, 6.3).

All in the caller's transaction. After commit, a `Hired` transition enqueues a
`PLACEMENT` work item (best effort; the sweep also re-enqueues).

### Apply flow (`apply`)

1. Look up the existing Application for `(session.account_id, job_id)`.
2. Fetch the job from the Job_Read_Contract. `JobUnavailable` → 503 (13.6).
   Job not found → 404 (1.6).
3. If an Application exists, return it with the link and `created = false`
   (1.4, 2.4). A closed job does not block this: the response carries
   `job_is_open` so the Frontend decides whether to offer the link.
4. Otherwise ask candidate-service for the caller's lifecycle with the caller's
   bearer token. `NoRecord` or a state other than `Approved_Active` → 403
   `apply_not_available` (1.7). `Unavailable` → 503 (13.7).
5. `job.is_open` false → 409 `job_not_open` (1.5).
6. Insert the Application and its first timeline entry in one transaction. A
   unique-violation (`uq_application_candidate_job`) means a concurrent request
   won: roll back, re-select, return it with `created = false` (2.2).

Alternative for step 3: reject when the job is closed. Rejected because
Requirement 1.4 requires returning the existing Application and link.

Steps 2 and 4 are before the transaction. The check can be stale by the time
of the insert (the job might close in between). That is acceptable: Requirement
A6 lets existing Applications survive job changes, and the job contract has no
reservation primitive.

### SweepService (`app/services/sweep.py`)

```python
class SweepService:
    def __init__(self, sessionmaker, clock: Clock, thresholds: Thresholds, batch_size: int,
                 enqueue: Callable[[WorkItem], Awaitable[None]],
                 nudge_max_attempts: int, placement_retry: timedelta) -> None: ...

    async def run_once(self) -> SweepResult   # counts: staled, flagged, emails_enqueued, placements_enqueued
```

Order inside one run (mirrors 8.6 and 8.7):

1. **Stale.** Batches of Applications in `Submitted` with
   `cycle_started_at <= now - stale_after`, `FOR UPDATE SKIP LOCKED`, ordered by
   `(cycle_started_at, id)`. Each is re-checked on the locked row, then moved by
   `_transition(..., Actor.system())`. This clears the flag and the cycle, so a
   row past 30 days never receives the 7-day email in the same run (8.7).
2. **Flag.** Applications in `Submitted` with
   `cycle_started_at <= now - attention_after` and `needs_attention_since IS NULL`
   get `needs_attention_since = now` (8.2). Setting it twice cannot happen
   because of the `IS NULL` filter.
3. **Enqueue emails.** Applications in `Submitted` with
   `cycle_started_at <= now - email_after`, `nudge_email_sent_at IS NULL` and
   `nudge_email_attempts < nudge_max_attempts` produce
   `WorkItem(NUDGE_EMAIL, id, cycle)`.
4. **Enqueue placements.** Applications with `placement_status = Pending` and
   `placement_last_attempt_at` null or older than `placement_retry` produce
   `WorkItem(PLACEMENT, id, 0)`.

Each batch commits on its own. A failure on one row is logged and skipped
(NFR 1.3). Because steps 3 and 4 only read, running the sweep twice or
concurrently is safe: duplicates are absorbed by the handler (below).

### Worker (`app/worker/`)

```python
@dataclass(frozen=True)
class WorkItem:
    kind: WorkKind            # NUDGE_EMAIL | PLACEMENT
    application_id: UUID
    cycle: int                # nudge cycle for NUDGE_EMAIL; 0 for PLACEMENT

class WorkQueue(Protocol):
    async def enqueue(self, item: WorkItem) -> None: ...
    async def start(self, handler: Callable[[WorkItem], Awaitable[None]]) -> None: ...
    async def stop(self) -> None: ...

class LocalQueue:  # in-process asyncio.Queue + consumer task, plus join() for tests
def build_queue(settings: Settings) -> WorkQueue   # QUEUE_KIND=local; unknown fails startup

class SweepTrigger(Protocol):
    async def start(self, tick: Callable[[], Awaitable[object]]) -> None: ...
    async def stop(self) -> None: ...
# LocalIntervalSweepTrigger (ticks at start, then every SWEEP_INTERVAL_SECONDS),
# DisabledSweepTrigger, ManualSweepTrigger (tests)
```

The queue and trigger copy the shape of `ai-matching-service/app/services/queue.py`
and `job-service/app/services/expiry_trigger.py`. They are copied, not imported,
because services must not import each other. An SQS implementation is a later
`QUEUE_KIND` value owned by `infra-baseline`.

`WorkHandler.handle(item)`:

**NUDGE_EMAIL**

1. Read the row without a lock. Skip unless `status == Submitted`,
   `nudge_cycle == item.cycle`, `nudge_email_sent_at is None` (8.4, 8.11).
2. Fetch the job (title, company) through `JobClient` and the contact through
   `IdentityClient.get_contact`. Any failure → increment
   `nudge_email_attempts`, stop (8.10).
3. `NudgeNotifier.send_nudge(...)`; it submits a `PreparedMessage` with template
   `application_nudge`, idempotency key `application-nudge:{application_id}:{cycle}`.
4. Lock the row, re-verify step 1, and on `Accepted` or `Sent` set
   `nudge_email_sent_at`. On `Failed` or an exception increment
   `nudge_email_attempts` (8.10). Past `nudge_max_attempts` the sweep stops
   retrying that cycle and logs it.

No row lock is held across steps 2 and 3. Two workers racing on the same item
are absorbed by the email engine's idempotency key plus the re-verify in step 4.

**PLACEMENT**

1. Read the row. Skip unless `placement_status == Pending`.
2. Find the actor of the latest transition to `Hired` from the timeline.
3. `PlacementService.place(...)` calls `CandidateClient.request_placement`.
4. Outcome, written under the row lock: success or already-placed →
   `placement_status = Succeeded`; conflict (409) → `Conflict`, recorded for the
   admin and never retried (10.8); unavailable or 404 → stay `Pending`, update
   `placement_last_attempt_at` and `placement_attempts` (10.5, 10.7).

The Hired status is never rolled back (10.7).

### Notifier (`app/services/notifications.py`)

Mirrors `candidate-service/app/services/notifications.py`.

```python
class NudgeNotifier(Protocol):
    async def send_nudge(self, *, application_id: UUID, cycle: int, recipient: Recipient,
                         job_title: str, company_name: str) -> NudgeOutcome: ...
# LoggingNudgeNotifier (NOTIFIER=logging) and EmailNudgeNotifier (NOTIFIER=email)
```

`EmailNudgeNotifier` catches `EmailCapabilityError`, returns a failed
`NudgeOutcome`, and never logs the address. The template data are
`job_title`, `company_name` and `applications_url`
(`{EMAIL_LINK_BASE_URL}/candidate/applications`). The locale is the recipient's
`preferred_locale` (8.8, 8.9).

### Clients (`app/clients/`)

All use `httpx.AsyncClient` with a per-client timeout (`> 0`, `<= 10` seconds),
fixed error messages that never carry a URL, and a `Protocol` so tests inject
fakes (13.5).

```python
# identity.py
class IdentityClient(Protocol):
    async def resolve_session(self, credentials: str) -> Session: ...
    async def get_contact(self, account_id: UUID) -> Recipient: ...
# GET {IDENTITY}/auth/me                                (Bearer)
# GET {IDENTITY}/internal/v1/accounts/{id}/contact      (X-Internal-Api-Key)
# Errors: IdentityUnauthenticated, IdentityUnavailable, UnrecognizedRole, ContactNotFound

# job.py
@dataclass(frozen=True)
class JobSnapshot: id: UUID; title: str; company_name: str; is_open: bool; application_link: str
class JobClient(Protocol):
    async def get_job(self, job_id: UUID) -> JobSnapshot | None: ...          # None on 404
    async def get_jobs(self, ids: Sequence[UUID]) -> dict[UUID, JobSnapshot]: ...  # batch <= 100
# GET {JOB}/internal/v1/jobs/{id}   and   POST {JOB}/internal/v1/jobs/batch   (X-Internal-Api-Key)
# Errors: JobUnavailable

# candidate.py
@dataclass(frozen=True)
class CandidateSummary: account_identifier: UUID; record_id: UUID; full_name: str; lifecycle_state: str
class CandidateClient(Protocol):
    async def get_own_lifecycle(self, credentials: str) -> LifecycleOutcome: ...   # LifecycleState | NoRecord | Unavailable
    async def lookup_candidates(self, account_ids: Sequence[UUID]) -> dict[UUID, CandidateSummary]: ...
    async def request_placement(self, req: PlacementRequest) -> PlacementOutcome: ...
# GET  {CANDIDATE}/candidates/me                                   (Bearer)
# POST {CANDIDATE}/internal/v1/applications/candidates/lookup      (X-Internal-Key)
# POST {CANDIDATE}/internal/v1/applications/placements             (X-Internal-Key)
# PlacementOutcome = Placed | AlreadyPlaced | Conflict(current_state) | NoRecord | Unavailable
```

`get_job` and `get_jobs` parse only the fields in `JobSnapshot` and ignore the
rest (`extra="ignore"`), so additive Job_Read_Contract changes are compatible.

### Dependencies (`app/api/deps.py`)

Same shape as `job-service/app/api/deps.py`: `get_bearer_token`,
`get_current_session` (401 for invalid/expired/Disabled, 503 when identity is
unavailable, 403 for an unrecognized role), `require_role(*allowed)`,
`require_internal_api_key` (constant-time compare against
`APPLICATION_INTERNAL_API_KEY`, 401 before any lookup), and service factories.
Router rules:

| Router | Dependency |
|--------|------------|
| `/candidate/applications` | `require_role(Role.CANDIDATE)` |
| `/admin/applications` | `require_role(Role.HL_ADMIN)` |
| `/internal/v1/referral-counts` | `require_internal_api_key` |
| `/health/*` | none |

`Referrer` is in no router's allow list, so every public route answers 403 to a
Referrer (12.2). The Frontend never routes a Referrer to these pages (14.11).

## Public API (through `/api/applications`, prefix stripped by the proxy)

All bodies are `extra="forbid"`: an unrecognized field is a 422 (NFR 2.4).
List endpoints use the `Page` shape of `job-service` (`items`, `next_cursor`),
`limit` 1 to 100 (default 20), ordered by `(status_changed_at DESC, id DESC)`
with an opaque keyset cursor.

| Method and path | Role | Body / query | Success | Requirements |
|-----------------|------|--------------|---------|--------------|
| `POST /candidate/applications` | Candidate | `{job_id}` | 201 `ApplyResult` (created) or 200 (existing) | 1, 2 |
| `GET /candidate/applications` | Candidate | `cursor`, `limit` | `Page[ApplicationCandidateRead]` | 7.1, 7.3, 7.4 |
| `GET /candidate/applications/by-job/{job_id}` | Candidate | none | `ApplicationCandidateRead`; 404 if none | 7.2 |
| `GET /candidate/applications/{id}` | Candidate | none | `ApplicationCandidateRead` | 7 |
| `POST /candidate/applications/{id}/status` | Candidate | `{status}` | `ApplicationCandidateRead` | 3, 4, 9 |
| `GET /candidate/applications/{id}/history` | Candidate | none | `list[TimelineCandidateRead]` | 6.5, 6.6 |
| `GET /admin/applications` | HL_Admin | `status`, `job_id`, `candidate_account_id`, `needs_attention`, `cursor`, `limit` | `AdminApplicationPage` | 7.5, 7.7, 7.8, 7.11, 7.12 |
| `GET /admin/applications/{id}` | HL_Admin | none | `ApplicationAdminDetail` | 6.4, 7.6, 7.11 |
| `POST /admin/applications/{id}/override` | HL_Admin | `{status}` | `ApplicationAdminDetail` | 5 |
| `POST /internal/v1/referral-counts` | internal key | `{job_ids}` | `ReferralCountsRead` | 11 |
| `GET /health/live`, `/health/ready` | none | none | existing | foundation |

`GET /candidate/applications/by-job/{job_id}` is registered before
`/{id}` so the path matches.

## Data Models

### Tables (migration `0002_applications`, application-service database)

```text
application
  id                         uuid PK
  candidate_account_id       uuid NOT NULL
  job_id                     uuid NOT NULL
  status                     text NOT NULL            -- ApplicationStatus; CHECK in (...)
  created_at                 timestamptz NOT NULL
  status_changed_at          timestamptz NOT NULL
  submission_marker_at       timestamptz NULL          -- never cleared
  nudge_cycle                int NOT NULL DEFAULT 0
  cycle_started_at           timestamptz NULL          -- set only while status = Submitted
  nudge_email_sent_at        timestamptz NULL
  nudge_email_attempts       int NOT NULL DEFAULT 0
  needs_attention_since      timestamptz NULL          -- flag is "IS NOT NULL"
  placement_status           text NULL                 -- Pending | Succeeded | Conflict
  placement_attempts         int NOT NULL DEFAULT 0
  placement_last_attempt_at  timestamptz NULL
  UNIQUE uq_application_candidate_job (candidate_account_id, job_id)
  INDEX ix_application_candidate_changed (candidate_account_id, status_changed_at DESC, id DESC)
  INDEX ix_application_changed (status_changed_at DESC, id DESC)
  INDEX ix_application_job_submitted (job_id) WHERE submission_marker_at IS NOT NULL
  INDEX ix_application_submitted_due (cycle_started_at, id) WHERE status = 'Submitted'
  INDEX ix_application_placement_pending (id) WHERE placement_status = 'Pending'

application_timeline_entry
  id               bigserial PK                -- append order
  application_id   uuid NOT NULL REFERENCES application(id)
  from_status      text NULL                   -- null at creation
  to_status        text NOT NULL
  actor_id         text NOT NULL               -- account uuid, or 'system'
  actor_kind       text NOT NULL               -- Candidate | HL_Admin | System
  is_override      boolean NOT NULL DEFAULT false
  created_at       timestamptz NOT NULL
  INDEX (application_id, created_at, id)

email_delivery        -- shared DeliveryRecordMixin, as in candidate-service
```

Status columns are `text` with a `CHECK` constraint (`native_enum=False`), so
adding a status later needs no `ALTER TYPE`.

Invariants:

- `uq_application_candidate_job` enforces Requirement 2.1 and 2.3 in the store.
- `candidate_account_id` and `job_id` are never updated: the ORM model marks
  them immutable, and no schema accepts them (2.6).
- `cycle_started_at` is non-null exactly when `status = 'Submitted'`.
- `application_timeline_entry` is append-only. The ORM model raises
  `TimelineEntryImmutable` on update or delete, as `candidate-service` does
  (6.2). Application rows are never deleted by this spec (9.10).
- A timeline row never contains job text, profile data, CV data or notes (6.7).

### Request and response schemas (`app/schemas/`)

```python
# common.py
class Page[T](BaseModel):  items: list[T]; next_cursor: str | None

# candidate.py   (Candidate representation)
class ApplyIn(BaseModel):          job_id: UUID                          # extra=forbid
class StatusChangeIn(BaseModel):   status: ApplicationStatus             # extra=forbid; 'Stale' -> 422
class JobSummary(BaseModel):       title: str; company_name: str; is_open: bool; application_link: str
class ApplicationCandidateRead(BaseModel):
    id: UUID; job_id: UUID; status: ApplicationStatus
    created_at: datetime; status_changed_at: datetime
    allowed_statuses: list[ApplicationStatus]   # from allowed_targets(CANDIDATE, status)
    job: JobSummary | None; job_details_available: bool
class ApplyResult(BaseModel):
    application: ApplicationCandidateRead; application_link: str; job_is_open: bool; created: bool
class TimelineCandidateRead(BaseModel):
    from_status: ApplicationStatus | None; to_status: ApplicationStatus
    actor_kind: ActorKind; created_at: datetime

# admin.py       (HL_Admin representation: a separate schema, not a blanked-out one)
class CandidateSummaryRead(BaseModel): record_id: UUID; full_name: str; lifecycle_state: str
class ApplicationAdminListItem(BaseModel):
    id: UUID; job_id: UUID; candidate_account_id: UUID
    status: ApplicationStatus; needs_attention: bool
    created_at: datetime; status_changed_at: datetime; submission_marker_at: datetime | None
    job: JobSummary | None; job_details_available: bool
    candidate: CandidateSummaryRead | None; candidate_details_available: bool
class AdminApplicationPage(BaseModel):
    items: list[ApplicationAdminListItem]; next_cursor: str | None; active_count: int
class TimelineAdminRead(BaseModel):
    from_status: ApplicationStatus | None; to_status: ApplicationStatus
    actor_id: str; actor_kind: ActorKind; is_override: bool; created_at: datetime
class ApplicationAdminDetail(ApplicationAdminListItem):
    placement_status: PlacementStatus | None
    timeline: list[TimelineAdminRead]

# contract.py    (Referral_Count_Contract v1)
class ReferralCountsIn(BaseModel):  job_ids: list[UUID]   # 1..100, extra=forbid
class ReferralCountsRead(BaseModel): counts: dict[UUID, int]
```

The Candidate schemas carry no `candidate_account_id`, no flag, no placement
status and no override indicator (6.5, 12.8). No schema contains a score
(7.10). `GET /admin/applications` computes `active_count` as the number of rows
matching the filters whose status is in `ACTIVE`; `Stale` is excluded because
it is not in `ACTIVE` (7.7, 9.4).

### Settings (`app/core/config.py`, documented in `.env.example`)

| Key | Default | Rule |
|-----|---------|------|
| `DATABASE_URL`, `APP_ENV`, `SERVICE_NAME` | existing | existing |
| `IDENTITY_SERVICE_BASE_URL` | `http://localhost:8001` | |
| `IDENTITY_INTERNAL_API_KEY` | `local-dev-identity-internal-key` | refused when `APP_ENV != dev` |
| `IDENTITY_CLIENT_TIMEOUT_SECONDS` | 5 | `0 < x <= 10` |
| `JOB_SERVICE_BASE_URL` | `http://localhost:8003` | |
| `JOB_INTERNAL_API_KEY` | `local-dev-job-internal-key` | refused when `APP_ENV != dev` |
| `JOB_CLIENT_TIMEOUT_SECONDS` | 5 | `0 < x <= 10` |
| `CANDIDATE_SERVICE_BASE_URL` | `http://localhost:8002` | |
| `CANDIDATE_INTERNAL_KEY` | `dev-internal-key` | must equal candidate-service `INTERNAL_SERVICE_KEY`; refused when `APP_ENV != dev` |
| `CANDIDATE_CLIENT_TIMEOUT_SECONDS` | 5 | `0 < x <= 10` |
| `APPLICATION_INTERNAL_API_KEY` | `local-dev-application-internal-key` | key job-service presents; refused when `APP_ENV != dev` |
| `NUDGE_EMAIL_AFTER_DAYS` | 7 | positive int |
| `NUDGE_ATTENTION_AFTER_DAYS` | 14 | strictly greater than the previous |
| `STALE_AFTER_DAYS` | 30 | strictly greater than the previous; violation fails startup (8.12) |
| `SWEEP_TRIGGER` | `local` | `local` or `disabled` |
| `SWEEP_INTERVAL_SECONDS` | 60 | `> 0` |
| `SWEEP_BATCH_SIZE` | 100 | `> 0` |
| `QUEUE_KIND` | `local` | unknown fails startup |
| `NOTIFIER` | `logging` | `logging` or `email`; unknown fails startup |
| `NUDGE_EMAIL_MAX_ATTEMPTS` | 5 | `>= 1` |
| `PLACEMENT_RETRY_SECONDS` | 300 | `> 0` |
| `EMAIL_*` | inherited from `EmailSettings` | |

The default internal keys follow the existing `check_settings` convention: they
work only while `APP_ENV=dev` (NFR 2.2).

## Cross-service contracts

### 1. Job_Read_Contract v1 (consumed; provider `job-service`, unchanged)

Used exactly as published: `GET /internal/v1/jobs/{id}` and
`POST /internal/v1/jobs/batch` with `{ids}` (max 100) returning
`{items, not_found}`. Header `X-Internal-Api-Key`. application-service reads
`id, title, company_name, is_open, application_link` and ignores the rest.
`Is_Open` is the only gate for new Candidate activity.

Failure behavior:

| Condition | Apply | List/read | Nudge worker |
|-----------|-------|-----------|--------------|
| 404 / id in `not_found` | 404 `not_found` | row returned with `job: null`, `job_details_available: false` | skip, count an attempt |
| 401 (key mismatch) | 503, logged as configuration error | degraded as unavailable | attempt counted |
| timeout, network, 5xx, malformed | 503 `dependency_unavailable` (fail closed) | degraded, request succeeds (7.4) | attempt counted |

### 2. Referral_Count_Contract v1 (new; provider `application-service`, consumer `job-service`)

```
POST /internal/v1/referral-counts            Header: X-Internal-Api-Key
Request : {"job_ids": ["<uuid>", ...]}        1..100 ids, no extra fields
200     : {"counts": {"<uuid>": 3, "<uuid>": 0}}
401     : missing or wrong key, before any lookup
422     : empty list, more than 100 ids, bad uuid
```

Every requested id appears in `counts`; an id with no submitted application is
`0`, never omitted (11.2). The query is one grouped count over
`submission_marker_at IS NOT NULL`; it calls no other service (13.9). The
response contains integers only (11.3). Versioning: additive keys are
compatible; any removal or retype needs `/internal/v2/referral-counts`.

Consumer side, in `job-service`:

- `app/clients/referral_counts.py` gains `HttpReferralCountSource` implementing
  the existing `ReferralCountSource` protocol. It chunks ids into groups of 100,
  uses `REFERRAL_COUNT_TIMEOUT_SECONDS`, and raises
  `ReferralCountUnavailableError` on timeout, network error, 401, 5xx or an
  invalid body. A non-integer or negative value is treated as unavailable for
  that job, so job-service keeps showing `unavailable` and never a wrong number
  (11.9).
- `build_referral_count_source` accepts `http`.
  `KNOWN_REFERRAL_COUNT_SOURCE_KINDS` becomes `("unavailable", "http")`.
- New settings: `APPLICATION_SERVICE_BASE_URL` (default `http://localhost:8004`),
  `APPLICATION_INTERNAL_API_KEY` (dev default
  `local-dev-application-internal-key`, refused outside dev when the kind is
  `http`). The default `REFERRAL_COUNT_SOURCE_KIND` stays `unavailable`, so
  nothing changes until the kind is switched, and the existing job-service tests
  keep passing.

### 3. Candidate lookup contract v1 (new; provider `candidate-service`)

```
POST /internal/v1/applications/candidates/lookup     Header: X-Internal-Key
Request : {"account_identifiers": ["<uuid>", ...]}    1..100
200     : {"items": [{"account_identifier": "<uuid>", "record_id": "<uuid>",
                      "full_name": "…", "lifecycle_state": "Approved_Active"}],
           "not_found": ["<uuid>", ...]}
401     : missing or wrong key
422     : empty or more than 100
```

Matches current (`is_current`) and non-erased records by
`CandidateRecord.account_identifier`. It returns no contact field, no note, no
assessment (12.8). Router file:
`candidate-service/app/api/internal_applications.py`, mounted with
`prefix="/internal"` and guarded by the existing `require_internal_key`. Service
logic goes in a new `app/services/application_integration.py` that follows
`matching_export.py`.

### 4. Placement contract v1 (new; provider `candidate-service`)

```
POST /internal/v1/applications/placements            Header: X-Internal-Key
Request : {"account_identifier": "<uuid>", "application_id": "<uuid>",
           "actor_id": "<uuid or 'system'>", "actor_kind": "Candidate|HL_Admin|System",
           "idempotency_key": "placement:<application_id>"}
200     : {"lifecycle_state": "Placed", "already_placed": false}
404     : no current, non-erased record for that account
409     : {"current_state": "<state>"}   state is neither Approved_Active nor Placed
401     : missing or wrong key
422     : malformed body
```

Behavior in `PlacementIntegrationService.place`:

1. Lock the current record `FOR UPDATE` (as `append_override_event` does).
2. State `Placed` → 200 `already_placed: true`; no change, no timeline entry (10.3).
3. State `Approved_Active` → `LifecycleStateMachine().transition(APPROVED_ACTIVE, PLACED)`,
   persist through the same record-update path the existing approve action uses
   (so `updated_at` moves and the matching `since` export sees the change), and
   append one `TimelineEventType.PLACED` entry with `from_state`, `to_state`,
   `actor_id` and `detail = {application_id, idempotency_key}` (10.2).
4. Any other state → 409 with `current_state`; nothing changes (10.4).

`PLACED` already exists in `TimelineEventType` and in the `PERMITTED` table, so
there is no migration and no change to the state machine.

### 5. Identity contracts (consumed, unchanged)

`GET /auth/me` (Bearer; `{id, role}` parsed) and
`GET /internal/v1/accounts/{id}/contact` (`X-Internal-Api-Key`;
`{email, preferred_locale}`). 404 on contact → the nudge counts a failed attempt.

### Idempotency summary

| Operation | Key | Guard |
|-----------|-----|-------|
| Apply | `(candidate_account_id, job_id)` | unique constraint; re-select on violation |
| Self_Report / Override to the current status | status equality | returns row, writes nothing |
| Concurrent status changes | row lock | the second sees the new status; same status → no-op, else conflict |
| Move to `Stale` | status `Submitted` re-checked on the locked row | no-op when already moved |
| Needs_Attention_Flag | `needs_attention_since IS NULL` | set once per cycle |
| Nudge email | `(application_id, nudge_cycle)` | `nudge_email_sent_at`, email engine key `application-nudge:{id}:{cycle}`, handler re-verify |
| Placement_Request | `placement:{application_id}` | `placement_status`, candidate-service state check |
| Referral count read | none needed | read-only |

## Sequence / Data Flow

### Sequence 1: Apply

```mermaid
sequenceDiagram
    participant U as Candidate browser
    participant A as application-service
    participant J as job-service
    participant C as candidate-service
    U->>U: window.open("about:blank") synchronously
    U->>A: POST /candidate/applications {job_id}
    A->>A: find existing (candidate, job)
    A->>J: GET /internal/v1/jobs/{id}
    J-->>A: title, is_open, application_link
    alt no existing application
        A->>C: GET /candidates/me (caller token)
        C-->>A: lifecycle_state
        A->>A: INSERT application + timeline (one transaction)
    end
    A-->>U: 201 ApplyResult
    U->>U: tab.opener = null; tab.location = application_link
    Note over U: on any error the blank tab is closed and a message is shown
```

### Sequence 2: Sweep, nudge and stale

```mermaid
sequenceDiagram
    participant T as Trigger
    participant S as SweepService
    participant D as Database
    participant Q as LocalQueue
    participant W as Worker
    participant E as Email engine
    T->>S: tick
    S->>D: stale batch (SKIP LOCKED) -> Stale + timeline (System)
    S->>D: flag batch -> needs_attention_since
    S->>D: select due email rows
    S->>Q: enqueue NUDGE_EMAIL(id, cycle)
    Q->>W: item
    W->>W: job + contact lookups (no lock)
    W->>E: submit(application_nudge, key id:cycle)
    E-->>W: Accepted / Sent
    W->>D: lock, re-verify, set nudge_email_sent_at
```

### Sequence 3: Hired and Placed

```mermaid
sequenceDiagram
    participant U as Candidate or HL_Admin
    participant A as application-service
    participant Q as Queue / Worker
    participant C as candidate-service
    U->>A: status = Hired
    A->>A: lock row, transition, timeline, placement_status=Pending (commit)
    A->>Q: enqueue PLACEMENT (best effort)
    Q->>C: POST /internal/v1/applications/placements
    alt 200
        C-->>Q: Placed
        Q->>A: placement_status = Succeeded
    else 409
        C-->>Q: current_state
        Q->>A: placement_status = Conflict (no retry)
    else unavailable
        Q->>A: stays Pending; sweep re-enqueues after PLACEMENT_RETRY_SECONDS
    end
```

## Frontend

Follows the `lib/jobs` and `pages/` conventions. All requests go through
`@/lib/api` with the `/api/applications` base (the proxy already exists).

```
frontend/src/lib/applications/
  paths.ts                  CANDIDATE_APPLICATIONS_PATH = "/candidate/applications"
                            ADMIN_APPLICATIONS_PATH = "/admin/applications"
                            ADMIN_APPLICATION_ROUTE = "/admin/applications/:applicationId"
  schemas.ts                Zod schemas + types for the Candidate and Admin shapes
  applicationsApi.ts        axios calls
  errors.ts                 applicationErrorKey(error) -> i18n key
  useCandidateApplications.ts   list, byJob, apply, changeStatus (TanStack Query)
  useAdminApplications.ts       list, detail, override
frontend/src/components/applications/
  ApplicationStatusBadge.tsx    label + icon, never colour alone (NFR 5.2)
  ApplyButton.tsx               popup-safe apply (Sequence 1)
  ApplicationStatusActions.tsx  buttons from allowed_statuses, "I submitted" for Interested
  ApplicationTimelineList.tsx
frontend/src/pages/
  CandidateApplicationsPage.tsx
  AdminApplicationsPage.tsx
  AdminApplicationDetailPage.tsx
```

Changes to existing files:

- `CandidateJobDetailPage.tsx`: fetch `byJob`. No application → `ApplyButton`.
  Application present → status badge plus `ApplicationStatusActions`. The
  plain-text application link row stays. The doc comment about A12 is updated.
  The Apply control is not rendered when the job request fails (browsing not
  available, job no longer open) because the page already shows the error state
  instead (14.12).
- `App.tsx`: add the three routes under the existing `Candidate` and
  `HL_Admin` guards. No `Referrer` route (14.11).
- A link to the candidate's applications view from the candidate job pages and
  one to the admin applications view from `AdminPage`, following how existing
  links are rendered.
- `i18n/{en,ar,he}.json`: new `applications.*` scope: `status.<Status>` for all
  nine statuses, `apply`, `applying`, `iSubmitted`, `reactivate`, `empty`,
  list and table headings, filter labels, `override.confirm*`, `timeline.*`,
  `detailsUnavailable`, and an `applications.errors.*` set (`jobNotOpen`,
  `applyNotAvailable`, `transitionNotPermitted`, `notFound`,
  `dependencyUnavailable`, `generic`). Keys are added to all three files.
- `components/jobs` and `pages` remain unchanged otherwise.

Behaviors:

- `ApplyButton` calls `window.open("about:blank", "_blank")` first. On success
  it sets `tab.opener = null` and `tab.location.href = application_link` after
  checking the scheme is `http` or `https`. On error it closes the tab and
  shows `applications.errors.*`. If `window.open` returns `null` (blocked) it
  still records the Application and shows the link as a normal anchor with
  `target="_blank" rel="noopener noreferrer"` (14.2, 1.3, 1.8).
- Status actions are rendered from `allowed_statuses`; the Frontend holds no
  copy of the transition table. A `Stale` row shows a visible reactivation
  group (14.5).
- On a 409 the hook invalidates the query so the displayed status refreshes
  (14.8).
- Admin override opens a confirmation dialog naming the old and new status
  (14.6). Company and job titles render through the existing `BidiText`.
- Layout uses logical Tailwind utilities (`ms-*`, `text-start`) so RTL works;
  links, ids and URLs keep `dir="ltr"`.

## Email template

`backend/shared/shared/email/templates/application_nudge/{en,ar,he}.txt`, first
line subject, blank line, body, `${job_title}`, `${company_name}` and
`${applications_url}` placeholders. `application_nudge` is added to
`TEMPLATE_IDS` in `templates.py`. A missing locale fails registry construction,
which the shared tests already cover. The wording asks the candidate to update
the application status and carries no score or internal assessment.

## Wiring changes outside the feature code

- `application-service/pyproject.toml`: add `httpx>=0.28.1` (runtime; today it
  is dev only) and `hasoub-shared-notifications` with
  `[tool.uv.sources] … = { path = "../../shared", editable = true }`; refresh
  `uv.lock`.
- `application-service/Dockerfile`: switch to the `candidate-service` pattern
  (build context `backend/`, copies `shared/` and the service directory).
- `backend/.dockerignore`: remove `services/application-service` from the
  excluded list if present, as it is now a context-`backend/` service.
- `backend/shared/README.md`: update the consumer sentence to name
  `application-service` as a third consumer.
- `.github/workflows/ci.yml`: a change in `backend/shared` also checks
  `application-service` (the filter that adds `identity-service` and
  `candidate-service` gains it).
- `docker-compose.yml`: if it builds application-service, use the new context.
- `.env.example` for application-service and job-service updated with every new
  key.

## Error Handling

The error envelope is the one `job-service/app/api/errors.py` already defines
(`code`, `message`, plus `fields` for 422 and `current_status` for 409). The
application-service domain errors:

| Situation | Detection | Response | Requirement |
|-----------|-----------|----------|-------------|
| No or invalid token, Disabled account, bad internal key | `get_current_session`, `require_internal_api_key` | 401 `unauthenticated` | 12.3, 12.6, 11.7 |
| Role not allowed (incl. Referrer) | `require_role` | 403 `forbidden` | 12.2, 12.4, 12.7 |
| Candidate not `Approved_Active` or no record | candidate client result | 403 `apply_not_available` | 1.7 |
| Job id unknown | job client returns `None` | 404 `not_found` | 1.6 |
| Job not open | `JobSnapshot.is_open` false | 409 `job_not_open` | 1.5 |
| Another Candidate's application | row filter | 404 `not_found` | 4.3, 6.6 |
| Unknown application id | lookup miss | 404 `not_found` | 5.6 |
| Transition not in table | `decide` false | 409 `transition_not_permitted` with `current_status` | 3.6, 4.8 |
| Target `Stale` or unknown value | schema validator | 422 `validation_error` | 4.5, 5.5 |
| Extra or malformed field, over 100 ids | Pydantic | 422 `validation_error` | NFR 2.4, 11.8 |
| Job service, candidate service or identity unreachable on Apply or session | client `Unavailable` | 503 `dependency_unavailable`; nothing written | 13.6, 13.7, 13.8 |
| Job or candidate service unreachable on list/read | client `Unavailable` | 200 with `*_details_available: false` | 7.4, 7.12 |
| Duplicate concurrent Apply | unique violation | 200 with the winning row | 2.2 |
| Nudge email, contact or job lookup fails | worker catch | row unchanged except `nudge_email_attempts`; next tick retries | 8.10 |
| Email accepted but the sweep runs again | `nudge_email_sent_at` set | no second email | 8.4, 8.11 |
| Placement unavailable | `Unavailable` | `placement_status` stays `Pending`; retried | 10.5, 10.7 |
| Placement 409 | `Conflict` | `placement_status = Conflict`; stop | 10.8 |
| Invalid thresholds or unknown selector or default key outside dev | `check_settings` | startup fails | 8.12, NFR 2.2 |
| One row fails in a sweep batch | per-row `try` | logged, the rest continue | NFR 1.3 |

Error messages are fixed strings. httpx errors embed the request URL, so clients
never forward `str(exc)` (13.14). Logs never contain the candidate's email, the
Application_Link query string or a token (NFR 2.3): the notifier logs the
application id and cycle only, and request logging excludes the `Authorization`
header.

## Testing Strategy

Backend checks per service, from the service directory:
`uv run ruff check . && uv run ruff format --check . && uv run mypy . && uv run pytest`.
Tests that need Postgres use the existing `requires_db` marker and skip when
`DATABASE_URL` is unset. Frontend: `npm run lint && npm run format:check &&
npm run typecheck && npm run test && npm run build`.

### application-service unit tests (no database)

| Test module | Cases | Requirements |
|-------------|-------|--------------|
| `tests/services/test_transitions.py` | All 16 Self_Report pairs allowed; every other pair among the nine statuses rejected (exhaustive 9x9 matrix); no exit from a Terminal_Status for a Candidate; `Submitted -> Stale` allowed only for `System`; Admin allows any pair except to `Stale` or to self; table is data | 3.2-3.5, 4.8, 5.1, 5.3, 5.5 |
| `tests/services/test_nudges.py` | `due_actions` at 6d23h, 7d, 13d, 14d, 29d, 30d, 31d; `validate_thresholds` accepts defaults and rejects equal, descending, zero and negative values | 8.1-8.2, 8.12, 9.1 |
| `tests/core/test_config.py` | default keys refused outside dev; unknown `SWEEP_TRIGGER`, `QUEUE_KIND`, `NOTIFIER` fail; timeouts above 10 rejected | NFR 2.2, 13.5 |
| `tests/schemas/test_schemas.py` | `extra=forbid`; status `Stale` rejected on both status bodies; Candidate schemas contain none of the admin-only fields; no schema has a score field; `ReferralCountsIn` bounds | 4.5, 5.5, 6.5, 7.9, 7.10, 11.8, 12.8 |
| `tests/clients/test_job_client.py` | `httpx.MockTransport`: success; 404 to `None`; batch with `not_found`; 401; timeout; 500; malformed body; extra fields ignored; fixed error text with no URL | 13.2, 13.5, 13.14 |
| `tests/clients/test_candidate_client.py` | `/candidates/me` states and 404; lookup success, partial `not_found`, errors; placement 200, `already_placed`, 409, 404, timeout | 10.2-10.5, 13.3 |
| `tests/clients/test_identity_client.py` | session success, 401, unrecognized role, unavailable; contact success, 404 | 12.6, 13.4, 8.9 |
| `tests/worker/test_queue.py` | LocalQueue delivers items in order; one failing item does not stop the consumer; `stop` is clean | 8.14 |
| `tests/services/test_notifications.py` | message uses template `application_nudge`, the recipient's locale and key `application-nudge:{id}:{cycle}`; email failure returns a failed outcome and logs no address | 8.8, 8.9, NFR 2.3 |

### application-service service and API tests (database)

Run through `ApplicationService`, `SweepService`, the worker handler and the
FastAPI test client, with fake `JobClient`, `CandidateClient` and
`IdentityClient`, a settable `Clock`, a `ManualSweepTrigger`, a `LocalQueue` the
test drains with `join()`, and the local email sender capturing messages.

| Test module | Cases | Requirements |
|-------------|-------|--------------|
| `test_apply.py` | creates `Interested` with one timeline entry and returns the link; second call returns the same row, no second entry, `created=false`; 20 concurrent applies produce one row; job `Paused`, `Closed`, expired (`is_open=false`) → 409 and no row; unknown job → 404; ineligible candidate states (`Registered`, `Under_Review`, `Placed`, `Declined`) and no record → 403; no score is consulted | 1.1-1.10, 2.1-2.2 |
| `test_duplicate_prevention.py` | direct insert of a duplicate pair raises at the database; `Withdrawn`, `Rejected`, `Stale` rows still block a second application; the same candidate can apply to a new job id (re-post); `candidate_account_id` and `job_id` cannot be changed through any schema | 2.1, 2.3-2.6 |
| `test_job_failures.py` | job-service timeout, 5xx and malformed body on Apply → 503, no row; on list → 200 with `job_details_available=false`; candidate-service failure on Apply → 503, no row; identity failure → 503; 401 from the job peer → 503 | 1.9, 7.4, 13.6-13.8 |
| `test_self_report.py` | `Interested -> Submitted` sets `submission_marker_at`; walk a full path to `Hired`; each forbidden pair → 409 with `current_status` and no timeline row; same-status repeat → 200, no row; another candidate's application → 404; Self_Report on a `Closed` job still works (A6); terminal states reject | 3.6, 3.7, 4.1-4.9 |
| `test_concurrency.py` | two simultaneous changes → one applied, the other 409 or no-op; exactly one timeline row per applied change | 3.8 |
| `test_override.py` | admin sets any status from any status including terminal and `Stale`; `Stale` and same-status rejected; actor kind `HL_Admin`, `is_override=true`; non-admin 403; unknown id 404; override out of `Hired` leaves candidate-service untouched (no client call) | 5.1-5.9 |
| `test_timeline.py` | one entry per transition with actor, kind and `clock` timestamp; ORM update/delete raises `TimelineEntryImmutable`; admin order is ascending with a stable tie-break; Candidate history hides `actor_id` and `is_override`; other candidate's history → 404; a failed transition writes nothing | 6.1-6.7 |
| `test_views.py` | Candidate list shows only own rows ordered by `status_changed_at` desc, ignoring any `candidate_account_id` query value; one batched job request per page; admin filters (status, job, candidate, needs_attention), paging and `active_count` excluding `Stale`; `Stale` visible to admin; candidate enrichment present and degraded when the candidate lookup fails; admin and candidate schemas differ | 7.1-7.12, 12.5 |
| `test_authorization.py` | matrix over every public route x {no token, Candidate, HL_Admin, Referrer, unrecognized role, Disabled}; internal route rejects missing and wrong key before any lookup; body-supplied role or account id ignored | 12.1-12.10, 11.7 |
| `test_sweep_nudges.py` | with a settable clock: at 6d23h nothing; 7d → one email enqueued and sent; a second tick and a duplicate queue item send no second email; email failure leaves `nudge_email_sent_at` null and the next tick retries; attempts cap stops retries; 14d sets the flag once; leaving `Submitted` clears flag and cycle; admin flag filter shows it; `Interested`, `Interviewing`, `Offer` rows are never nudged | 8.1-8.5, 8.8-8.11, 8.13 |
| `test_sweep_catchup.py` | sweep down for 10 days then one run: the 7d email is sent for a 10-day-old row; a 31-day-old row becomes `Stale` with no email and no flag; run twice and concurrently (two `SweepService` instances) → one effect | 8.6, 8.7, 9.1, NFR 1.1 |
| `test_stale_reactivation.py` | 29d no change; 30d → `Stale` with a `System` timeline entry; `Stale` row not in `active_count`, visible to admin and candidate; reactivate to each of the five allowed targets; `Submitted` starts a new cycle (new email at +7d); `Interviewing` and `Offer` start none; terminal and disallowed targets rejected; `submission_marker_at` unchanged; a row moved out of `Submitted` before the sweep is not staled | 9.1-9.11 |
| `test_placement.py` | transition to `Hired` (self and override) sets `Pending` and calls the client with the right body and key; success → `Succeeded`; `already_placed` → `Succeeded`; 409 → `Conflict`, no retry on later ticks; outage keeps `Pending`, the status stays `Hired`, and the retry respects `PLACEMENT_RETRY_SECONDS`; the request is safe to repeat; other applications of the candidate are untouched | 10.1, 10.5-10.8, 10.11 |
| `test_referral_counts.py` | counts only rows with a marker; `Interested` excluded; counts survive `Stale`, `Rejected`, `Withdrawn`, `Interviewing`, `Hired`; admin jump `Interested -> Interviewing` counts (marker rule); unknown job → 0; each id present in the response; over 100 → 422; wrong key → 401; the handler makes no outbound call; property test: any random walk of transitions never lowers a job's count | 11.1-11.11, 3.9 |
| `test_migrations.py` | upgrade to head and downgrade on an empty database; constraint and index names exist | data model |

### candidate-service tests (new contracts)

`tests/api/test_internal_applications.py` and
`tests/services/test_application_integration.py`:

- Lookup returns name, record id and state for current, non-erased records;
  excludes contact fields; reports `not_found`; rejects missing and wrong key;
  rejects 0 or more than 100 ids.
- Placement from `Approved_Active` sets `Placed` and appends exactly one `placed`
  timeline entry carrying actor and application id; repeat call returns
  `already_placed` and appends nothing; each of `Registered`, `Under_Review`,
  `One_on_One_Scheduled`, `Declined` returns 409 and changes nothing; unknown or
  erased account → 404; missing key → 401; the matching `since` export sees the
  placed record.
- Contract guard: the JSON bodies in `tests/contracts/applications_lookup_v1.json`
  and `applications_placement_v1.json` equal the documented shapes above.

### job-service tests (consumer of the count contract)

- `HttpReferralCountSource` with `MockTransport`: success; zero values;
  chunking above 100 ids; 401, 500, timeout, malformed body and a negative
  value each raise `ReferralCountUnavailableError`.
- `build_referral_count_source("http")` works; an unknown kind still fails
  startup; the default kind is still `unavailable`.
- With the kind `http` and a fake source, the referrer job representation shows
  the integer; on failure it shows `unavailable` and the request still succeeds;
  candidates and admins never receive the count (existing tests stay green).

### Contract and integration testing strategy

Services never import each other, so contracts are tested from both sides with
the same JSON shapes:

1. **Provider guard tests.** Each provider keeps golden JSON for the contract it
   serves, under its own `tests/contracts/`: `application-service` for
   `referral_counts_v1`, `candidate-service` for `applications_lookup_v1` and
   `applications_placement_v1`. A test fails if the real response differs
   (field added, removed or retyped). `job-service`'s existing Job_Read_Contract
   guard stays as is.
2. **Consumer client tests.** Each consumer's client tests use a copy of the same
   golden JSON as the `MockTransport` body, labelled with the contract version
   in the file name. A breaking change therefore fails on both sides in review.
3. **Failure matrix.** Every client is exercised against 401, 404, 409 (where
   defined), timeout, 5xx and a malformed body (see the failure table above).
4. **Live-stack smoke test (opt-in).**
   `application-service/tests/integration/test_live_stack.py`, marked
   `integration` and skipped unless `APPLICATIONS_LIVE_STACK=1`. Against the
   locally running services it: signs in the seed admin and an approved
   candidate through identity-service, posts an HL job, applies, reports
   Submitted, ages the row through a test-only SQL fixture on the
   application database, runs one sweep, checks the nudge in the local email
   sink, overrides to Hired, checks the candidate becomes `Placed` through
   `/candidates/me`, and checks job-service reports the referral count for a
   referral job. It is run manually before approving the last task, not in CI.

### Frontend tests (Vitest + Testing Library, next to the component)

| Test file | Cases | Requirements |
|-----------|-------|--------------|
| `ApplyButton.test.tsx` | on click opens a blank tab first, then navigates it to the link after success; sets `opener` to null; on a 409 or 503 closes the tab, shows the localized message and never navigates; blocked popup falls back to an anchor; refuses a non-http(s) link | 1.3, 1.8, 14.2 |
| `ApplicationStatusActions.test.tsx` | buttons come from `allowed_statuses`; `Interested` shows "I submitted"; `Stale` shows the reactivation group; terminal shows none; a 409 refreshes the status | 14.3-14.5, 14.8 |
| `CandidateJobDetailPage.test.tsx` | no application → Apply; existing application → badge and actions, no Apply; job error → no Apply | 14.1, 14.3, 14.12 |
| `CandidateApplicationsPage.test.tsx` | lists status, title, company, last change; empty state; `job_details_available=false` degrades gracefully | 14.5, 7.4 |
| `AdminApplicationsPage.test.tsx` | filters call the API with the right params; Override requires the confirmation step; candidate name and link render, degrade when unavailable | 14.6, 7.11, 7.12 |
| `AdminApplicationDetailPage.test.tsx` | shows the timeline with actor kind and override marker | 14.7 |
| `i18n.test.ts` | every `applications.*` key exists in en, ar and he | 14.9 |
| `rtl.test.tsx` | the new pages render with `dir="rtl"`, use logical classes, and keep URLs `dir="ltr"` | 14.10 |
| `App.test.tsx` (route guards) | a Referrer is redirected away from the three new routes | 14.11 |
| `a11y` in each component test | buttons have accessible names; status is conveyed by text, not colour alone | NFR 5 |

## Open items and risks

1. **Candidate erasure.** `candidate-file-and-admin-notes` (done) lets a
   candidate request data deletion. This spec defines no deletion contract for
   `application-service`, so Application rows keyed by that account would
   remain. Requirement 9.10 also forbids deleting Applications. This needs a
   decision (a follow-up spec or an amendment) before production. It does not
   block local development.
2. **Dedup window.** The email engine only deduplicates inside
   `EMAIL_DEDUP_WINDOW_SECONDS` (default 600). The durable guard is
   `nudge_email_sent_at`. A crash between a successful send and recording it
   could re-send once after the window. This is accepted because the nudge is
   low-stakes and the window is configurable.
3. **Check-then-insert race on Apply.** The job may close between the check and
   the insert. Accepted under assumption A6; the contract has no reservation.
4. **Multi-replica workers.** With several replicas, two workers can handle the
   same item. The handler's re-verify and the email idempotency key absorb it.
   A real queue (SQS, `infra-baseline`) improves this.
5. **Shared-library coupling.** Adding `application-service` as a third consumer
   of `backend/shared` requires the README and CI filter updates listed above.

## Requirements Traceability

| Requirement | Design element(s) |
|-------------|-------------------|
| 1.1, 1.2 | Apply flow step 6; `application`, `application_timeline_entry`; `ApplyResult` |
| 1.3, 1.8 | `ApplyButton` popup-safe flow; Sequence 1 |
| 1.4 | Apply flow step 3 |
| 1.5 | Apply flow step 5; `job_not_open` |
| 1.6 | Apply flow step 2; `JobClient.get_job` returns `None` |
| 1.7 | Apply flow step 4; `apply_not_available`; `CandidateClient.get_own_lifecycle` |
| 1.9 | `JobClient`; no job data stored |
| 1.10 | No score anywhere in schemas or services |
| 2.1, 2.3 | `uq_application_candidate_job` |
| 2.2 | Unique-violation re-select in `apply` |
| 2.4 | Apply flow step 3; no status exclusions |
| 2.5 | Uniqueness keyed by `job_id`; job-service issues new ids on re-post |
| 2.6 | Immutable columns; no schema exposes them |
| 3.1 | `ApplicationStatus`; CHECK constraint |
| 3.2, 3.3 | `SELF_REPORT` table in `transitions.py` |
| 3.4 | `SYSTEM_RULES`; `decide(System, …)` |
| 3.5 | No `SELF_REPORT` pair has a Terminal_Status as origin |
| 3.6 | `TransitionNotPermitted` 409 |
| 3.7 | `_transition` step 7 |
| 3.8 | Row lock in `_transition` |
| 3.9 | `_transition` step 4; `SUBMISSION_STATUSES` |
| 3.10 | Only Self_Report, Override and `System` Stale paths exist |
| 4.1, 4.2, 4.6, 4.7 | `POST /candidate/applications/{id}/status`; `self_report` |
| 4.3 | Row filter by `candidate_account_id`; 404 |
| 4.4 | Same-status no-op in `_transition` |
| 4.5 | `StatusChangeIn` validator rejects `Stale` |
| 4.8 | `decide` on Terminal origins |
| 4.9 | `self_report` never consults the job |
| 5.1-5.3 | `override`; `decide(HL_ADMIN, …)` |
| 5.4, 5.5 | Same-status no-op; `StatusChangeIn` validator |
| 5.6, 5.7 | 404 on miss; `require_role(HL_ADMIN)` |
| 5.8 | No Placement call on leaving `Hired` |
| 5.9 | No create/edit/delete override routes; immutable timeline |
| 6.1, 6.3 | `_transition` single transaction |
| 6.2 | `TimelineEntryImmutable` ORM guard |
| 6.4 | `GET /admin/applications/{id}`; ordered by `(created_at, id)` |
| 6.5, 6.6 | `TimelineCandidateRead`; history route filter |
| 6.7 | Timeline columns hold ids and statuses only |
| 7.1, 7.2 | Candidate list and by-job routes |
| 7.3, 7.4 | One `get_jobs` batch per page; degraded `job: null` |
| 7.5, 7.8 | `AdminFilters`; admin list includes `Stale` |
| 7.6 | `ApplicationAdminDetail` |
| 7.7 | `AdminApplicationPage.active_count` |
| 7.9, 7.10 | Separate schemas; no score fields |
| 7.11, 7.12 | `lookup_candidates`; `candidate_details_available` |
| 8.1, 8.4, 8.11 | `SweepService` step 3; handler re-verify; `nudge_email_sent_at`; email key |
| 8.2, 8.3 | `SweepService` step 2; `_transition` step 5 |
| 8.5 | `nudge_cycle` increment on entering `Submitted` |
| 8.6, 8.7 | Sweep order (stale before flag before email) |
| 8.8, 8.9 | `EmailNudgeNotifier`; template; `IdentityClient.get_contact` |
| 8.10 | Handler failure path; `nudge_email_attempts` |
| 8.12 | `validate_thresholds`; `check_settings` |
| 8.13 | Injected `Clock` |
| 8.14 | `LocalQueue`; `build_queue`; no AWS code |
| 9.1, 9.2, 9.3 | `SweepService` step 1; locked-row re-check |
| 9.4, 9.5 | `ACTIVE` set; no status filter hides `Stale` |
| 9.6-9.8 | `SELF_REPORT` rows from `Stale`; `_transition` step 5 |
| 9.9 | No confirmation parameter on the status route |
| 9.10 | No delete path |
| 9.11 | Marker never cleared |
| 10.1 | `_transition` step 6; PLACEMENT work item |
| 10.2-10.4, 10.9 | Placement contract v1; `PlacementIntegrationService` |
| 10.5-10.8 | PLACEMENT handler; `placement_status` |
| 10.6 | Key `placement:{application_id}` |
| 10.10 | Placement response has only `lifecycle_state` and `already_placed`; public APIs unchanged |
| 10.11 | Placement touches one candidate record only |
| 11.1-11.6 | Referral_Count_Contract v1; `ReferralCountService` |
| 11.7 | `require_internal_api_key` |
| 11.8 | `ReferralCountsIn` bounds |
| 11.9 | `HttpReferralCountSource` in job-service |
| 11.10 | Route is internal only; not in the public router |
| 11.11 | Marker never cleared; property test |
| 12.1-12.4, 12.6, 12.7 | `deps.py`; router dependencies plus service re-check |
| 12.5 | Candidate row filter in the service |
| 12.8, 12.9 | Schemas; no candidate-service notes calls; Referrer has no route |
| 12.10 | Role and ids come from the session only |
| 13.1, 13.2, 13.10 | Data ownership table; clients only |
| 13.3, 13.4 | `CandidateClient`, `IdentityClient` |
| 13.5 | `app/clients/` with timeouts `<= 10` s |
| 13.6-13.8 | Failure table; fail closed on Apply |
| 13.9 | `ReferralCountService` makes no outbound call |
| 13.11, 13.12 | FastAPI OpenAPI on all new routes; separate schemas |
| 13.13 | `/internal/v1/...` paths; versioning rule per contract |
| 13.14 | Fixed error strings; never URLs or keys |
| 14.1-14.5 | `ApplyButton`, `ApplicationStatusActions`, `CandidateJobDetailPage`, `CandidateApplicationsPage` |
| 14.6, 14.7 | `AdminApplicationsPage`, `AdminApplicationDetailPage` |
| 14.8 | Query invalidation on 409 |
| 14.9, 14.10 | i18n keys in en/ar/he; logical CSS; `BidiText` |
| 14.11 | Route guards without a Referrer route |
| 14.12 | Detail page error state hides Apply |
| NFR 1.1-1.3 | Idempotency summary; per-row sweep isolation |
| NFR 2.1-2.4 | Internal-key dependency; `check_settings`; logging rules; `extra=forbid` |
| NFR 3.1 | Indexes `ix_application_candidate_changed`, `ix_application_changed` |
| NFR 3.2 | Batched sweep with per-batch commit |
| NFR 4.1, 4.2 | Local queue, local email sink, selectors by configuration |
| NFR 5.1, 5.2 | Accessible names; badge text plus icon |
