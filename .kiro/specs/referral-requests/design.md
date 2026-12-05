# Design Document

**Status:** approved (2026-12-04)

## Overview

A Referral_Request is a small state machine — `Requested` → `Sent_To_Referrer`
→ `Referred`/`Declined` — owned entirely by `application-service`, which
already owns the Candidate's pursuit of a Job. It adds two tables
(`referral_request`, `referral_request_history`), three role-scoped router
groups (Candidate, HL_Admin, Referrer), three typed-client calls to peer
services (Job_Read_Contract, Candidate_Contract, Identity contract, the last
gaining one additive HL-recipients-style call this feature already has a
precedent for), and reuses the shared transactional-email capability already
wired into this service for application nudges.

The design follows the same shape as `applications-external-flow`: a pure
transition-table module, a service layer with no FastAPI imports, typed
clients in `app/clients/`, one atomic DB write per transition, and a single
error envelope. Nothing here duplicates job-service's or candidate-service's
data beyond the identifiers this service must store to do its job.

## Architecture

**Owning service:** `application-service` (backend/services/application-service).
It owns `ReferralRequest` and `ReferralRequestHistoryEntry` end to end: schema,
Alembic migration, business logic, API.

```mermaid
flowchart LR
    subgraph FE[Frontend SPA]
        CJ[Candidate Job Detail /\nCandidate Referral Requests]
        AQ[HL_Admin Referral Queue /\nDetail]
        RQ[Referrer Referral Requests]
    end
    subgraph AS[application-service]
        API[api/referral_* routers]
        SVC[services/referral_requests.py]
        TT[services/referral_transitions.py\n(pure, data-driven)]
        DB[(referral_request\nreferral_request_history)]
        CLJ[clients/job.py]
        CLC[clients/candidate.py]
        CLI[clients/identity.py]
        EM[shared email engine]
    end
    JS[job-service\nJob_Read_Contract v1]
    CS[candidate-service\nCandidate_Contract v1]
    IS[identity-service\nIdentity contract]

    CJ -->|REST| API
    AQ -->|REST| API
    RQ -->|REST| API
    API --> SVC
    SVC --> TT
    SVC --> DB
    SVC --> CLJ --> JS
    SVC --> CLC --> CS
    SVC --> CLI --> IS
    SVC --> EM
```

### Key decisions

- **Reuse the Application machinery's shape, not its code.** A
  `ReferralRequest` is not an `Application`; it gets its own table, enums and
  transition module (`referral_transitions.py`), kept separate from
  `transitions.py` (Requirement 3 permits a strictly smaller, disjoint set of
  moves, and conflating the two tables would let an Application transition
  accidentally reuse Referral_Request rules).
- **Same clients, new methods.** `clients/job.py` and `clients/candidate.py`
  already exist in this service; this feature adds the specific read methods
  it needs (job's `source`/`posted_by`, candidate's lifecycle + full name)
  rather than new client modules.
- **One additive identity call.** `identity-service` already serves HL
  recipients (`GET /internal/v1/hl-recipients`, built for `threads`) and a
  per-account contact lookup (`GET /internal/accounts/{id}/contact`, already
  consumed by this service for nudges). Both are reused unchanged — no new
  identity contract version.
- **No new microservice, broker, or thread kind,** per steering and
  Requirement 10.9/10.10/A4.
- **Frontend reuses `ConfirmDialog`, `Page`, `DataTable`/`FilterToolbar`,
  `PageStates`, the applications module's page/hook/schema layering,** rather
  than inventing new patterns.

### Data ownership

| Data | Owner | This feature's access |
|------|-------|------------------------|
| Referral_Request, Referral_History | application-service (new) | read/write |
| Job fields (title, company, is_open, source, posted_by) | job-service | read-only, per-request, via Job_Read_Contract |
| Candidate lifecycle state, full name | candidate-service | read-only, per-request, via Candidate_Contract |
| Sessions, HL recipients, contact/locale | identity-service | read-only, via Identity contract |
| Application rows | application-service (existing, same service) | untouched — no cross-write (A5) |

No table or schema of another service is read or written directly
(Requirement 11.1).

## Components and Interfaces

### New files in `application-service`

```
app/models/referral_request.py          ReferralRequest, ReferralRequestHistoryEntry
app/models/enums.py                      + ReferralStatus, ReferralActorKind (re-exported)
app/services/referral_transitions.py     pure transition table (mirrors transitions.py)
app/services/referral_requests.py        ReferralRequestService (create/list/read/forward/decline/respond/history)
app/services/referral_notifications.py   ReferralNotifier (created / forwarded / outcome emails)
app/schemas/referral_candidate.py        Candidate request/response schemas
app/schemas/referral_admin.py            HL_Admin request/response schemas
app/schemas/referral_referrer.py         Referrer request/response schemas
app/api/candidate_referral_requests.py   Candidate router
app/api/admin_referral_requests.py       HL_Admin router
app/api/referrer_referral_requests.py    Referrer router
alembic/versions/..._referral_requests.py  one revision: both tables
```

`app/clients/job.py` and `app/clients/candidate.py` gain additional read
methods (below); `app/clients/identity.py` is unchanged (its existing
`get_hl_recipients` / `get_contact` methods — added for nudges/threads
parity — are reused as-is). `app/api/deps.py` gains
`get_referral_request_service`. `app/api/router.py` includes the three new
routers.

### Transition table (`app/services/referral_transitions.py`)

Pure module, no FastAPI, no database — same shape as `transitions.py`:

```python
class ReferralStatus(enum.StrEnum):
    REQUESTED = "Requested"
    SENT_TO_REFERRER = "Sent_To_Referrer"
    REFERRED = "Referred"
    DECLINED = "Declined"

class ReferralActorKind(enum.StrEnum):
    CANDIDATE = "Candidate"
    HL_ADMIN = "HL_Admin"
    REFERRER = "Referrer"

TERMINAL: frozenset[ReferralStatus] = frozenset({REFERRED, DECLINED})
ACTIVE: frozenset[ReferralStatus] = frozenset({REQUESTED, SENT_TO_REFERRER})

# The 5 permitted (from, to, actor) triples of Requirement 3.2 — data, not
# scattered conditionals.
TRANSITIONS: frozenset[tuple[ReferralStatus, ReferralStatus, ReferralActorKind]] = frozenset({
    (REQUESTED, SENT_TO_REFERRER, HL_ADMIN),
    (REQUESTED, DECLINED, HL_ADMIN),
    (SENT_TO_REFERRER, REFERRED, REFERRER),
    (SENT_TO_REFERRER, DECLINED, REFERRER),
    (SENT_TO_REFERRER, DECLINED, HL_ADMIN),
})

def decide(actor: ReferralActorKind, frm: ReferralStatus, to: ReferralStatus) -> bool:
    return (frm, to, actor) in TRANSITIONS

def allowed_targets(actor: ReferralActorKind, frm: ReferralStatus) -> frozenset[ReferralStatus]:
    return frozenset(to for to in ReferralStatus if decide(actor, frm, to))
```

`decide` is total over all 4×4×3 = 48 combinations (every combination not in
`TRANSITIONS` returns `False`), which is what Requirement 3.3/3.4 and the
48-combination test (13.3) exercise directly. `Candidate` is not a value of
`ReferralActorKind` for transitions — a Candidate can never reach `decide` for
a status change (3.3), enforced first by the router's `require_role` and
restated here for defense in depth.

### ReferralRequestService (`app/services/referral_requests.py`)

Single service class, one instance per request (built in `deps.py` like
`ApplicationService`), holding the DB session, the three typed clients, the
clock and the notifier. Public methods map directly to endpoints:

```python
class ReferralRequestService:
    async def create(self, session: Session, job_id: UUID, consent: bool) -> ReferralRequest: ...
    async def list_own(self, session: Session, cursor, limit) -> Page[...]: ...
    async def get_own(self, session: Session, request_id: UUID) -> ...: ...
    async def get_own_for_job(self, session: Session, job_id: UUID) -> ...: ...
    async def own_history(self, session: Session, request_id: UUID) -> list[...]: ...

    async def list_admin(self, session, filters: AdminFilters, cursor, limit) -> Page[...]: ...
    async def get_admin(self, session, request_id: UUID) -> ...: ...
    async def forward(self, session, request_id: UUID) -> ...: ...
    async def decline_admin(self, session, request_id: UUID) -> ...: ...

    async def list_referrer(self, session, status_filter, cursor, limit) -> Page[...]: ...
    async def get_referrer(self, session, request_id: UUID) -> ...: ...
    async def respond(self, session, request_id: UUID, outcome: Literal["Referred","Declined"]) -> ...: ...
```

Each write path (`create`, `forward`, `decline_admin`, `respond`) follows the
same shape as `ApplicationService.apply` / `self_report`: call peers *before*
opening the atomic write (never inside a held transaction), re-derive every
fact used for a decision from the peer response at call time (1.3, 1.4),
apply the transition and append history in one flush/commit, and translate
`IntegrityError` from the unique constraint into the right conflict (mirroring
`apply`'s `_UNIQUE_PAIR` handling). Row locking for a transition
(`SELECT ... FOR UPDATE`) resolves concurrent transitions on the same row
(3.7, 8.13) the same way `transitions.py`'s callers already serialize
concurrent Application status changes.

### Clients (`app/clients/`)

`job.py` gains a read of `source` and `posted_by` alongside the existing
`is_open`/`title`/`company_name` (the batch and single-read methods already
return the full `JobSnapshot`; `JobSnapshot` grows two fields). `candidate.py`
reuses `get_own_lifecycle` unchanged for Requirement 1.4, and gains a
single-identifier variant of the existing `lookup_candidates` batch method
(`get_candidate_summary`) for the HL_Admin detail read (6.5) and the
Referrer's full-name-only read (8.4) — both call the same lookup contract,
batched where a list is being enriched (6.7) and single where one record is
read. `identity.py` is unchanged: `get_hl_recipients()` and
`get_contact(account_id)` are already implemented for this service's nudge
notifier and are called as-is for Requirement 9.1/9.2/9.3.

All outbound calls stay in `app/clients/`, never in a router or in
`referral_requests.py` directly touching `httpx` (11.5) — the service calls
the client's typed methods only.

### API surface

Three routers, each wrapped in a `require_role(...)` dependency at the router
level (10.1), mounted under the service's existing `/api/applications` proxy
prefix (consistent with `applications-external-flow`'s mount):

| Method & path | Role | Body / query | Success | Requirements |
|---|---|---|---|---|
| `POST /candidate/referral-requests` | Candidate | `{job_id, consent_acknowledgement}` | 201 `ReferralRequestCandidateRead` | 1 |
| `GET /candidate/referral-requests` | Candidate | `cursor`, `limit` | `Page[ReferralRequestCandidateRead]` | 5.1-5.4 |
| `GET /candidate/referral-requests/by-job/{job_id}` | Candidate | none | `ReferralRequestCandidateRead`; 404 if none | 5.5 |
| `GET /candidate/referral-requests/{id}` | Candidate | none | `ReferralRequestCandidateRead` | 5.6 |
| `GET /candidate/referral-requests/{id}/history` | Candidate | none | `list[ReferralHistoryCandidateRead]` | 4.4 |
| `GET /admin/referral-requests` | HL_Admin | `status`, `job_id`, `candidate_account_id`, `created_from`, `created_to`, `cursor`, `limit` | `Page[ReferralRequestAdminListItem]` + `requested_count` | 6.1-6.4 |
| `GET /admin/referral-requests/{id}` | HL_Admin | none | `ReferralRequestAdminDetail` | 6.5 |
| `POST /admin/referral-requests/{id}/forward` | HL_Admin | `{}` | `ReferralRequestAdminDetail` | 7.1-7.5 |
| `POST /admin/referral-requests/{id}/decline` | HL_Admin | `{}` | `ReferralRequestAdminDetail` | 7.6-7.7 |
| `GET /referrer/referral-requests` | Referrer | `status`, `cursor`, `limit` | `Page[ReferralRequestReferrerRead]` | 8.1-8.3 |
| `GET /referrer/referral-requests/{id}` | Referrer | none | `ReferralRequestReferrerRead` | 8.4 |
| `POST /referrer/referral-requests/{id}/respond` | Referrer | `{outcome: "Referred"\|"Declined"}` | `ReferralRequestReferrerRead` | 8.8-8.13 |

`by-job/{job_id}` is registered before `/{id}`, as in the existing candidate
applications router. Every body is `extra="forbid"` (1.10, 7.12, 8.12, NFR
2.1). Pages use the same keyset-cursor `Page[T]` shape as applications
(`items`, `next_cursor`); the HL_Admin list additionally carries
`total_count` and `requested_count` (6.4) since that endpoint needs true
counts rather than only "has more" — computed with two `COUNT` queries
against the filtered set, acceptable at the 10k-row scale of NFR 3.1.

Router-level `require_role` enforces the broad Role gate (10.1, forbidden
before any row lookup); each service method additionally scopes its own
query by `candidate_account_id = session.account_id` or
`owning_referrer_account_id = session.account_id` (10.1, row-level), so
removing either check independently still fails the other's test. A row
outside scope and a nonexistent row return the identical `NotFound` (10.5,
4.5, 5.8, 8.7) — the same `NotFound()` used throughout this service, with no
row-dependent message.

## Data Models

### Tables (one new Alembic revision, application-service database)

```text
referral_request
  id                              uuid PK
  candidate_account_id            uuid NOT NULL
  job_id                          uuid NOT NULL
  status                          text NOT NULL         -- ReferralStatus; CHECK in (...)
  owning_referrer_account_id      uuid NULL             -- set only on forward
  created_at                      timestamptz NOT NULL
  status_changed_at               timestamptz NOT NULL  -- set on creation and every transition
  forwarded_at                    timestamptz NULL      -- set only on forward
  UNIQUE uq_referral_request_candidate_job (candidate_account_id, job_id)
  INDEX ix_referral_request_candidate_changed (candidate_account_id, status_changed_at DESC, id DESC)
  INDEX ix_referral_request_admin_changed (status_changed_at DESC, id DESC)
  INDEX ix_referral_request_referrer_forwarded
        (owning_referrer_account_id, forwarded_at DESC, id DESC)
        WHERE owning_referrer_account_id IS NOT NULL
  INDEX ix_referral_request_admin_filters (status, job_id, candidate_account_id, created_at)

referral_request_history
  id                bigserial PK                -- append order; stable tie-break
  request_id        uuid NOT NULL REFERENCES referral_request(id)
  from_status        text NULL                   -- null at creation
  to_status          text NOT NULL
  actor_id            text NOT NULL               -- account uuid (no 'system' actor in this feature)
  actor_kind          text NOT NULL               -- Candidate | HL_Admin | Referrer
  created_at          timestamptz NOT NULL
  INDEX (request_id, created_at, id)
```

Invariants:

- `uq_referral_request_candidate_job` enforces Requirement 2.1/2.5 in the
  store itself, independent of the service-layer check, across every status
  (A2 — no exception for `Declined`).
- `candidate_account_id` and `job_id` are immutable once set (ORM `set`
  listener raising on change, mirroring `Application`), backing Requirement
  2.7.
- `referral_request_history` is append-only: the ORM model raises on
  update/delete (mirroring `ApplicationTimelineEntry`), backing Requirement
  4.2. No endpoint of any Role issues an UPDATE/DELETE against it.
- A history row carries no Job field, no Candidate field, no referral link,
  no free text (4.8) — only ids, statuses, actor, timestamp.
- `owning_referrer_account_id` and `forwarded_at` are set exactly once, by
  `forward`, and are never cleared even when a later HL decline moves the
  request to `Declined` (7.7) — so a forwarded-then-declined request stays a
  Forwarded_Request.

### Schemas (role-separated, `extra="forbid"` on every input)

```python
# referral_candidate.py
class ReferralRequestCreateIn(BaseModel):     job_id: UUID; consent_acknowledgement: bool
class ReferralHistoryCandidateRead(BaseModel): to_status: ReferralStatus; actor_kind: ReferralActorKind; created_at: datetime
class ReferralRequestCandidateRead(BaseModel):
    id: UUID; job_id: UUID; status: ReferralStatus
    created_at: datetime; status_changed_at: datetime
    job_title: str | None; job_company_name: str | None; job_details_available: bool

# referral_admin.py
class ReferralRequestAdminListItem(BaseModel):
    id: UUID; job_id: UUID; candidate_account_id: UUID; status: ReferralStatus
    created_at: datetime; status_changed_at: datetime
    job_title: str | None; job_company_name: str | None; job_details_available: bool
    candidate_full_name: str | None; candidate_details_available: bool
class AdminReferralRequestPage(BaseModel):
    items: list[ReferralRequestAdminListItem]; next_cursor: str | None
    total_count: int; requested_count: int
class ReferralHistoryAdminRead(BaseModel):
    from_status: ReferralStatus | None; to_status: ReferralStatus
    actor_account_id: UUID; actor_kind: ReferralActorKind; created_at: datetime
class ReferralRequestAdminDetail(ReferralRequestAdminListItem):
    job_is_open: bool | None; job_source: str | None
    candidate_record_id: UUID | None; candidate_lifecycle_state: str | None
    history: list[ReferralHistoryAdminRead]

# referral_referrer.py
class ReferralResponseIn(BaseModel):  outcome: Literal["Referred", "Declined"]
class ReferralRequestReferrerRead(BaseModel):
    id: UUID; status: ReferralStatus; forwarded_at: datetime
    job_id: UUID; job_title: str | None; job_company_name: str | None; job_details_available: bool
    candidate_full_name: str | None; candidate_details_available: bool
```

The Candidate schema never carries `owning_referrer_account_id`, the referral
link, the Job's `posted_by`, or any HL_Admin id (5.9). The Referrer schema
never carries any Candidate field beyond `candidate_full_name`, nor any
`actor_account_id`, score, note or lifecycle value (8.14). The HL_Admin
schema never carries an admin note, one-on-one write-up, assessment, score,
or referral link (6.9).

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all
valid executions of a system — a formal statement about what the system
should do. Properties serve as the bridge between human-readable
specifications and machine-verifiable correctness guarantees.*

### Property 1: Transition table totality and exclusivity

*For any* `ReferralStatus` `frm`, `ReferralStatus` `to` and `ReferralActorKind`
`actor` drawn from all 4×4×3 = 48 combinations, `decide(actor, frm, to)` is
`True` if and only if `(frm, to, actor)` is one of the 5 triples in
`TRANSITIONS`, and applying a transition for which `decide` is `False` leaves
the stored status unchanged and appends no history entry.

**Validates: Requirements 3.2, 3.3, 3.4, 13.3**

### Property 2: Creation and every transition appends exactly one history entry

*For any* sequence of N successful transitions applied to a Referral_Request
after its creation, reading that request's history returns exactly N + 1
entries, each holding the correct previous status (absent only for the first),
new status, actor id, actor role and a Clock timestamp, and a rejected
creation or transition leaves the entry count unchanged.

**Validates: Requirements 1.2, 3.6, 4.1, 4.7, 13.4**

### Property 3: One active-or-terminal request per Candidate/Job pair

*For any* Candidate account id and Job id, at most one Referral_Request
exists for that pair at any point in time, regardless of how many creation
attempts are issued concurrently for the same pair; concurrent attempts
produce exactly one created request and every other attempt is rejected with
a conflict naming the surviving request's id and status.

**Validates: Requirements 2.1, 2.2, 2.3, 2.4, 2.5**

### Property 4: Referrer visibility is exactly the owning Referrer's forwarded set

*For any* Referrer account id and any set of Referral_Requests in any status,
the Referrer's list contains exactly the Forwarded_Requests whose stored
`owning_referrer_account_id` equals that account id, and reading or
responding to any other Referral_Request (not forwarded, forwarded to a
different Referrer, or nonexistent) yields the identical not-found result.

**Validates: Requirements 8.1, 8.6, 8.7, 10.2, 10.5**

### Property 5: Role-restricted fields never appear outside their Role

*For any* Referral_Request in any state, serializing it for a Candidate never
includes `owning_referrer_account_id`, a referral link, or any HL_Admin id;
serializing it for a Referrer never includes any Candidate field other than
the full name, nor any `actor_account_id` or history entry; serializing it
for an HL_Admin never includes an admin note, one-on-one write-up, assessment
or suitability score.

**Validates: Requirements 4.4, 4.6, 5.9, 6.9, 8.14, 8.16, 10.6, 10.8**

### Reflection on redundancy

Properties were consolidated from a larger prework set: "forward sets
owning_referrer" and "HL decline after forward keeps owning_referrer" collapse
into Property 1 plus the data-model invariant (no separate property needed,
since the transition table plus the "set once, never cleared" column
invariant already imply it). "History count after creation" and "history
count after N transitions" collapse into Property 2. "Candidate sees only own
requests" and "Referrer sees only forwarded-to-them requests" are the same
shape of property applied to two Roles; Property 4 states the Referrer case
and the Candidate case is covered by the existing row-level-filter pattern
already proven for Applications, so it is listed as an example-based
authorization test (Requirement 10's own test suite) rather than a sixth
property.

## Error Handling

Reuses the existing single error envelope
(`{"error": {"code", "message", "field", "fields"[, "current_status"]}}`) and
`app/services/errors.py` hierarchy unchanged; this feature adds no new error
type beyond a `JobNotReferralJob` and `JobNotOpenForReferral` `Conflict`
subclass (mirroring `JobNotOpen`) and reuses `TransitionNotPermitted`,
`NotFound`, `Forbidden`, `AuthenticationRequired`, `ValidationFailed`,
`DependencyUnavailable` as-is.

| Condition | Result | Requirement |
|---|---|---|
| No/invalid/expired session | 401, before any role check | 10.3 |
| Session role not permitted for the endpoint | 403, before any row-level check | 3.12, 10.4 |
| Row outside caller's scope, or nonexistent | 404, identical body/headers/code in both cases | 4.5, 5.8, 8.7, 10.5 |
| Candidate not `Approved_Active` / no candidate record | 403 `ApplyNotAvailable`-style forbidden | 1.5 |
| Job id not found | 404 | 1.6 |
| Job exists, not a Referral_Job | 409 `job_not_referral` | 1.7 |
| Job is a Referral_Job, not open | 409 `job_not_open` | 1.8 |
| Missing/invalid consent | 422, field `consent_acknowledgement` | 1.9 |
| Unrecognized body field | 422, field named | 1.10, 7.12, 8.12 |
| Duplicate request, active existing | 409 `referral_request_active`, carries id + status | 2.2 |
| Duplicate request, terminal existing | 409 `referral_request_answered`, carries id + status | 2.3 |
| Transition not in table for current status (incl. same-status, incl. terminal) | 409 `transition_not_permitted`, carries current status | 3.4, 3.8 |
| Job no longer a Referral_Job / no posted-by, during forward | 409, names which condition failed | 7.4 |
| Job not open, during forward | 409 `job_not_open` | 7.3 |
| Job_Read_Contract / Candidate_Contract / Identity timeout, unreachable, error, or malformed response | 503 `dependency_unavailable`, fails closed, no partial write | 1.14, 7.5, 11.6, 11.7, 11.8 |
| Job_Read_Contract / Candidate_Contract unavailable on a *read* (list/get) | 200, with `*_details_available: false` and the affected fields omitted | 5.7, 6.8, 8.5 |
| Email delivery failure or missing recipient | commit unaffected, failure recorded by the shared email capability's retry rules, caller still sees success | 9.10, 9.11 |

**Dependency_Unavailable vs "details unavailable".** The distinction is by
operation, not by failure kind: any write that *needs* a peer fact to decide
whether the write is allowed (create, forward) fails closed as
`Dependency_Unavailable`, leaving nothing committed. Any read that only
*enriches* an already-determined row (list/get) degrades gracefully and still
returns the row, because the Referral_Request and Referral_History rows are
this service's own data and do not require the peer to exist (5.11).

## Testing Strategy

**Unit tests** (no database): `referral_transitions.py` exhaustive
48-combination table test (Property 1), schema `extra="forbid"` tests,
notification idempotency-key construction, error-mapping tests in
`tests/api/test_errors.py` style.

**Service and API tests** (database, mirroring
`tests/services/test_transitions.py` / `test_duplicate_prevention.py` /
`test_concurrency.py` / `test_notifications.py` for Applications): creation
success and every rejection path (13.2); the 48-combination transition
assertion against real rows (13.3, Property 1); history-append and
immutability tests (13.4, Property 2); concurrency tests — 10 simultaneous
identical creates (13.2), 2 simultaneous transitions on one row (13.3) — using
the same `asyncio.gather` + separate sessions pattern as
`test_concurrency.py`; authorization tests for all three Roles including
identical not-found bodies (13.5, Property 4); field-leakage tests asserting
the absence lists in Property 5 (13.6); email policy tests per transition,
per locale, retry-dedup, and committed-on-delivery-failure (13.7, mirroring
`test_notifications.py`).

**Contract tests** (`tests/contracts/`, mirroring the existing
`job_read_contract_v1.json` style): one JSON contract fixture file per
consumed contract (`job_read_contract_v1.json` reused — no change since
`source`/`posted_by` already exist on `JobContractRead`; a new
`candidate_lookup_contract_v1.json` reused from applications-external-flow;
`identity_hl_recipients_v1.json` and `identity_contact_v1.json` reused from
threads/nudges) plus the service-side timeout/unreachable/error/malformed
cases from the table above, asserting `Dependency_Unavailable` or the
"details unavailable" marker per Requirement 11's test list (13.8).

**Frontend tests** (Vitest + Testing Library, mirroring
`ApplyButton.test.tsx` / `applications.rtl.test.tsx`): the Candidate request
control and its `ConfirmDialog` (nothing submitted before confirm); the
HL_Admin forward/decline controls enabled only for in-table statuses; the
Referrer "Mark as referred"/"Decline" controls; loading/empty/error states
via `PageStates`; nav/route-guard coverage for the three new route groups
(extending `navConfig.property.test.ts` and `access.property.test.ts`); each
page rendered in `en`/`ar`/`he` with `dir` assertions (13.9).

**Local end-to-end** (`backend/tests/e2e/referrals/test_referral_requests_e2e.py`,
using the shared `conftest.Stack` harness exactly as `threads/test_threads_e2e.py`
does): an approved Candidate requests a referral on a Referral_Job, an
HL_Admin forwards it, the owning Referrer marks it `Referred`, the Candidate's
view shows `Referred`, and the HL_Admin history shows exactly 3 entries in
ascending order (13.10). The suite skips without a local stack and fails
within 60 seconds naming the unreachable service when one is down (13.11,
13.12), per the harness's existing `require_local_stack` behavior.

### Property-based testing

PBT applies to the pure `referral_transitions.py` module (Property 1: for all
48 combinations) and is implemented with **Hypothesis** (already the PBT
library convention for this backend's Python services), each test tagged:

```python
# Feature: referral-requests, Property 1: For all (frm, to, actor) combinations,
# decide() is True iff the triple is in TRANSITIONS.
```

run for the full 48-element combination space (exhaustive enumeration via
`@pytest.mark.parametrize`, which is equivalent to and clearer than random
sampling for a finite 48-element domain — Hypothesis's `st.sampled_from` over
the three enums is used to additionally fuzz row-level service behavior in
Properties 2-5, each configured for a minimum of 100 generated cases per the
workflow's PBT configuration rule). Properties 2-5 involve the database and
peer-client mocks, so they run as Hypothesis-driven integration tests inside
the existing async test fixtures (`tests/conftest.py`), each with
`@settings(max_examples=100)`.

## Requirements Traceability

| Requirement | Design element |
|---|---|
| 1 (Candidate requests) | `ReferralRequestService.create`, `candidate_referral_requests.py`, Job/Candidate contract calls before write, `uq_referral_request_candidate_job` |
| 2 (one request per pair) | DB unique constraint + service pre-check + IntegrityError fallback (mirrors `apply`'s `_UNIQUE_PAIR` handling); Property 3 |
| 3 (lifecycle) | `referral_transitions.py` data table; Property 1; row lock on transition |
| 4 (history) | `referral_request_history` append-only table; Property 2; role-scoped history schemas |
| 5 (Candidate views) | `candidate_referral_requests.py`; `ReferralRequestCandidateRead`; details-unavailable degrade |
| 6 (HL_Admin views) | `admin_referral_requests.py`; `AdminReferralRequestPage`; batched enrichment via `get_jobs`/`lookup_candidates` |
| 7 (forward/decline) | `ReferralRequestService.forward` / `decline_admin`; Job source/open re-check at call time |
| 8 (Referrer views/respond) | `referrer_referral_requests.py`; `respond`; Property 4 |
| 9 (notifications) | `referral_notifications.py`; shared email engine; per-recipient-per-transition idempotency key `referral-request:{id}:{to_status}` |
| 10 (authZ/privacy) | router `require_role` + service row filter; identical 404; Property 5 |
| 11 (cross-service contracts) | Clients section; Error Handling table; contract tests |
| 12 (frontend) | Frontend section below |
| 13 (local operation & tests) | Testing Strategy section |

## Frontend

### Routes (extend `lib/routes/routes.ts`, `App.tsx`, `lib/nav/navConfig.ts`)

| Path | Access | Page |
|---|---|---|
| `/candidate/referral-requests` | Candidate | `CandidateReferralRequestsPage` |
| `/candidate/referral-requests/:requestId` | Candidate | `CandidateReferralRequestDetailPage` |
| `/admin/referral-requests` | HL_Admin | `AdminReferralRequestsPage` |
| `/admin/referral-requests/:requestId` | HL_Admin | `AdminReferralRequestDetailPage` |
| `/referrer/referral-requests` | Referrer | `ReferrerReferralRequestsPage` |
| `/referrer/referral-requests/:requestId` | Referrer | `ReferrerReferralRequestDetailPage` |

Added to each Role's nav section in `navConfig.ts` (next to
`candidate.applications` / `admin.applications` / `referrer.jobs`
respectively) and covered by the existing `navConfig.property.test.ts` and
`access.property.test.ts` generic assertions, extended with these new entries.
A Session whose role is not permitted sees the existing Not-authorized page,
with none of the page's content, from the existing `RouteGuard`, unchanged
(requirement 12.15 as amended 2026-12-05). Like every public route of this
service, the referral routes carry no version segment; the three role schemas
are published as separate OpenAPI components (requirement 11.10 as amended).

### Components and hooks

```
lib/referrals/paths.ts                route path constants
lib/referrals/schemas.ts               TS types mirroring the three *Read schemas
lib/referrals/referralsApi.ts          axios calls (mirrors applicationsApi.ts)
lib/referrals/useCandidateReferralRequests.ts   TanStack Query hooks (mirrors useCandidateApplications.ts)
lib/referrals/useAdminReferralRequests.ts
lib/referrals/useReferrerReferralRequests.ts
components/referrals/RequestReferralControl.tsx   button + ConfirmDialog, shown on the job detail page
components/referrals/ReferralStatusBadge.tsx      reuses components/patterns/StatusBadge.tsx styling
components/referrals/ReferralHistoryList.tsx      reuses ApplicationTimelineList.tsx's list pattern
components/referrals/ForwardDeclineControls.tsx   HL_Admin: two ConfirmDialogs
components/referrals/ReferrerResponseControls.tsx Referrer: two ConfirmDialogs
```

`RequestReferralControl` is added to `CandidateJobDetailPage` next to the
existing `ApplyButton`, gated on `lifecycle === "Approved_Active"`,
`job.referral_available`, `job.is_open`, and no existing request for the job
(12.1) — the same per-job-detail data already fetched for `ApplyButton`.
Each confirm action uses the existing `ConfirmDialog` (Base UI
`AlertDialog`-backed), which already traps focus, closes on Escape and
returns focus to the trigger (12.19), satisfying Requirement 12.4's disable-
while-in-flight behavior via the dialog's existing busy-state pattern already
used by `ApplyButton`.

Lists use `components/patterns/DataTable.tsx` (HL_Admin, with
`FilterToolbar.tsx` for the status/job/candidate/date filters) and a simple
list for Candidate/Referrer, both driving `PageStates.tsx` for
loading/empty/error, exactly as `AdminApplicationsPage` /
`CandidateApplicationsPage` already do. `BidiText.tsx` wraps Job titles,
company names and the Candidate's full name wherever they appear next to
fixed UI chrome (12.17), reusing the existing component already used on job
and candidate pages.

### i18n

New keys under a `referrals` namespace added to `en.json`, `ar.json`,
`he.json` with the identical key set in all three (12.16): status labels
(`Requested` rendered as "With HL" per A1 for the Candidate view only, its
own key `referrals.status.requestedCandidate`; the raw status label
`referrals.status.requested` for HL_Admin/Referrer views), confirmation
dialog copy for request/forward/decline/respond, empty/error states, and
filter labels. RTL rendering for `ar`/`he` is inherited from the existing
`dir` toggle on `<html>`; no new direction logic is introduced.

## Wiring changes outside the feature's own files

- `app/clients/job.py`: `JobSnapshot` gains `source: str`, `posted_by: UUID`;
  `_JobRead` gains matching fields (additive, already present on
  `JobContractRead` — no job-service change needed).
- `app/clients/candidate.py`: add `get_candidate_summary(account_id)` calling
  the existing lookup contract with a single id (no candidate-service change
  needed — the lookup contract already accepts 1-100 ids).
- `app/api/router.py`: include the three new routers.
- `app/api/deps.py`: add `get_referral_request_service`.
- Frontend `App.tsx`, `lib/routes/routes.ts`, `lib/nav/navConfig.ts`,
  `i18n/{en,ar,he}.json`: six new route entries, three new nav entries, new
  i18n namespace, as above.
- No change to `job-service`, `candidate-service`, or `identity-service` code
  — every contract call uses an endpoint and field set that already exists.
