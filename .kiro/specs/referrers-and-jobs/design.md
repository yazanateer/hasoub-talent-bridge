# Design Document

**Status:** approved (2026-11-14)

## Overview

This design implements `referrers-and-jobs` (spec 7) across two services:

- **`identity-service`** gains the Referrer approval layer: the
  `Referrer_Profile`, the `Approval_State` machine, the HL_Admin approval queue
  with approve and decline, the approval Notification, and two internal read
  contracts (`Referrer_Standing`, single and batch).
- **`job-service`** gets its first domain: the `Job` model, HL-posted and
  referral job flows, the `Job_Transition_Table` and `Job_Status_History`,
  expiry, the HL_Admin / Referrer / Candidate job APIs, the internal
  `Job_Read_Contract`, and the `Referral_Count_Source` seam.
- **`candidate-service`** has **no production change**. `job-service` consumes
  its existing `GET /candidates/me`. A provider-side contract test is added
  there (test only).
- **`shared`** gains two email templates (`referrer_approved`,
  `referrer_declined`) in three locales. No domain code moves into `shared`.
- **Frontend** gains Referrer, HL_Admin and Candidate pages, hooks and i18n
  keys. No new frontend dependency.

Every authorization rule is a router-level role dependency plus an independent
service-layer row-level rule. Every Approval_State and Job_Status transition is
a row in a data table and writes one history or audit entry with actor and
timestamp in the same transaction.

### Design decisions

These are choices the requirements leave open. Each is called out where it is
used and should be confirmed at design review.

| # | Decision | Rationale |
|---|----------|-----------|
| D1 | **Expiry sweep** (Open Question 14): a job-service-owned in-process interval trigger started from the FastAPI `lifespan`, selected by `EXPIRY_SWEEP_TRIGGER` (`local` / `disabled`). No new service, queue or scheduler. | Mirrors candidate-service's `ReminderTrigger`. The sweep is idempotent and uses `FOR UPDATE SKIP LOCKED`, so several replicas are safe. A cloud trigger is added behind the same interface by `infra-baseline`. See [Expiry sweep](#expiry-sweep-open-question-14). |
| D2 | `job-service` resolves the caller with the **existing** `GET /auth/me` on identity-service, and reads the caller's own lifecycle with the **existing** `GET /candidates/me` on candidate-service, forwarding the caller's bearer token. | Reuses published contracts (Requirements 17.5, 17.6). The candidate client parses only `lifecycle_state` and discards the rest of the body. |
| D3 | New internal contracts are **versioned** under `/internal/v1/...` and use the identity convention: header `X-Internal-Api-Key`, constant-time compare, dev placeholder refused outside `APP_ENV=dev`. | tech.md asks for versioned HTTP APIs between services. Existing unversioned `/internal/accounts/...` is untouched. |
| D4 | A **batch** standing endpoint (`POST /internal/v1/referrers/standings`) exists next to the single read. | Requirement 14.4 needs names for up to 100 jobs per admin list page. One call replaces N calls. |
| D5 | **All** `/referrer/jobs*` endpoints, reads included, require an `Approved` standing. | Requirement 16.2 grants reads to the approved Referrer. One rule is easier to test and explain than a read/write split. |
| D6 | **Keyset (cursor) pagination** on every list: opaque cursor over `(created_at, id)`, no totals. | Stable under inserts, no total to leak (Requirement 11.5), matches the cursor shape in spec 10's draft contract. |
| D7 | Admin and Referrer job representations carry a server-computed `allowed_transitions` list. The frontend renders controls from it. | One source of truth for the `Job_Transition_Table` (Requirement 18.6); no table copy in TypeScript. |
| D8 | An edit that changes nothing is **accepted** and returns the job unchanged: no Revision bump, no audit entry. An edit is rejected for expiry only when the submitted `expiry_date` **differs** from the stored one and is earlier than today. | "Applied" edits bump Revision (Requirement 10.3). A full-form resubmit of an already-past, not-yet-swept date should not fail on a field the user did not change. |
| D9 | Skills live in a child table `job_skill` with a unique `(job_id, name_key)`. | The case-insensitive uniqueness across both lists (Requirement 7.4) holds at the database level, and skill text filters become a plain `EXISTS`. |
| D10 | The job edit audit stores **field names only**, never values. | Satisfies Requirement 10.5 for the description and avoids a second copy of job text. |
| D11 | `job_status_history` is made immutable by a Postgres trigger in the Alembic revision, in addition to having no update or delete code path. | Requirement 8.11 is then enforced below the application. |
| D12 | The approval Notification reuses the existing `TOKEN_NOTIFIER` selector and shared `DeliveryEngine`. No new identity setting. | candidate-service already reuses one selector for several notifiers. |
| D13 | The `Job_Read_Contract` JSON Schema and example fixtures are **owned by job-service** under `tests/contract/fixtures/`. Consumers vendor a copy. | `backend/shared` must not hold another service's domain schemas (structure.md). |
| D14 | Spec 10 (`matching-and-scoring`) drafted a provisional job contract (`GET /jobs?status=Open...`, `version`, `remote`). This design's `Job_Read_Contract` is authoritative. Spec 10's `HttpJobClient` must adapt. The mapping is in [Reconciliation with spec 10](#reconciliation-with-spec-10). | Requirement 12 fixes the shape (internal key, `Revision`, boolean remote). Spec 10 is not edited here. |
| D15 | Concurrency (Requirements 3.7, 8.9) uses a row lock (`SELECT ... FOR UPDATE`) and re-checks the transition table inside the transaction. The loser gets the standard conflict result naming the current state. | Same pattern as candidate-service's lifecycle writes. |
| D16 | Validation errors list **all** offending fields in a `fields` array (plus `field` for the first). Identity's current handler reports only the first, so its handler gains the array. | Requirements 1.4, 2.5 and 7.8 say "each offending field". |

### New dependencies

| Service | Dependency | Kind | Why |
|---------|-----------|------|-----|
| job-service | `httpx` | runtime (currently dev only) | Typed clients in `app/clients/` (identity, candidate). Already used the same way in candidate-service. |
| job-service | `hypothesis>=6.170.1` | dev | Property-based tests. Same version identity-service already uses. |
| identity-service, candidate-service, frontend | none | | |

Licences are permissive (BSD/MPL-2.0 for hypothesis; BSD for httpx). No AGPL.

## Architecture

### Ownership and data

| Concern | Owning service | Notes |
|---------|----------------|-------|
| Accounts, Roles, Account_State, `/auth/me` Session | identity-service | existing (spec 1) |
| `Referrer_Profile`, `Approval_State`, decline message, approval Audit_Log entries | identity-service | new table `referrer_profile`; Audit_Log is the existing `audit_log` table |
| `Referrer_Standing` (derived read model) | identity-service | computed per request, never stored |
| `Job`, skills, `Job_Status_History`, job edit audit | job-service | new tables |
| Candidate lifecycle state | candidate-service | read-only consumption via `GET /candidates/me` |
| `Referral_Count` | application-service (spec 8) | not stored or computed here |

Neither service holds a copy of the other's data as canonical data.
`job.posted_by` is an opaque account UUID with no foreign key and no Referrer
name or approval state beside it (Requirement 17.4).

### Component view

```mermaid
flowchart LR
    FE[Frontend SPA]
    subgraph ID[identity-service :8001]
        IDR[referrers / admin_referrers routers]
        IDI[internal_referrers router<br/>/internal/v1/referrers]
        IDS[ReferrerService + approval table]
        IDDB[(identity DB<br/>referrer_profile, audit_log, account)]
    end
    subgraph JB[job-service :8003]
        JBR[admin / referrer / candidate job routers]
        JBI[internal_jobs router<br/>/internal/v1/jobs]
        JBS[Job services + transition table]
        JBX[ExpirySweeper]
        JBDB[(job DB<br/>job, job_skill, job_status_history, job_edit_audit)]
        JBC[clients: identity, candidate, referral_counts]
    end
    subgraph CD[candidate-service :8002]
        CDM[GET /candidates/me]
    end
    APP[application-service<br/>spec 8, future]
    MAT[ai-matching-service<br/>spec 10]
    FE -->|/api/identity| IDR
    FE -->|/api/jobs| JBR
    IDR --> IDS --> IDDB
    IDI --> IDS
    JBR --> JBS --> JBDB
    JBI --> JBS
    JBX --> JBS
    JBS --> JBC
    JBC -->|GET /auth/me, bearer| IDR
    JBC -->|GET /internal/v1/referrers/..., X-Internal-Api-Key| IDI
    JBC -->|GET /candidates/me, bearer| CDM
    JBC -.->|Referral_Count_Source, unavailable until spec 8| APP
    MAT -.->|Job_Read_Contract| JBI
    APP -.->|Job_Read_Contract| JBI
```

Solid arrows exist after this spec. Dashed arrows are future consumers.

### Referral job creation (fail-closed path)

```mermaid
sequenceDiagram
    participant FE as Frontend
    participant JR as job-service router
    participant JS as ReferrerJobService
    participant IC as IdentityClient
    participant ID as identity-service
    participant DB as job DB
    FE->>JR: POST /referrer/jobs (bearer, JobCreateIn)
    JR->>IC: resolve_session(token)
    IC->>ID: GET /auth/me
    ID-->>IC: {id, role}
    IC-->>JR: Session
    JR->>JR: require_role(Referrer) else 403
    JR->>JS: create(session, body)
    JS->>IC: get_standing(session.account_id)
    IC->>ID: GET /internal/v1/referrers/{id}/standing
    ID-->>IC: {approval_state}
    alt not Approved
        JS-->>JR: Forbidden(referrer_not_approved), no write
    else identity timeout, unreachable, bad body
        JS-->>JR: DependencyUnavailable (503), no write
    else Approved
        JS->>DB: insert job + skills + history(Created) in one transaction
        JS-->>JR: JobReferrerRead
    end
```

### Failure behavior: fail closed or degrade

| Dependency | Used by | On timeout, unreachable, unexpected body | Spec |
|------------|---------|------------------------------------------|------|
| identity `GET /auth/me` | every authenticated job-service endpoint | **Fail closed**: 503 `dependency_unavailable`. 401 from identity becomes 401. | 6.3, 17.5 |
| identity standing (single) | every `/referrer/jobs*` endpoint | **Fail closed**: 503, no read, no write. | 6.3, D5 |
| identity standing (batch) | admin list, referrer names only | **Degrade**: list returned with `referrer = null`; request succeeds. | 14.4 |
| candidate `GET /candidates/me` | candidate list and detail | **Fail closed**: 503, no jobs returned. | 15.4 |
| `Referral_Count_Source` | referrer job reads | **Degrade**: `referral_count = {available: false}`; request succeeds. | 13.4 |
| job-service DB | everything | 503 via the readiness path and unhandled-error handler | n/a |
| notification delivery (identity) | approve, decline | **Degrade**: state, message and audit entry stay committed; failure logged. | 4.8 |
| Job_Read_Contract | none outbound | The contract calls no other service. | 12.10 |

## Components and Interfaces

### identity-service

New and changed files, per structure.md:

```
backend/services/identity-service/
├── alembic/versions/20261114_1200_0005_referrer_profile.py   # revision 0005_referrer_profile
├── app/
│   ├── api/
│   │   ├── referrers.py            # /referrers/me/profile (Referrer)
│   │   ├── admin_referrers.py      # /admin/referrers/... (HL_Admin)
│   │   ├── internal_referrers.py   # /internal/v1/referrers/... (key)
│   │   ├── router.py               # include the three routers
│   │   └── errors.py               # add `fields` array and `current_state`
│   ├── models/
│   │   ├── enums.py                # + ApprovalState
│   │   └── referrer_profile.py
│   ├── schemas/
│   │   ├── referrer.py             # ReferrerProfileIn / Self / Admin, DeclineIn
│   │   ├── referrer_standing.py    # ReferrerStandingRead, batch in/out
│   │   └── errors.py               # + fields, current_state
│   └── services/
│       ├── referrer_approval.py    # transition table as data (pure)
│       ├── referrers.py            # ReferrerService
│       ├── referrer_standing.py    # pure mapper account+profile -> standing
│       ├── referrer_notifications.py
│       ├── audit.py                # + action constants
│       └── errors.py               # + ProfileAlreadyExists, ProfileNotEditable, ApprovalTransitionNotPermitted
└── tests/ (mirrors app/; see Testing Strategy)
```

#### Endpoints

| Method and path | Role / auth | Success | Errors |
|-----------------|-------------|---------|--------|
| `POST /referrers/me/profile` | `Referrer` | 201 `ReferrerProfileSelf` | 401, 403, 409 `profile_exists`, 422 |
| `GET /referrers/me/profile` | `Referrer` | 200 `ReferrerProfileSelf` | 401, 403, 404 (no profile) |
| `PUT /referrers/me/profile` | `Referrer` | 200 `ReferrerProfileSelf` | 401, 403, 404, 409 `profile_not_editable`, 422 |
| `GET /admin/referrers/queue` | `HL_Admin` | 200 `list[ReferrerProfileAdmin]` | 401, 403 |
| `GET /admin/referrers/{account_id}` | `HL_Admin` | 200 `ReferrerProfileAdmin` | 401, 403, 404 |
| `POST /admin/referrers/{account_id}/approve` | `HL_Admin` | 200 `ReferrerProfileAdmin` | 401, 403, 404, 409 `approval_transition_not_permitted` |
| `POST /admin/referrers/{account_id}/decline` body `ReferrerDeclineIn` | `HL_Admin` | 200 `ReferrerProfileAdmin` | 401, 403, 404, 409, 422 |
| `GET /internal/v1/referrers/{account_id}/standing` | `X-Internal-Api-Key` | 200 `ReferrerStandingRead` | 401, 404 |
| `POST /internal/v1/referrers/standings` body `{account_ids: [uuid, ...<=100]}` | `X-Internal-Api-Key` | 200 `ReferrerStandingBatchRead` | 401, 422 |

Self routes accept no account id, so a Referrer cannot name another profile
(Requirement 2.2). The queue is not paginated: it is the set of
`Pending_Approval` profiles (Requirement 4.1 says "every").

`/internal/...` is never routed publicly (production ingress is chosen in
`infra-baseline`). The key dependency is the existing
`require_internal_api_key` and `IDENTITY_INTERNAL_API_KEY`. It runs as a
route dependency, before the handler body, so a wrong key triggers no lookup
(Requirement 5.6).

#### Schemas (distinct per audience)

```python
class ReferrerProfileIn(BaseModel):          # create and update body
    model_config = ConfigDict(extra="forbid")
    full_name: str          # trimmed, 1..200
    company_name: str       # trimmed, 1..200
    job_title: str          # trimmed, 1..150
    profile_url: str | None # http/https, <=2048, original string kept

class ReferrerProfileSelf(BaseModel):        # the Referrer's own view
    full_name: str; company_name: str; job_title: str; profile_url: str | None
    approval_state: ApprovalState
    decline_message: str | None              # set only when Declined (validator)
    created_at: datetime; updated_at: datetime

class ReferrerProfileAdmin(BaseModel):       # HL_Admin view
    account_id: UUID; email: str             # Account email, joined, not stored on the profile
    full_name: str; company_name: str; job_title: str; profile_url: str | None
    approval_state: ApprovalState
    decline_message: str | None
    created_at: datetime; decided_at: datetime | None; decided_by: UUID | None

class ReferrerDeclineIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: str                             # trimmed, 1..2000

class ReferrerStandingRead(BaseModel):       # internal contract, v1
    account_id: UUID
    role: Role                               # always "Referrer"
    approval_state: ApprovalState | None     # None: Referrer with no profile
    full_name: str | None
    company_name: str | None

class ReferrerStandingBatchRead(BaseModel):
    items: list[ReferrerStandingRead]
    not_found: list[UUID]                    # unknown ids or non-Referrer accounts
```

`ReferrerStandingRead` has no field that can carry a credential, token or the
decline message (Requirement 5.7). The URL validator is a small local function
(`urlsplit`, scheme in `{http, https}`, non-empty host, no whitespace, length)
that keeps the original string; it does not use `AnyHttpUrl`, which normalizes
the value and would break the round trip.

#### Approval transition table (data)

```python
# app/services/referrer_approval.py (pure; no FastAPI, no database)
class ApprovalAction(StrEnum): APPROVE = "approve"; DECLINE = "decline"

APPROVAL_TRANSITIONS: Mapping[tuple[ApprovalState, ApprovalAction], ApprovalState] = {
    (PENDING_APPROVAL, APPROVE): APPROVED,
    (PENDING_APPROVAL, DECLINE): DECLINED,
}
def next_state(current: ApprovalState, action: ApprovalAction) -> ApprovalState:
    """Return the resulting state or raise ApprovalTransitionNotPermitted(current)."""
```

`Approved` and `Declined` never appear as a source, so they are terminal.
Profile edits are allowed only in `Pending_Approval`:
`EDITABLE_STATES = frozenset({PENDING_APPROVAL})`.

#### Service signatures

```python
class ReferrerService:
    def __init__(self, db: AsyncSession, notifier: ReferrerNotifier, clock: Clock = utcnow) -> None: ...
    async def submit_profile(self, *, session: Session, body: ReferrerProfileIn) -> ReferrerProfile: ...
    async def read_own(self, *, session: Session) -> ReferrerProfile: ...      # NotFound if none
    async def update_own(self, *, session: Session, body: ReferrerProfileIn) -> ReferrerProfile: ...
    async def approval_queue(self, *, actor: Session) -> list[ReferrerProfileAdmin]: ...
    async def read_for_admin(self, *, actor: Session, account_id: UUID) -> ReferrerProfileAdmin: ...
    async def approve(self, *, actor: Session, account_id: UUID) -> ReferrerProfileAdmin: ...
    async def decline(self, *, actor: Session, account_id: UUID, message: str) -> ReferrerProfileAdmin: ...
    async def standing(self, *, account_id: UUID) -> ReferrerStandingRead: ...          # NotFound
    async def standings(self, *, account_ids: Sequence[UUID]) -> ReferrerStandingBatchRead: ...
```

Behavior:

- Every method re-checks `session.role` (`Referrer` for self methods,
  `HL_Admin` for admin methods) independently of the router.
- `submit_profile` inserts the profile and one `audit_log` row
  (`referrer.profile_created`, `before=null`, `after={"approval_state":
  "Pending_Approval"}`) in one transaction. A primary-key collision becomes
  `ProfileAlreadyExists` (409), so a second submission never creates a second
  row.
- `update_own` locks the row, rejects with `ProfileNotEditable(current_state)`
  unless `Pending_Approval`, applies the trimmed values and appends
  `referrer.profile_updated` with `after={"changed_fields": [...]}` (names only).
- `approve` and `decline` lock the row (`FOR UPDATE`), call `next_state`, set
  `approval_state`, `decided_at`, `decided_by` (and `decline_message` on
  decline), append one `referrer.approval_changed` audit row with
  `before={"approval_state": "Pending_Approval"}` and
  `after={"approval_state": "<new>"}`, commit, and only then call the notifier.
  Notifier errors are caught and logged without the message text.
- `approval_queue` orders by `created_at ASC, account_id ASC`. `created_at` is
  the time the profile entered `Pending_Approval`: it is the only entry state
  and edits do not change it.
- `standing` and `standings` call the pure mapper
  `standing_from(account: Account | None, profile: ReferrerProfile | None) ->
  ReferrerStandingRead | None`. `None` (unknown id, or `account.role !=
  Referrer`) becomes 404 or a `not_found` entry. The mapper does not look at
  `account_state`, so a Disabled Referrer still reports its approval state
  (Requirement 5.8); `job-service` blocks that account through `/auth/me`
  returning 401.

#### Approval notification

`ReferrerNotifier` is a Protocol with `notify_decision(account_id, state,
decline_message)`. Two implementations, selected by the existing
`TOKEN_NOTIFIER`:

- `LoggingReferrerNotifier` logs the intent and the message length only.
- `EmailReferrerNotifier` resolves the Account's email and `preferred_locale`
  from the same database (no HTTP, the account is owned here) and submits a
  `PreparedMessage` to the shared `DeliveryEngine` with template
  `referrer_approved` (data: `jobs_url`) or `referrer_declined` (data:
  `decline_message`), idempotency key `referrer-decision:{account_id}`.
  `build_token_notifier` is refactored only enough to build one `DeliveryEngine`
  and hand it to both notifiers.

New shared templates: `backend/shared/shared/email/templates/referrer_approved/{en,ar,he}.txt`
and `referrer_declined/{en,ar,he}.txt`, registered in `TEMPLATE_IDS`. The
existing shared conformance test then checks placeholder completeness in all
three locales.

### job-service

```
backend/services/job-service/
├── alembic/versions/20261114_1210_0002_job_tables.py          # revision 0002_job_tables
├── app/
│   ├── main.py                     # create_app(): clients, sweeper, handlers, lifespan
│   ├── api/
│   │   ├── deps.py                 # session, role, internal key, services, clock
│   │   ├── errors.py               # one envelope (as candidate-service)
│   │   ├── router.py
│   │   ├── admin_jobs.py           # HL_Admin
│   │   ├── referrer_jobs.py        # Referrer (approved)
│   │   ├── candidate_jobs.py       # Candidate (Approved_Active)
│   │   └── internal_jobs.py        # Job_Read_Contract, /internal/v1/jobs
│   ├── clients/
│   │   ├── identity.py             # IdentityClient: resolve_session, get_standing, get_standings
│   │   ├── candidate.py            # CandidateClient: get_own_lifecycle
│   │   └── referral_counts.py      # ReferralCountSource Protocol + UnavailableReferralCountSource
│   ├── core/
│   │   ├── config.py               # Settings + startup checks
│   │   └── clock.py                # Clock = Callable[[], datetime]; utcnow
│   ├── models/
│   │   ├── enums.py                # Role, JobStatus, JobSource, EmploymentType, Seniority, JobReason, SkillKind
│   │   ├── job.py
│   │   ├── job_skill.py
│   │   ├── job_status_history.py
│   │   └── job_edit_audit.py
│   ├── schemas/
│   │   ├── common.py               # Page[T], SalaryRange, ReferralCountRead
│   │   ├── job_input.py            # JobCreateIn, JobPatchIn, JobStatusChangeIn
│   │   ├── job_admin.py            # JobAdminListItem, JobAdminDetail, JobStatusHistoryEntry
│   │   ├── job_referrer.py         # JobReferrerRead
│   │   ├── job_candidate.py        # JobCandidateRead
│   │   ├── job_contract.py         # JobContractRead, JobContractBatchRead
│   │   └── errors.py
│   └── services/
│       ├── session.py              # Role mirror + Session (account_id, role)
│       ├── errors.py
│       ├── job_rules.py            # pure: validate_job_fields, normalize, is_open, JobScope
│       ├── job_transitions.py      # Job_Transition_Table as data + decision functions
│       ├── job_access.py           # pure decisions: referral write gate, browsing gate, count mapping
│       ├── jobs.py                 # JobService: create, patch, change_status, history
│       ├── job_queries.py          # JobQueryService: scoped list/read, cursors
│       ├── referrer_jobs.py        # ReferrerJobService
│       ├── candidate_jobs.py       # CandidateJobService
│       ├── admin_jobs.py           # AdminJobService
│       ├── contract_jobs.py        # ContractJobService
│       ├── expiry.py               # ExpiryService.run_once
│       └── expiry_trigger.py       # ExpiryTrigger Protocol, Local, Manual
└── tests/ (mirrors app/)
```

#### Public endpoints

The frontend reaches job-service as `/api/jobs/...`, which the dev proxy
strips to the paths below.

| Method and path | Role | Success | Errors |
|-----------------|------|---------|--------|
| `POST /admin/jobs` | `HL_Admin` | 201 `JobAdminDetail` | 401, 403, 422 |
| `GET /admin/jobs?source=&status=&q=&limit=&cursor=` | `HL_Admin` | 200 `Page[JobAdminListItem]` | 401, 403, 422 |
| `GET /admin/jobs/{job_id}` | `HL_Admin` | 200 `JobAdminDetail` (with history) | 401, 403, 404 |
| `PATCH /admin/jobs/{job_id}` | `HL_Admin` | 200 `JobAdminDetail` | 401, 403, 404, 409 `job_closed`, 422 |
| `POST /admin/jobs/{job_id}/status` body `{status}` | `HL_Admin` | 200 `JobAdminDetail` | 401, 403, 404, 409 `transition_not_permitted`, 422 |
| `GET /admin/jobs/{job_id}/history` | `HL_Admin` | 200 `list[JobStatusHistoryEntry]` | 401, 403, 404 |
| `POST /referrer/jobs` | `Referrer`, approved | 201 `JobReferrerRead` | 401, 403 (`forbidden`, `referrer_not_approved`), 422, 503 |
| `GET /referrer/jobs?limit=&cursor=` | `Referrer`, approved | 200 `Page[JobReferrerRead]` | 401, 403, 503 |
| `GET /referrer/jobs/{job_id}` | `Referrer`, approved | 200 `JobReferrerRead` | 401, 403, 404, 503 |
| `PATCH /referrer/jobs/{job_id}` | `Referrer`, approved | 200 `JobReferrerRead` | 401, 403, 404, 409, 422, 503 |
| `POST /referrer/jobs/{job_id}/status` | `Referrer`, approved | 200 `JobReferrerRead` | 401, 403, 404, 409, 422, 503 |
| `GET /referrer/jobs/{job_id}/history` | `Referrer`, approved | 200 `list[JobStatusHistoryEntry]` | 401, 403, 404, 503 |
| `GET /candidate/jobs?source=&employment_type=&seniority=&is_remote=&q=&limit=&cursor=` | `Candidate`, `Approved_Active` | 200 `Page[JobCandidateRead]` | 401, 403 (`browsing_not_available`), 422, 503 |
| `GET /candidate/jobs/{job_id}` | `Candidate`, `Approved_Active` | 200 `JobCandidateRead` | 401, 403, 404, 503 |

List page size: default 20, maximum 100 (values above 100 are rejected with
422 on `limit`). The referrer and candidate list endpoints expose **no**
`posted_by` or `is_open` parameter, so no filter can widen the row scope.
`PUT`, `PATCH` and `DELETE` on a `/history` path are not routed; FastAPI
answers 405 (Requirement 8.11).

#### Internal endpoints: Job_Read_Contract (v1)

| Method and path | Auth | Success | Errors |
|-----------------|------|---------|--------|
| `GET /internal/v1/jobs/{job_id}` | `X-Internal-Api-Key` | 200 `JobContractRead` | 401, 404 |
| `POST /internal/v1/jobs/batch` body `{ids: [uuid, ...<=100]}` | key | 200 `JobContractBatchRead` | 401, 422 |
| `GET /internal/v1/jobs?status=&source=&is_open=&posted_by=&limit=&cursor=` | key | 200 `Page[JobContractRead]` | 401, 422 |

Batch is `POST` only because it carries a body; it is read-only and
idempotent. The key dependency runs before the handler (Requirement 12.1).

#### Schemas

```python
class SalaryRange(BaseModel):
    minimum: int; maximum: int; currency: str          # int >= 0, min <= max, ^[A-Z]{3}$

class JobCreateIn(BaseModel):                          # POST /admin/jobs and /referrer/jobs
    model_config = ConfigDict(extra="forbid")          # unknown field -> 422 (10.6); no source / posted_by field exists (7.10)
    title: str; company_name: str
    location: str = ""; is_remote: bool = False
    employment_type: EmploymentType; seniority: Seniority
    description: str
    required_skills: list[str] = []; nice_to_have_skills: list[str] = []
    salary: SalaryRange | None = None
    application_link: str                              # http/https, <=2048, original string kept
    expiry_date: date

class JobPatchIn(BaseModel):                           # every field optional; extra="forbid"; at least one field
    ...                                                # `salary: null` removes the range; presence tracked with model_fields_set

class JobStatusChangeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: JobStatus                                  # the target status

class JobStatusHistoryEntry(BaseModel):
    id: int; from_status: JobStatus | None; to_status: JobStatus
    actor_id: UUID; actor_is_system: bool; reason: JobReason; created_at: datetime

class ReferralCountRead(BaseModel):                    # count is None iff available is False
    available: bool; count: int | None
```

Per-audience responses are separate classes, never one class with blanked
fields (Requirement 16.8):

| Class | Audience | Fields |
|-------|----------|--------|
| `JobAdminListItem` | HL_Admin list | `id, title, company_name, source, status, is_open, posted_by, expiry_date, created_at, revision, referrer: {full_name, company_name} \| None` |
| `JobAdminDetail` | HL_Admin | all Job_Fields, `status, is_open, revision, created_at, updated_at, closed_reason, closed_at, allowed_transitions, history: list[JobStatusHistoryEntry]`. No count, candidate or score field. |
| `JobReferrerRead` | owning Referrer | Job_Fields, `status, expiry_date, is_open, revision, created_at, updated_at, allowed_transitions, referral_count: ReferralCountRead`. No candidate field. |
| `JobCandidateRead` | approved Candidate | `id, title, company_name, location, is_remote, employment_type, seniority, description, required_skills, nice_to_have_skills, salary, application_link, source, expiry_date, referral_available: bool`. No `posted_by`, referrer data, history, count, audit, score or band. |
| `JobContractRead` | internal consumers | see [Job_Read_Contract shape](#job_read_contract-shape). |

#### Pure rules and the transition table

```python
# app/services/job_transitions.py (pure)
class ActorKind(StrEnum): HL_ADMIN="hl_admin"; REFERRER_OWNER="referrer_owner"; SYSTEM="system"

@dataclass(frozen=True)
class TransitionRule:
    reason: JobReason
    actors: frozenset[ActorKind]

JOB_TRANSITIONS: Mapping[tuple[JobStatus, JobStatus], TransitionRule] = {
    (OPEN,   PAUSED): TransitionRule(JobReason.PAUSED,  {HL_ADMIN, REFERRER_OWNER}),
    (PAUSED, OPEN):   TransitionRule(JobReason.RESUMED, {HL_ADMIN, REFERRER_OWNER}),
    (OPEN,   CLOSED): TransitionRule(JobReason.CLOSED,  {HL_ADMIN, REFERRER_OWNER}),
    (PAUSED, CLOSED): TransitionRule(JobReason.CLOSED,  {HL_ADMIN, REFERRER_OWNER}),
}
EXPIRY_REASON = JobReason.EXPIRED     # SYSTEM may apply (OPEN|PAUSED -> CLOSED) with this reason only

def allowed_targets(status: JobStatus, actor: ActorKind) -> tuple[JobStatus, ...]: ...
def decide(status: JobStatus, target: JobStatus, actor: ActorKind) -> TransitionRule:
    """Return the rule or raise TransitionNotPermitted(current_status=status)."""
```

`Closed` is never a source, so it is terminal. The SYSTEM actor is allowed on
the two edges into `Closed` only, and only with reason `Expired`, applied by
`ExpiryService`; no API endpoint accepts it.

```python
# app/services/job_rules.py (pure)
def normalize_job_input(raw: JobCreateIn | merged patch) -> JobFields: ...   # trim, keep interior text exactly
def validate_job_fields(fields: JobFields, *, today: date, previous_expiry: date | None) -> list[FieldError]: ...
def is_open(status: JobStatus, expiry_date: date, today: date) -> bool: ...   # status == OPEN and today <= expiry_date
def skill_key(name: str) -> str: ...                                          # trimmed, casefold()

@dataclass(frozen=True)
class JobScope:                       # the row-level rule, applied to every list and read
    posted_by: UUID | None = None     # Referrer: own jobs
    source: JobSource | None = None   # Referrer: Referral only
    open_only: bool = False           # Candidate: is_open predicate
    today: date                       # from the clock
    def matches(self, job: JobRecordLike) -> bool: ...    # Python reference
    def to_sql(self) -> ColumnElement[bool]: ...          # SQL predicate; equivalence tested
```

`validate_job_fields` runs on the **merged** result of a patch, so
cross-field rules (location or remote; salary all-or-none; skill duplicates
across both lists) hold after every edit. When `previous_expiry` is `None`
(create) the expiry must be `>= today`. On edit the expiry rule applies only
if the submitted value differs from `previous_expiry` (D8).

`job_access.py` holds the pure decisions that the property tests drive:

```python
class StandingOutcome:   # Approved | NotApproved(state or None) | Unavailable
def referral_write_gate(outcome: StandingOutcome) -> Allow | Forbidden("referrer_not_approved") | Unavailable
class LifecycleOutcome:  # State(str) | NoRecord | Unavailable
def browsing_gate(outcome: LifecycleOutcome) -> Allow | Forbidden("browsing_not_available") | Unavailable
def referral_count_view(result: CountResult) -> ReferralCountRead   # valid int >= 0 passes through; anything else is unavailable
```

#### Service layer

```python
class JobService:      # writes shared by all audiences; takes an already-resolved Actor
    async def create(self, *, actor: Actor, source: JobSource, body: JobCreateIn) -> JobRecord: ...
    async def patch(self, *, actor: Actor, job_id: UUID, body: JobPatchIn) -> JobRecord: ...
    async def change_status(self, *, actor: Actor, job_id: UUID, target: JobStatus) -> JobRecord: ...
    async def history(self, *, job_id: UUID) -> list[JobStatusHistory]: ...

class ReferrerJobService:   # the only entry for Referrer calls
    async def create(self, *, session: Session, body: JobCreateIn) -> JobReferrerRead: ...
    async def list(self, *, session: Session, page: PageRequest) -> Page[JobReferrerRead]: ...
    async def read(self, *, session: Session, job_id: UUID) -> JobReferrerRead: ...
    async def patch(self, *, session: Session, job_id: UUID, body: JobPatchIn) -> JobReferrerRead: ...
    async def change_status(self, *, session: Session, job_id: UUID, target: JobStatus) -> JobReferrerRead: ...
    async def history(self, *, session: Session, job_id: UUID) -> list[JobStatusHistoryEntry]: ...
```

`ReferrerJobService` is where Requirement 6.6 is met. Each method begins with
the same two steps, so a caller that skips the router still cannot bypass
them:

1. role check: `session.role is Role.REFERRER`, else `Forbidden`.
2. `standing = await identity.get_standing(session.account_id)`, mapped through
   `referral_write_gate`. Not approved: `Forbidden(referrer_not_approved)`.
   Client failure: `DependencyUnavailable`. Nothing is written in either case.

It then builds `JobScope(posted_by=session.account_id,
source=JobSource.REFERRAL)` and passes it to the query or write path, so a job
owned by someone else, or any HL_Posted job, is simply absent (404). The
`ReferralCountSource` is called once per page, with only the ids in that
already-scoped page (Requirement 13.5), wrapped in `asyncio.wait_for(
REFERRAL_COUNT_TIMEOUT_SECONDS)`.

`CandidateJobService` first checks `session.role is Role.CANDIDATE`, calls
`candidate.get_own_lifecycle(credentials)`, applies `browsing_gate`, and only
then queries with `JobScope(open_only=True)`. For a single read, eligibility is
checked before existence, so an ineligible Candidate cannot probe which ids
exist (403 before 404).

`AdminJobService` checks `HL_Admin`, queries with an unrestricted scope, and
for the list calls `identity.get_standings(distinct posted_by of Referral
items)` once. Any `IdentityUnavailable` yields `referrer=None` for those items.

Concurrency and atomicity in `JobService`: `patch` and `change_status` load the
row with `with_for_update()`, then run `decide` or `validate_job_fields` on the
locked state, apply changes, bump `revision`, append the history or audit row,
and commit once. A concurrent loser re-reads the committed status and receives
`TransitionNotPermitted(current_status)` (D15).

A patch that changes nothing returns the record without a write (D8). A patch
whose job is `Closed` raises `JobClosed(current_status="Closed")` (409).

#### Expiry sweep (Open Question 14)

Requirement 9.2 states a deadline, not a mechanism. **Design decision D1:** a
job-service-owned background trigger, with no new microservice, queue or
infrastructure.

```python
class ExpiryTrigger(Protocol):
    async def start(self, tick: Callable[[], Awaitable[object]]) -> None: ...
    async def stop(self) -> None: ...

class LocalIntervalExpiryTrigger: ...   # ticks at start, then every EXPIRY_SWEEP_INTERVAL_SECONDS
class DisabledExpiryTrigger: ...        # EXPIRY_SWEEP_TRIGGER=disabled (tests, one-off scripts)
class ManualExpiryTrigger: ...          # tests call tick() directly; same code path

class ExpiryService:
    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession], clock: Clock, batch_size: int) -> None: ...
    async def run_once(self) -> int:
        """Close every Open or Paused job with expiry_date < today (UTC). Returns the number closed."""
```

`run_once` loops: select up to `EXPIRY_SWEEP_BATCH_SIZE` job ids where
`status IN ('Open','Paused') AND expiry_date < :today ORDER BY expiry_date, id
FOR UPDATE SKIP LOCKED`; for each, re-check the condition on the locked row,
apply `(status -> Closed)` with `SYSTEM_ACTOR_ID`, reason `Expired`, set
`closed_reason`/`closed_at`, bump `revision`, append one history row; commit
per batch; repeat until a batch is empty. A job already `Closed` is never
selected, so a repeated run is a no-op (Requirement 9.7). Every step takes
`today` from the injected clock (Requirement 9.8).

Why this satisfies the deadline: the trigger ticks at start (so downtime is
healed) and every `EXPIRY_SWEEP_INTERVAL_SECONDS` (default 300). Startup
validation refuses `EXPIRY_SWEEP_INTERVAL_SECONDS > EXPIRY_MAX_DELAY_MINUTES * 60`
(defaults 300 s and 15 min), so a job is closed within the configured maximum
delay after the end of its expiry date. Between midnight UTC and the sweep, a
past-expiry job already reports `is_open = false` and is excluded from
candidate browsing and from `is_open`-filtered contract reads, because both
use the read-time predicate (Requirement 9.3). Several replicas can run the
sweep because `SKIP LOCKED` partitions the work and the operation is idempotent.
`infra-baseline` may add a cloud trigger behind `ExpiryTrigger` without
touching `ExpiryService`.

#### Clients (`app/clients/`)

All three follow the existing pattern in candidate-service
(`HttpIdentityClient`): fixed error strings (httpx errors embed the internal
URL, so they never reach a response), a configured timeout capped at 10 s,
and a typed exception per outcome.

```python
class IdentityClient(Protocol):
    async def resolve_session(self, credentials: str) -> Session: ...        # GET /auth/me
    async def get_standing(self, account_id: UUID) -> ReferrerStanding: ...  # GET /internal/v1/referrers/{id}/standing
    async def get_standings(self, account_ids: Sequence[UUID]) -> dict[UUID, ReferrerStanding]: ...  # POST .../standings

class IdentityUnavailableError(Exception): ...        # timeout, refused, 5xx, bad body, 401 on the internal key
class IdentityUnauthenticatedError(Exception): ...    # 401 on /auth/me
class UnrecognizedRoleError(Exception): ...           # role not in the three values

class CandidateClient(Protocol):
    async def get_own_lifecycle(self, credentials: str) -> LifecycleOutcome: ...   # GET /candidates/me
class CandidateUnavailableError(Exception): ...
class CandidateUnauthenticatedError(Exception): ...

class ReferralCountSource(Protocol):
    async def get_counts(self, job_ids: Sequence[UUID]) -> Mapping[UUID, int]: ...
class ReferralCountUnavailableError(Exception): ...
class UnavailableReferralCountSource: ...    # default; always raises ReferralCountUnavailableError
```

Notes:

- `CandidateClient` parses a one-field model (`lifecycle_state: str`);
  `extra="ignore"`. A 404 returns `NoRecord`. A well-formed body with any state
  other than `Approved_Active` is ineligible (403), including an unknown future
  state. A body without `lifecycle_state`, a non-200/404 status or a transport
  error is `Unavailable` (503).
- A `401` on an **internal-key** call means the two services disagree on the
  key. It is logged as a configuration error and surfaced as unavailable,
  matching candidate-service's handling.
- `ReferralCountSource` is selected by `REFERRAL_COUNT_SOURCE_KIND`. Only
  `unavailable` exists in this spec; an unknown value (including `http`) fails
  startup. Spec 8 adds the `http` kind and its own settings. A missing id in the
  returned mapping, a negative value or a non-integer is treated as
  unavailable for that job, never as zero.
- Clients are built once in `create_app()` and stored on `app.state`;
  `deps.py` exposes `get_identity_client`, `get_candidate_client` and
  `get_referral_count_source`. Tests replace them with
  `app.dependency_overrides`, so the service starts and its tests pass with no
  peer running (Requirement 17.8).

#### Authorization dependencies

`deps.py` mirrors candidate-service: `get_current_session` resolves the caller
through `IdentityClient` (401 if missing/invalid, 503 if identity is down, 403
if the role is outside the three values), then `require_role(*allowed)` checks
the role, so 401 precedes 403. `require_internal_api_key` mirrors identity's:
constant-time `hmac.compare_digest`, 401 before any lookup.

Authorization matrix (Requirement 16.2; the services re-check each rule):

| Endpoint group | HL_Admin | Referrer approved | Referrer pending / declined / no profile | Candidate Approved_Active | Candidate other state | Unauthenticated |
|----------------|----------|-------------------|------------------------------------------|---------------------------|-----------------------|-----------------|
| `/admin/jobs*` | allow | 403 | 403 | 403 | 403 | 401 |
| `/referrer/jobs*` | 403 | allow (own rows only) | 403 `referrer_not_approved` | 403 | 403 | 401 |
| `/candidate/jobs*` | 403 | 403 | 403 | allow (open rows only) | 403 `browsing_not_available` | 401 |
| `/internal/v1/jobs*` | key only | key only | key only | key only | key only | 401 (wrong or missing key) |
| identity `/referrers/me/profile` | 403 | allow | allow | 403 | 403 | 401 |
| identity `/admin/referrers*` | allow | 403 | 403 | 403 | 403 | 401 |

### candidate-service

No production change. `tests/api/test_own_lifecycle_contract.py` is added as a
**provider** contract test: for a registered Candidate in each
`LifecycleState`, `GET /candidates/me` returns 200 with a `lifecycle_state`
value from the enum, and a Candidate with no record gets 404. This is the shape
job-service's consumer fixture encodes.

### Frontend

Paths (constants in `src/lib/referrers/paths.ts` and `src/lib/jobs/paths.ts`),
all under existing `RouteGuard` groups in `App.tsx`:

| Route | Page | Guard |
|-------|------|-------|
| `/referrer/profile` | `ReferrerProfilePage` | `["Referrer"]` |
| `/referrer/jobs` | `ReferrerJobsPage` | `["Referrer"]` |
| `/referrer/jobs/new` | `ReferrerJobFormPage` (create) | `["Referrer"]` |
| `/referrer/jobs/:jobId/edit` | `ReferrerJobFormPage` (edit) | `["Referrer"]` |
| `/admin/referrers` | `AdminReferrerQueuePage` | `["HL_Admin"]` |
| `/admin/jobs` | `AdminJobsPage` | `["HL_Admin"]` |
| `/admin/jobs/new` | `AdminJobFormPage` (create) | `["HL_Admin"]` |
| `/admin/jobs/:jobId` | `AdminJobDetailPage` (fields, history, status controls) | `["HL_Admin"]` |
| `/admin/jobs/:jobId/edit` | `AdminJobFormPage` (edit) | `["HL_Admin"]` |
| `/candidate/jobs` | `CandidateJobsPage` | `["Candidate"]` |
| `/candidate/jobs/:jobId` | `CandidateJobDetailPage` | `["Candidate"]` |

The existing `/admin/jobs/:jobId/ranking` route from spec 10 does not collide
with `/admin/jobs/:jobId`. `AccountPage` gains role links (Referrer: profile and
jobs; Candidate: job list), and `AdminPage` gains links to the referrer queue
and the jobs view.

Hooks (TanStack Query for all server state; axios `api` instance with the
single `/api` origin):

| Module | Hooks | Server paths (through `/api/identity` or `/api/jobs`) |
|--------|-------|------------------------------------------------------|
| `src/lib/referrers/referrersApi.ts`, `useReferrerProfile.ts` | `useReferrerProfile`, `useSubmitReferrerProfile`, `useUpdateReferrerProfile` | `/identity/referrers/me/profile` |
| `src/lib/referrers/useApprovalQueue.ts` | `useApprovalQueue`, `useApproveReferrer`, `useDeclineReferrer` | `/identity/admin/referrers/...` |
| `src/lib/jobs/jobsApi.ts`, `useReferrerJobs.ts` | `useReferrerJobs`, `useReferrerJob`, `useCreateReferrerJob`, `useUpdateReferrerJob`, `useChangeReferrerJobStatus` | `/jobs/referrer/jobs...` |
| `src/lib/jobs/useAdminJobs.ts` | `useAdminJobs` (infinite query on `next_cursor`), `useAdminJob`, `useCreateAdminJob`, `useUpdateAdminJob`, `useChangeAdminJobStatus` | `/jobs/admin/jobs...` |
| `src/lib/jobs/useCandidateJobs.ts` | `useCandidateJobs`, `useCandidateJob` | `/jobs/candidate/jobs...` |
| `src/lib/jobs/schemas.ts` | Zod schemas for the profile and job forms; messages are i18n keys | |
| `src/lib/jobs/errors.ts` | maps an API error `code` to an i18n key (same approach as `scheduling/errors.ts`) | |

Mutations invalidate the matching list and detail query keys. A Referrer who
gets a 404 on `GET /referrers/me/profile` sees the profile form
(Requirement 2.6, 18.1). `ReferrerJobsPage` reads the profile first: while the
state is `Pending_Approval` or `Declined`, it renders an explanation (with the
decline message when declined) and does not render posting controls, and it
does not call the job endpoints (Requirement 18.2). Status controls come from
each job's `allowed_transitions`; the server stays the authority and a 409 is
shown as a conflict message (Requirement 18.6). `ReferralCountSlot` shows the
number when `available`, else `t("jobs.referralCount.unavailable")`
(Requirement 13.6). `CandidateJobsPage` shows
`t("jobs.candidate.notAvailable")` on a 403 with code
`browsing_not_available`, and a retry message on 503. There is no Apply button
(A12).

Components: `components/referrers/{ReferrerProfileForm, ApprovalStateBadge,
DeclineForm}.tsx`, `components/jobs/{JobForm, SkillListInput, JobFilters,
JobCard, JobStatusBadge, JobSourceBadge, ReferralAvailableBadge,
JobStatusControls, ReferralCountSlot, StatusHistoryTable}.tsx`, and
`components/BidiText.tsx`. `SkillListInput` is a textarea with one skill per
line, parsed to `string[]` (trimmed, empty lines dropped); it is
direction-neutral and works in RTL.

**i18n.** New top-level scopes `referrer` and `jobs` in `en.json`, `ar.json`
and `he.json` with identical key sets (the existing `locales.test.ts` parity
test covers them; a scope check is added for the new scopes):

- `referrer.profile.{title, fullName, companyName, jobTitle, profileUrl, submit, saving, saved, pendingBody, approvedBody, declinedBody, declineMessageLabel, editNote}`
- `referrer.state.{Pending_Approval, Approved, Declined}`
- `referrer.queue.{title, empty, approve, decline, declineMessage, confirmDecline, contactEmail, submittedAt}`
- `referrer.errors.{validation, profile_exists, profile_not_editable, approval_transition_not_permitted, dependency_unavailable, generic}`
- `jobs.fields.{title, companyName, location, isRemote, employmentType, seniority, description, requiredSkills, nice_to_have_skills, salaryMin, salaryMax, salaryCurrency, applicationLink, expiryDate, source, status, postedBy, revision, createdAt}`
- `jobs.status.{Open, Paused, Closed}`, `jobs.source.{HL_Posted, Referral}`, `jobs.employmentType.{Full_Time, Part_Time, Contract, Internship}`, `jobs.seniority.{Junior, Mid, Senior, Lead}`
- `jobs.actions.{create, save, pause, resume, close, edit, confirmClose}`, `jobs.reason.{Created, Paused, Resumed, Closed, Expired}`, `jobs.system` ("System")
- `jobs.referralAvailable`, `jobs.referralCount.{label, unavailable}`
- `jobs.referrer.{title, empty, notApproved, pendingExplain, declinedExplain}`
- `jobs.admin.{title, empty, filters, searchPlaceholder, history, referrerUnavailable, createTitle, editTitle}`
- `jobs.candidate.{title, empty, notAvailable, filters, detailTitle, remote}`
- `jobs.errors.{validation, forbidden, referrer_not_approved, browsing_not_available, job_closed, transition_not_permitted, dependency_unavailable, not_found, generic}`

Server error `code`s map to these keys; field-level errors from the `fields`
array render next to the matching input.

**RTL.** The app already toggles `dir` on `<html>`. New components use logical
Tailwind utilities (`ms-*`, `me-*`, `ps-*`, `text-start`, `border-s`) and no
`left`/`right`/`ml`/`mr`. Every element that renders user-entered job or profile
text (title, company, location, description, skills, names, decline message)
goes through `BidiText`, which renders `<span dir="auto">` (or `<p dir="auto">`
for blocks), so an English title inside an Arabic page, or the reverse, lays out
correctly (Requirement 18.8). URLs and the currency code render in a
`dir="ltr"` span.

The frontend never references an internal service address or any
internal key; a test greps `src/` for `localhost:800` and `X-Internal`
(Requirement 18.10).

## Data Models

### identity-service: `referrer_profile` (Alembic `0005_referrer_profile`, down revision `0004_email_delivery`)

| Column | Type | Notes |
|--------|------|-------|
| `account_id` | `uuid` PK, FK `account.id` (`ON DELETE RESTRICT`) | one-to-one with the Referrer Account |
| `full_name` | `varchar(200)` not null | |
| `company_name` | `varchar(200)` not null | employer, text |
| `job_title` | `varchar(150)` not null | |
| `profile_url` | `varchar(2048)` null | |
| `approval_state` | `varchar(20)` not null | check in (`Pending_Approval`, `Approved`, `Declined`) |
| `decline_message` | `text` null | check: not null only when `Declined` |
| `decided_at` | `timestamptz` null | |
| `decided_by` | `uuid` null | admin account id |
| `created_at`, `updated_at` | `timestamptz` not null | `created_at` doubles as the time the profile entered `Pending_Approval` |

Index: `ix_referrer_profile_state_created (approval_state, created_at, account_id)`
for the queue. There is no email column (Requirement 1.8). The revision creates
only this table; `audit_log.action` is `varchar(64)` and needs no change. New
`ApprovalState` enum in `models/enums.py`.

New `audit_log.action` values: `referrer.profile_created`,
`referrer.profile_updated`, `referrer.approval_changed`. They carry the actor
and target account ids and `created_at`, like existing entries; payloads never
contain the decline message or profile values.

### job-service tables (Alembic `0002_job_tables`, down revision `0001_foundation`)

**`job`**

| Column | Type | Notes |
|--------|------|-------|
| `id` | `uuid` PK | |
| `title` | `varchar(200)` not null | |
| `company_name` | `varchar(200)` not null | text, not an account |
| `location` | `varchar(200)` not null default `''` | |
| `is_remote` | `boolean` not null default false | check: `location <> '' OR is_remote` |
| `employment_type` | `varchar(16)` not null | check in (`Full_Time`,`Part_Time`,`Contract`,`Internship`) |
| `seniority` | `varchar(8)` not null | check in (`Junior`,`Mid`,`Senior`,`Lead`) |
| `description` | `text` not null | |
| `salary_min`, `salary_max` | `bigint` null | annual (A11) |
| `salary_currency` | `char(3)` null | check `^[A-Z]{3}$` |
| `application_link` | `varchar(2048)` not null | the referral link for Referral jobs (A1) |
| `source` | `varchar(10)` not null | check in (`HL_Posted`,`Referral`); never updated |
| `posted_by` | `uuid` not null | opaque account id, no FK; never updated |
| `expiry_date` | `date` not null | UTC calendar date |
| `status` | `varchar(6)` not null | check in (`Open`,`Paused`,`Closed`) |
| `revision` | `integer` not null default 1 | check `>= 1` |
| `closed_reason` | `varchar(10)` null | `Closed` or `Expired`; set with `closed_at` |
| `closed_at` | `timestamptz` null | check: both or neither, and only when `status = 'Closed'` |
| `created_at`, `updated_at` | `timestamptz` not null | |

Table check: `(salary_min, salary_max, salary_currency)` are all null or all
set, with `0 <= salary_min <= salary_max`.

Indexes: `ix_job_created_id (created_at DESC, id DESC)`;
`ix_job_posted_by_created (posted_by, created_at DESC, id DESC)`;
`ix_job_open_expiry (status, expiry_date) WHERE status IN ('Open','Paused')`
(sweep).

**`job_skill`**: `id bigint identity PK`, `job_id uuid FK job.id`, `kind
varchar(12)` (`required` | `nice_to_have`), `position smallint`, `name
varchar(60)`, `name_key varchar(60)` (`casefold()` of the trimmed name).
Unique `(job_id, name_key)` enforces Requirement 7.4 across both lists. Index
on `job_id`. Skill order is the `position` order within a kind.

**`job_status_history`** (append-only): `id bigint identity PK` (append order),
`job_id uuid FK job.id`, `from_status varchar(6) null`, `to_status
varchar(6) not null`, `actor_id uuid not null`, `reason varchar(10) not null`
(`Created`, `Paused`, `Resumed`, `Closed`, `Expired`), `created_at
timestamptz not null`. Index `(job_id, created_at, id)`. A trigger
`job_status_history_immutable` raises on `UPDATE` and `DELETE`; the revision's
`downgrade()` drops the trigger, function and tables. `SYSTEM_ACTOR_ID` is the
nil UUID (`00000000-0000-0000-0000-000000000000`); identity issues `uuid4`
account ids, so it cannot collide. The API sets `actor_is_system` from it and
the frontend shows `t("jobs.system")`.

**`job_edit_audit`**: `id bigint identity PK`, `job_id uuid FK job.id`,
`actor_id uuid not null`, `changed_fields jsonb not null` (list of field names),
`revision_after integer not null`, `created_at timestamptz not null`. Values are
never stored (D10).

Job_Status_History `from_status` is null only for the `Created` entry.

### Enums and constants

`JobStatus`, `JobSource`, `EmploymentType`, `Seniority`, `JobReason`,
`SkillKind` are `StrEnum`s in `app/models/enums.py`. `Role` is a local mirror of
the three contract values in `app/services/session.py`; roles are never stored.
Constants: `MAX_PAGE_SIZE = 100`, `DEFAULT_PAGE_SIZE = 20`, `MAX_BATCH_IDS =
100`, `MAX_SKILLS = 50`, `MAX_SKILL_LENGTH = 60`, `SYSTEM_ACTOR_ID`.

### Pagination cursor

`next_cursor` is `base64url(json({"c": created_at_iso, "i": job_id}))`. The
query is `(created_at, id) < (c, i)` with `ORDER BY created_at DESC, id DESC`
and `LIMIT limit + 1`. A cursor that does not decode returns 422 on `cursor`.
Text filter `q` (max 100 chars) is matched with `ILIKE` after escaping `%`, `_`
and `\`, against title, company name and, through `EXISTS` on `job_skill`, any
skill name.

### Job_Read_Contract shape

`JobContractRead` (v1), served by all three internal endpoints:

```jsonc
{
  "id": "uuid",
  "title": "Backend Engineer",
  "company_name": "Acme",
  "location": "Haifa",
  "is_remote": false,
  "employment_type": "Full_Time",       // Full_Time | Part_Time | Contract | Internship
  "seniority": "Mid",                   // Junior | Mid | Senior | Lead
  "description": "…",
  "required_skills": ["Python", "Docker"],
  "nice_to_have_skills": ["Kafka"],
  "salary": { "minimum": 20000, "maximum": 30000, "currency": "ILS" },   // or null
  "application_link": "https://acme.example/jobs/42",
  "source": "Referral",                 // HL_Posted | Referral
  "posted_by": "uuid",                  // account id only; no name, email, employer, approval state
  "status": "Open",                     // Open | Paused | Closed
  "expiry_date": "2026-12-31",
  "is_open": true,
  "revision": 3,
  "created_at": "2026-11-14T09:00:00Z",
  "updated_at": "2026-11-15T10:30:00Z",
  "closed_reason": null,                // "Closed" | "Expired" when status is Closed
  "closed_at": null
}
```

`JobContractBatchRead = {items: [JobContractRead], not_found: [uuid]}`. The
list endpoint returns `{items: [JobContractRead], next_cursor: str | null}`.

Status semantics, published as the OpenAPI description of the three routes
(Requirement 12.6):

- A Job accepts new Candidate activity only while `is_open` is true.
- `Paused` and `Closed` Jobs do not. A Job returned with `status = Open` and
  `is_open = false` is past its expiry and awaiting the sweep.
- `Closed` is terminal. A re-posted job is a new Job with a new `id`.
- The contract returns Jobs in every status, so a consumer holding a reference
  can always read it.
- `revision` changes whenever any field other than `updated_at` changes. Compare
  revisions to detect a changed Job. `revision` does not change when only
  `is_open` flips because time passed; consumers derive `is_open` from
  `expiry_date` or re-read.

**Schema-fixture approach (for specs 8, 10 and 11).** Files owned by
job-service in `backend/services/job-service/tests/contract/fixtures/`:

- `job_read_contract.v1.schema.json`: `JobContractRead.model_json_schema()`,
  committed.
- `job_read_contract.v1.examples.json`: valid examples covering Open HL_Posted,
  Open Referral with salary, Paused, Closed (`Closed`), Closed (`Expired`) and a
  past-expiry-still-Open job.
- `job_read_contract.v1.page.example.json` and `...batch.example.json` for the
  list and batch envelopes.

`tests/contract/test_job_read_contract_fixture.py` fails if the committed schema
differs from the generated one, and validates every example against it; setting
`UPDATE_CONTRACT_FIXTURES=1` rewrites the schema so the diff shows in review.
Consumers copy the files into their own `tests/` and (a) validate their client
model against the examples and (b) validate their fault handling against the
documented statuses. An additive field is a compatible change; a removal,
rename, type change or enum-value change requires `/internal/v2/...`.

### Reconciliation with spec 10

Spec 10 drafted `GET /jobs?status=Open&updated_since=&cursor=` and a
`JobRead` with `job_id`, `version`, `remote` (string), lower-case enum values,
`updated_at`. Mapping to this contract:

| Spec 10 draft | This contract |
|---------------|---------------|
| `GET {job}/jobs?status=Open` | `GET /internal/v1/jobs?status=Open&is_open=true` with `X-Internal-Api-Key` |
| `GET {job}/jobs/{id}` | `GET /internal/v1/jobs/{id}` |
| `job_id` | `id` |
| `version` | `revision` |
| `remote` (string) | `is_remote` (boolean); no hybrid value (Open Question 9) |
| `full_time`, `junior` | `Full_Time`, `Junior` |
| `updated_at` filter | not offered; consumers poll by `revision` or re-read |

Spec 10's `HttpJobClient` and fixture need a small adapter; that is spec 10's
change and is recorded here only so the gap is visible. Spec 10's C5 push event
(`job-changed`) is **not** implemented here (Open Question 12): no approved
asynchronous mechanism exists in this spec, and `revision` polling covers it.

### Session and standing in-memory types

```python
@dataclass(frozen=True)
class Session:            # job-service/app/services/session.py
    account_id: UUID
    role: Role

@dataclass(frozen=True)
class ReferrerStanding:   # parsed from the identity contract; never stored
    account_id: UUID
    approval_state: ApprovalState | None
    full_name: str | None
    company_name: str | None
```

## Configuration

### job-service `.env.example` (new keys; existing `DATABASE_URL`, `APP_ENV`, `SERVICE_NAME` stay)

| Key | Default | Meaning |
|-----|---------|---------|
| `IDENTITY_SERVICE_BASE_URL` | `http://localhost:8001` | identity-service address |
| `IDENTITY_CLIENT_TIMEOUT_SECONDS` | `5` | `0 < x <= 10` |
| `IDENTITY_INTERNAL_API_KEY` | `local-dev-identity-internal-key` | presented to identity `/internal/v1`; placeholder refused outside `dev` |
| `CANDIDATE_SERVICE_BASE_URL` | `http://localhost:8002` | candidate-service address |
| `CANDIDATE_CLIENT_TIMEOUT_SECONDS` | `5` | `0 < x <= 10` |
| `JOB_INTERNAL_API_KEY` | `local-dev-job-internal-key` | required on `/internal/v1/jobs*`; placeholder refused outside `dev` |
| `REFERRAL_COUNT_SOURCE_KIND` | `unavailable` | only `unavailable` until spec 8 |
| `REFERRAL_COUNT_TIMEOUT_SECONDS` | `3` | `0 < x <= 10`; enforced around any source |
| `EXPIRY_SWEEP_TRIGGER` | `local` | `local` or `disabled`; unknown value fails startup |
| `EXPIRY_SWEEP_INTERVAL_SECONDS` | `300` | must be `<= EXPIRY_MAX_DELAY_MINUTES * 60` |
| `EXPIRY_MAX_DELAY_MINUTES` | `15` | Requirement 9.2 maximum delay |
| `EXPIRY_SWEEP_BATCH_SIZE` | `100` | jobs closed per transaction |

Every key has a local default so absence never blocks development. Startup
(`create_app`) fails on an unknown trigger or source kind, on an interval above
the maximum delay, and on a dev placeholder key outside `APP_ENV=dev`, using
the same `...ConfigError` pattern as identity. A test asserts every `Settings`
field appears in `.env.example` (as identity's `test_env_example.py` does).

### identity-service

No new settings. `.env.example` comments for `IDENTITY_INTERNAL_API_KEY` and
`TOKEN_NOTIFIER` are extended to mention the new `/internal/v1/referrers`
routes and the approval notification. `DATABASE_URL` is unchanged.

### Local run

Ports are unchanged (identity 8001, candidate 8002, job 8003). Run
`uv run alembic upgrade head` in both `identity-service` and `job-service`.
No AWS resource, credential or endpoint is needed (Requirement 19.1).

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system-essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

Reflection applied to the prework: several criteria collapse into one
property (for example 3.3, 3.4 and 3.6 into the approval sequence property;
8.5, 8.6 and 8.10 into the status sequence property), and the role-matrix
criteria (1.6, 4.9, 6.5, 10.2, 11.2, 14.6, 15.9, 16.1 to 16.3, 16.6, 19.3)
become one exhaustive matrix property. Concurrency, atomicity and static
structure checks are example or integration tests, not properties.

Persistence-facing properties (marked *DB*) run against the local Postgres
under the `integration` marker and are skipped when `DATABASE_URL` is unset;
all others run on pure functions with no database.

### Property 1: Referrer profile field validation

*For any* profile submission or update body, the validator accepts it if and
only if full name and company name are 1 to 200 characters and job title is 1
to 150 characters after trimming, and the optional URL is a syntactically valid
`http` or `https` URL of at most 2048 characters; otherwise it rejects with
exactly the set of violated field names.

**Validates: Requirements 1.2, 1.3, 1.4, 2.5**

### Property 2: Referrer profile round trip and own-view shape

*For any* valid profile body, submitting it and reading it back returns the
trimmed submitted values with `approval_state = Pending_Approval`; the
`decline_message` of a self view is present if and only if the state is
`Declined`; and an update in `Pending_Approval` replaces exactly the supplied
values.

**Validates: Requirements 1.1, 2.1, 2.3**

### Property 3: Approval transition table and sequences

*For any* sequence of approve and decline actions applied to a profile that
starts in `Pending_Approval`, exactly the first action succeeds and moves the
state according to `APPROVAL_TRANSITIONS`; every later action is rejected with
the current state and leaves the state unchanged; the number of
`referrer.approval_changed` audit entries equals the number of applied
transitions (at most one); and profile edits are accepted if and only if the
state is `Pending_Approval`.

**Validates: Requirements 2.4, 3.2, 3.3, 3.4, 3.6, 4.4, 19.5**

### Property 4: Decline message validation

*For any* string supplied as a decline message, the decline is accepted if and
only if the trimmed message is 1 to 2000 characters, in which case the stored
message equals the trimmed input; otherwise it is rejected with the `message`
field and the state is unchanged.

**Validates: Requirements 4.5, 4.6**

### Property 5: Approval queue membership and order

*For any* set of Referrer_Profiles in any mix of states, the approval queue
contains exactly those in `Pending_Approval`, ordered by `created_at`
ascending with ties broken by account id ascending, and is empty when none
qualify.

**Validates: Requirements 4.1**

### Property 6: Referrer_Standing mapping

*For any* account and optional profile, the standing mapper returns not-found
if and only if the account does not exist or its role is not `Referrer`;
otherwise it returns the account id, role `Referrer`, and the profile's
approval state, full name and company name, or all three as null when there is
no profile; and the serialized standing never contains the decline message, a
credential or a token.

**Validates: Requirements 5.3, 5.4, 5.5, 5.7**

### Property 7: Internal key gate

*For any* presented `X-Internal-Api-Key` value (missing, empty or arbitrary),
the internal route executes its lookup if and only if the value equals the
configured key; any other value yields 401 and no lookup runs.

**Validates: Requirements 5.6, 12.1**

### Property 8: Referral write gate

*For any* outcome of the identity standing call (approval state `Approved`,
`Pending_Approval`, `Declined`, absent, or any failure kind: timeout,
unreachable, unexpected body), the gate allows the write if and only if the
outcome is `Approved`; a non-approved standing yields forbidden
`referrer_not_approved`; a failure yields dependency-unavailable; and a role or
approval value supplied by the client never affects the result.

**Validates: Requirements 6.1, 6.2, 6.3, 8.8**

### Property 9: Job field validation

*For any* job field set, the validator accepts it if and only if: title and
company name are 1 to 200 characters and description 1 to 10000 characters
after trimming; location is at most 200 characters; location is non-empty or
`is_remote` is true; each list has at most 50 skills of 1 to 60 characters; no
skill repeats (compared with `casefold` after trimming) within or across the
two lists; the application link is `http` or `https` with at most 2048
characters; the salary is absent or has `0 <= minimum <= maximum` and a
currency matching `^[A-Z]{3}$`; and the expiry date is on or after today; otherwise
it rejects with exactly the violated field names.

**Validates: Requirements 7.2, 7.3, 7.4, 7.5, 7.6, 7.7, 7.8**

### Property 10: Job create and read round trip

*For any* valid job field set, including Arabic, Hebrew, English and mixed-script
text, creating a Job and reading it returns every field equal to the submitted
value after trimming, with interior text unchanged, `source` and `posted_by`
taken from the session, `status = Open` and `revision = 1`. *(DB)*

**Validates: Requirements 7.1, 7.9, 7.10, 7.11, 8.2**

### Property 11: Job transition table and allowed transitions

*For any* pair of statuses and any actor kind, `decide` succeeds if and only if
the pair is one of `Open→Paused`, `Paused→Open`, `Open→Closed`, `Paused→Closed`
and the actor kind is permitted by that rule (HL admin on any job, referrer
only on an owned referral job, system only into `Closed` with reason
`Expired`); a rejection reports the current status; and `allowed_targets(status,
actor)` equals exactly the set of targets for which `decide` succeeds.

**Validates: Requirements 8.3, 8.5, 8.7, 8.8, 9.2, 18.6, 19.4**

### Property 12: Status sequences preserve history and revision

*For any* sequence of status-change requests applied to a new Job, once the
status is `Closed` it never changes; the number of history entries equals one
plus the number of applied transitions; each entry's `from_status` equals the
previous entry's `to_status`; and `revision` equals one plus the number of
applied transitions. Rejected requests change neither history nor revision. *(DB)*

**Validates: Requirements 8.4, 8.6, 8.10, 9.4, 19.4**

### Property 13: Is_Open is derived at read time

*For any* status, expiry date and current date, `is_open` is true if and only if
the status is `Open` and the current UTC date is on or before the expiry date;
and the SQL open predicate selects exactly the rows for which the Python
function returns true. *(SQL equivalence: DB)*

**Validates: Requirements 9.1, 9.3**

### Property 14: Expiry sweep closes exactly the expired jobs, once

*For any* set of jobs and any clock time, running the sweep closes every job
whose status is `Open` or `Paused` and whose expiry date is before today with
the system actor, reason `Expired`, one history entry and a revision increment;
leaves every other job unchanged; and running it again at the same time changes
nothing. *(DB)*

**Validates: Requirements 9.2, 9.4, 9.7, 19.9**

### Property 15: Expiry date validation on create and edit

*For any* current date and expiry date, create accepts the date if and only if
it is on or after today; an edit that supplies a date different from the stored
one accepts it if and only if it is on or after today; and an edit that
supplies the stored date is not rejected for the expiry field.

**Validates: Requirements 7.7, 9.5, 9.6**

### Property 16: Edit semantics

*For any* job in `Open` or `Paused` and any valid patch, the result keeps every
field absent from the patch, applies every field present, leaves `source` and
`posted_by` unchanged, and increments `revision` by one if and only if at least
one field changed; a patch containing any unrecognized key (including `source`,
`posted_by`, `status`, `revision`) is rejected with a validation error; and any
patch on a `Closed` job is rejected with a conflict and no change. *(DB)*

**Validates: Requirements 7.10, 10.3, 10.4, 10.6, 11.3**

### Property 17: Edit audit records names, not values

*For any* applied patch, the audit entry's `changed_fields` equals the set of
fields whose value changed, and the serialized audit row contains none of the
patched values, including the description text. *(DB)*

**Validates: Requirements 10.5**

### Property 18: Row-level scope

*For any* set of jobs of both sources and several owners, any account `X`, and
any combination of the filter parameters the endpoint accepts: a Referrer scope
returns and exposes only Referral jobs posted by `X` in every status, and a
read, edit, status change or history request for any other job gets the same
not-found result as for an id that does not exist; a Candidate scope returns
only jobs with `is_open` true; and no filter parameter widens either result. *(DB)*

**Validates: Requirements 8.13, 11.4, 11.5, 11.6, 15.2, 15.6, 16.4, 16.5**

### Property 19: List filters match a reference model

*For any* set of jobs and any filter combination (status, source, is_open,
posted_by, employment type, seniority, remote, text), the SQL list returns
exactly the jobs a straightforward in-memory filter returns, with the text
filter matching title, company name or any skill case-insensitively and treating
`%`, `_` and `\` literally. *(DB)*

**Validates: Requirements 12.4, 12.5, 14.1, 14.2, 15.5**

### Property 20: Ordering and pagination

*For any* set of jobs and any page size from 1 to 100, following `next_cursor`
until it is null yields every matching job exactly once, in `created_at`
descending order with ties broken by id descending, identical across repeated
requests; a history listing is in ascending `(created_at, append order)`; and a
page size above 100 is rejected. *(DB)*

**Validates: Requirements 8.12, 11.6, 12.4, 14.2, 14.3, 15.2**

### Property 21: Batch read partition

*For any* list of up to 100 job ids (existing, missing and duplicated), the
batch response's `items` ids and `not_found` ids are disjoint, together equal
the de-duplicated input, and `items` equal the single-read result for each id;
a list of more than 100 ids is rejected. *(DB)*

**Validates: Requirements 12.3**

### Property 22: Revision tracks contract changes

*For any* sequence of edits and status changes on a job, the revision increases
by exactly one when the contract payload (excluding `updated_at`) changes and
is unchanged otherwise; and two reads that return the same revision return equal
contract payloads. *(DB)*

**Validates: Requirements 8.10, 12.7**

### Property 23: Audience representations contain exactly the permitted fields

*For any* job, each audience schema serializes to a field set that includes all
required fields and none of the excluded ones: the Candidate view has no
`posted_by`, referrer data, history, referral count, audit data, score or band
and has `referral_available` true if and only if the source is `Referral`; the
Admin view has no referral count, application count, candidate data or score;
the Referrer view has no candidate data; and the contract view has no referrer
name, email, employer or approval state, with `closed_reason` and `closed_at`
set if and only if the status is `Closed`.

**Validates: Requirements 11.7, 12.2, 12.8, 13.7, 14.7, 15.7, 15.8, 15.10, 16.9, 19.10**

### Property 24: Contract schema round trip

*For any* generated `JobContractRead` (and `ReferrerStandingRead`), serializing
to JSON, validating against the committed JSON Schema fixture, and parsing back
yields an equal object.

**Validates: Requirements 12.2, 12.9, 19.7**

### Property 25: Browsing gate

*For any* outcome of the candidate lifecycle call (each of the six lifecycle
states, no record, an unknown state string, timeout, unreachable, unexpected
body), the gate allows browsing if and only if the state is `Approved_Active`;
any other state, an unknown state or no record yields forbidden
`browsing_not_available`; any failure yields dependency-unavailable; and no job
is returned in a non-allow case. For a single read the gate result is decided
before job existence.

**Validates: Requirements 15.3, 15.4, 15.6**

### Property 26: Referral count mapping

*For any* result from the Referral_Count_Source (a non-negative integer, a
negative number, a non-integer, a missing id, a timeout, an error, or no source
configured), the representation reports the integer only when it is a valid
non-negative integer for that job and `available = false` with a null count
otherwise (never zero); the request still succeeds; the source is asked only
for ids already scoped to the requesting Referrer; and the Candidate and Admin
representations have no count field.

**Validates: Requirements 13.2, 13.3, 13.4, 13.5**

### Property 27: Peer role acceptance

*For any* role string returned by the identity contract, the session is
accepted if and only if it is one of `HL_Admin`, `Candidate`, `Referrer`;
anything else yields forbidden.

**Validates: Requirements 16.7, 17.9**

### Property 28: Authorization matrix

*For every* combination of endpoint, caller kind (HL_Admin, Referrer approved,
Referrer pending, Referrer declined, Referrer without profile, Candidate
`Approved_Active`, Candidate in each other lifecycle state, no valid session)
and role value, the response status equals the matrix in
[Authorization dependencies](#authorization-dependencies); an invalid session
yields 401 before any role or row check. The finite product is enumerated
exhaustively, which subsumes sampling and exceeds 100 cases.

**Validates: Requirements 1.6, 4.9, 6.5, 10.2, 11.2, 14.6, 15.9, 16.1, 16.2, 16.3, 16.6, 19.3**

## Error Handling

Both services use one envelope, `{"error": {"code", "message", "field",
"fields", ...extras}}`, built by `app/api/errors.py`. Service-layer code raises
domain errors; the API layer maps each to one status. Internal addresses,
peer response bodies and decline messages never appear in an error.

### job-service

| Condition | Status | `code` | Extras |
|-----------|--------|--------|--------|
| Missing, invalid, expired token; Disabled or unknown account (identity 401) | 401 | `unauthenticated` | `WWW-Authenticate: Bearer` |
| Wrong or missing internal key | 401 | `unauthenticated` | |
| Role not permitted; role outside the three values | 403 | `forbidden` | |
| Referrer standing is not `Approved` | 403 | `referrer_not_approved` | |
| Candidate not `Approved_Active` or no record | 403 | `browsing_not_available` | |
| Job missing, not owned by the Referrer, HL_Posted for a Referrer, or not open for a Candidate | 404 | `not_found` | identical body in every case |
| Status change not in the table | 409 | `transition_not_permitted` | `current_status` |
| Edit on a `Closed` job | 409 | `job_closed` | `current_status` |
| Body or query invalid, unknown field, bad cursor, `limit > 100`, batch `> 100` ids | 422 | `validation_error` | `field`, `fields` (all offenders) |
| Identity or candidate contract timeout, unreachable, bad body | 503 | `dependency_unavailable` | |
| Unhandled error | 500 | `internal_error` | no detail |

FastAPI request-validation errors are converted to the envelope with every
offending location collected into `fields` (D16). Pydantic's `extra_forbidden`
error on `JobCreateIn` and `JobPatchIn` reports the unknown key as the field.

Ordering of checks for a Referrer write: authentication (401), role (403),
standing (403 or 503), then body validation, then row lookup (404), then state
(409). Because FastAPI validates the body before the handler body runs, an
unapproved Referrer who sends an invalid body receives the 422 before the
approval 403. No data is written or leaked either way. Authentication and the
role check run as route dependencies and so still precede both.

### identity-service

| Condition | Status | `code` | Extras |
|-----------|--------|--------|--------|
| Invalid profile or decline body | 422 | `validation_error` | `field`, `fields` |
| Profile already exists | 409 | `profile_exists` | |
| Edit in `Approved` or `Declined` | 409 | `profile_not_editable` | `current_state` |
| Approve or decline from a non-`Pending_Approval` state | 409 | `approval_transition_not_permitted` | `current_state` |
| No profile for self; unknown account id for admin | 404 | `not_found` | |
| Standing for unknown or non-Referrer account | 404 | `not_found` | |
| Wrong or missing internal key | 401 | `unauthenticated` | |
| Role not permitted | 403 | `forbidden` | |

The approval notification runs after commit. Any exception from it is caught
and logged with the account id and the message length, never the message, so
the committed decision stands (Requirement 4.8).

### Frontend

A 401 clears the session and redirects to sign-in; a 403 navigates to the
not-authorized view without clearing the session (existing interceptor,
Requirement 18.11).

The existing interceptor sends every 403 to `/not-authorized`. That would hide
the explanatory message Requirements 18.2 and 18.5 call for when a Candidate is
not yet `Approved_Active` or a Referrer is not approved. The design therefore
adds one narrow, additive exception in `installAuthInterceptors`: a 403 whose
body `error.code` is `browsing_not_available` or `referrer_not_approved` is
left to the calling page and does not navigate. Every other 403 behaves as
before. The change is covered by an updated `api.test.ts`. Separately, the
Referrer page reads the profile first and does not call the job endpoints while
the state is not `Approved`.

## Testing Strategy

### Approach

Unit tests need no database and no peer service. Integration tests that need
Postgres use the existing `requires_db` marker and are skipped when
`DATABASE_URL` is unset. No test needs AWS credentials (Requirements 19.1,
19.12).

**Property-based testing is appropriate** for the pure rules (validators,
transition tables, gates, mappers, scope predicates) and for model-based checks
of the SQL against reference filters. It is **not** used for: HTTP wiring,
concurrency, atomicity, the Alembic revisions, infrastructure, UI rendering or
the static structure checks. Those use example and integration tests.

- **Library:** `hypothesis` (job-service adds it as a dev dependency;
  identity-service already has it). Frontend tests are example-based, so no
  frontend PBT library is added.
- **Iterations:** every property test sets `max_examples >= 100`. DB-backed
  properties wrap each example in a transaction that is rolled back, with
  generated jobs created through the service layer.
- **Tag format:** each property test carries a comment
  `# Feature: referrers-and-jobs, Property N: <property text>` and implements
  exactly one property.
- **Generators:** `tests/strategies.py` per service. Text strategies mix
  English, Arabic, Hebrew, whitespace padding and boundary lengths (199/200/201,
  2000/2001, 10000/10001); URL strategies include `javascript:`, `data:`,
  `file:`, long and scheme-less values; date strategies are offsets around an
  injected `today`.
- **Clock:** a `FakeClock` (as in identity's `tests/fakes.py`) is injected
  through `app.dependency_overrides[get_clock]` and passed directly to
  `ExpiryService`.

### Unit and example tests (per service, mirroring `app/`)

identity-service:

- `tests/services/test_referrer_approval.py`: table membership, terminal states.
- `tests/services/test_referrers.py`: submit, duplicate, edit rules, approve,
  decline, queue order, audit rows (atomic with the profile), notifier failure
  keeps state, concurrent approve and decline (two sessions, one wins).
- `tests/services/test_referrer_standing.py`: mapper cases including a Disabled
  Referrer.
- `tests/api/test_referrers_api.py`, `test_admin_referrers_api.py`,
  `test_internal_referrers_api.py`: success, validation, 401, 403, 404, 409 per
  endpoint (Requirement 19.6); the role-matrix test extends `tests/api/test_rbac.py`.
- `tests/core/test_env_example.py` stays green.
- `tests/alembic/`: upgrade and downgrade of `0005_referrer_profile`.
- Shared templates: the existing conformance test covers the two new template
  ids in `en`, `ar` and `he`.

job-service:

- `tests/services/test_job_rules.py`, `test_job_transitions.py`,
  `test_job_access.py`: the pure properties.
- `tests/services/test_jobs.py`, `test_referrer_jobs.py`,
  `test_candidate_jobs.py`, `test_admin_jobs.py`, `test_expiry.py`: service
  behavior against Postgres (atomic create with history, concurrent status
  changes, no write on a rejected referral, call counts on the identity fake to
  show no cross-request caching, expiry day boundary, past-expiry job excluded
  from browsing before the sweep).
- `tests/api/test_admin_jobs_api.py`, `test_referrer_jobs_api.py`,
  `test_candidate_jobs_api.py`, `test_internal_jobs_api.py`,
  `test_authorization_matrix.py`.
- `tests/models/test_status_history_immutable.py`: the trigger rejects `UPDATE`
  and `DELETE`.
- `tests/clients/`: `test_identity_client.py`, `test_candidate_client.py`,
  `test_referral_counts.py`, using `httpx.MockTransport` with fault fixtures
  (timeout, connection refused, 500, malformed body, wrong role value, 401).
- `tests/core/test_config.py` and `test_env_example.py`: defaults, bounds,
  startup refusal cases, every setting documented.
- `tests/structure/test_boundaries.py`: no `httpx` import outside
  `app/clients/`; no import of another service's package; no identity or
  candidate table in `Base.metadata`; no `referrer_name` or `approval_state`
  column on `job` (Requirements 17.1 to 17.4).
- `tests/alembic/test_migrations.py`: upgrade, downgrade, re-upgrade of
  `0002_job_tables` including the trigger.

frontend (Vitest, next to the component):

- Page tests for each new page with role-specific states (profile form on 404,
  pending and declined messages hiding posting controls, approved lists,
  queue approve and decline with required message, candidate not-available).
- `JobStatusControls.test.tsx`: renders exactly the `allowed_transitions`.
- `ReferralCountSlot.test.tsx`: number versus localized unavailable message.
- RTL and bidi: `BidiText` sets `dir="auto"`; pages render under `ar` and `he`
  with `document.documentElement.dir = "rtl"` and contain no physical
  `left`/`right` classes (a lint-style grep test over the new files).
- `locales.test.ts`: scope presence for `referrer` and `jobs`, plus the existing
  identical-keys check for `ar` and `he`.
- `App.test` or `RouteGuard` tests: a Referrer cannot open admin or candidate
  routes, a Candidate cannot open admin or referrer routes, unauthenticated users
  go to sign-in.
- A source-scan test that no new file mentions an internal service address or
  `X-Internal`.
- `api.test.ts`: the narrow 403 exception described under Error Handling.

### Cross-service integration and contract testing

| Contract | Consumer-side test (job-service) | Provider-side test | Fixture |
|----------|----------------------------------|--------------------|---------|
| Session: `GET /auth/me` | `test_identity_client.py` validates `resolve_session` against `identity_me.v1.example.json` and the fault matrix | identity: existing auth tests plus a fixture check in `tests/contract/test_me_contract.py` | owned by identity-service |
| Referrer_Standing: single and batch | `test_identity_client.py` against `referrer_standing.v1.*.json` | identity: `tests/contract/test_standing_contract.py` validates real responses against the schema, Property 24 | owned by identity-service, copy vendored in job-service |
| Candidate own lifecycle: `GET /candidates/me` | `test_candidate_client.py` against `candidate_me.subset.json` (only `lifecycle_state` is read) | candidate: `tests/api/test_own_lifecycle_contract.py` | owned by candidate-service, subset copy in job-service |
| Job_Read_Contract | job-service `test_job_read_contract_fixture.py` (drift check, Property 24) | same service (it is the provider) | owned by job-service; specs 8, 10, 11 vendor it |
| Referral_Count_Source | `test_referral_counts.py` with a fake source returning values and faults | none until spec 8 | n/a |

Fixture copies can drift. Each side therefore keeps its own conformance test
against its copy, and a manual-run smoke test,
`tests/integration/test_live_peers.py`, runs only when `RUN_LIVE_PEER_TESTS=1`
and both peers plus Postgres are up locally. It registers and verifies a
Referrer, approves it through identity, creates a referral job, approves a
Candidate through candidate-service and browses the job. It is skipped
otherwise and never runs in CI.

Failure behavior from Requirements 6, 13, 14 and 15 is tested per peer contract
for timeout, unreachable and unexpected-response cases (Requirement 19.8):
referral writes and Referrer reads fail closed (503, no write), candidate
browsing fails closed (503, no jobs), the referral count degrades to
`unavailable`, and the admin list degrades to `referrer = null`.

### Checks required for a task to be done

Per affected backend service, from its directory: `uv run ruff check .`,
`uv run ruff format --check .`, `uv run mypy .`, `uv run pytest`. Affected
services are identity-service, job-service and (for the provider test only)
candidate-service, plus the `shared` package tests for the new templates.
Frontend: `npm run lint && npm run format:check && npm run typecheck && npm run
test && npm run build`. A cross-service change also runs the contract tests
above.

## Requirements Traceability

| Requirement | Design elements | Properties |
|-------------|-----------------|------------|
| 1 Referrer profile submission | identity `POST /referrers/me/profile`, `ReferrerService.submit_profile`, `referrer_profile` table, `referrer.profile_created` audit | 1, 2, 28 |
| 2 Own profile view and edit | `GET`/`PUT /referrers/me/profile`, `EDITABLE_STATES`, `ReferrerProfileSelf` | 1, 2, 3 |
| 3 Approval_State machine | `APPROVAL_TRANSITIONS`, `next_state`, row lock, audit row per transition | 3 |
| 4 Approval queue and decisions | `/admin/referrers/*`, queue ordering, `ReferrerNotifier`, shared templates | 3, 4, 5, 28 |
| 5 Referrer RBAC integration, standing contract | `/internal/v1/referrers/*`, `standing_from`, `require_internal_api_key`, no new Role | 6, 7, 24 |
| 6 Unapproved Referrers cannot post | `ReferrerJobService` gate, `referral_write_gate`, `IdentityClient`, no caching | 8, 28 |
| 7 Job model and validation | `job`, `job_skill`, `JobCreateIn`, `validate_job_fields`, `normalize_job_input` | 9, 10, 15 |
| 8 Job status lifecycle | `JOB_TRANSITIONS`, `decide`, `job_status_history` + trigger, row lock, `allowed_transitions` | 11, 12, 18, 20, 22 |
| 9 Job expiry | `is_open`, `ExpiryService`, `ExpiryTrigger`, `EXPIRY_*` settings, injected clock | 13, 14, 15 |
| 10 HL-posted jobs and edits | `/admin/jobs*`, `JobService.patch`, `job_edit_audit`, `extra="forbid"` | 16, 17, 28 |
| 11 Referral jobs and links | `/referrer/jobs*`, `JobScope`, `JobReferrerRead` | 16, 18, 20, 23 |
| 12 Job read contract | `/internal/v1/jobs*`, `JobContractRead`, fixtures, status semantics | 7, 19, 20, 21, 22, 23, 24 |
| 13 Referral count slot | `ReferralCountSource`, `referral_count_view`, `ReferralCountRead` | 26, 23 |
| 14 Admin jobs view | `AdminJobService`, `JobAdminListItem`, batch standing call | 19, 20, 23 |
| 15 Candidate job browsing | `CandidateJobService`, `CandidateClient`, `browsing_gate`, `JobCandidateRead` | 18, 19, 20, 23, 25 |
| 16 Authorization matrix | `require_role`, `JobScope`, per-audience schemas, matrix table | 18, 23, 27, 28 |
| 17 Cross-service contracts and ownership | `app/clients/`, boundary tests, `.env.example`, independent Alembic revisions | 24, 27 |
| 18 Frontend, i18n, RTL | routes, pages, hooks, `BidiText`, i18n scopes, `allowed_transitions`, interceptor exception | 11 (server list) |
| 19 Local-first operation and tests | Configuration, Testing Strategy, fixtures, no AWS | 3, 11, 14, 23, 24, 28 |

Criteria without a property (structure, concurrency, atomicity, UI, smoke) are
covered by the example, integration and static tests named in the Testing
Strategy.
