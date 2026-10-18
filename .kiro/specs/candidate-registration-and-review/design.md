# Design Document

**Status:** approved (2026-10-18)

## Overview

This design implements candidate registration, the candidate lifecycle, the
HasoubLabs (HL) review process, and the append-only candidate timeline for
Hasoub Talent Bridge, entirely inside **`candidate-service`**. It covers the
candidate registration profile, self-service profile read/edit, the six-state
lifecycle state machine, the HL_Admin review queue, admin approve and admin
decline (with a candidate-visible decline message and a notification seam), the
configurable cooling period with re-registration, two-layer server-side
authorization, and the one cross-service dependency on `identity-service` for
account and role confirmation.

`candidate-service` is the **sole owning service** for everything this feature
persists: the `Candidate_Record`, the `Candidate_Profile`, the `Lifecycle_State`
machine and its transition table, the decline message and decline time, and the
append-only `Candidate_Timeline`. `identity-service` remains the source of
truth for accounts, roles and sessions; this service never owns, duplicates or
stores authentication state. The two are linked **only** by the
`Account_Identifier` string that `identity-service` issues
(Requirements 10.1, 10.2).

The central cross-service decision, driven by Requirement 10, is that all
account/role information is obtained through a single narrow abstraction — the
**IdentityClient** — that consumes `identity-service`'s published REST/OpenAPI
contract. `candidate-service` never reads or writes `identity-service`'s
database or schema (Requirement 10.3), and there is **no cross-service foreign
key**. The client has a configurable request timeout not exceeding 10 seconds;
a timeout, error or unreachable dependency is treated as "dependency
unavailable" and the dependent request is rejected while every `Candidate_Record`
is left unchanged (Requirements 10.5, 10.6).

Key decisions made between alternatives:

- **Lifecycle as a data-driven transition table, not branching code.** The set
  of permitted `(from, to)` transitions is declared as data and the
  state-machine component validates every requested transition against it
  (`structure.md`: "the transition table as data and a timeline entry per
  transition"). This makes the permitted-set, terminal states and
  no-automatic-approve/decline rules a single source of truth and keeps
  Requirement 3 directly auditable.
- **One timeline entry per transition, written in the same transaction as the
  state change.** Every state change and review action appends exactly one
  `Candidate_Timeline` entry with actor and timestamp, committed atomically with
  the record mutation so the two can never diverge
  (Requirements 1.7, 3.4, 8.1). A rejected transition writes nothing
  (Requirement 3.3).
- **Role-restricted response shapes are separate Pydantic schemas**, never one
  schema with fields blanked out (`structure.md`). `CandidateRecordAdmin` and
  `TimelineEntryAdmin` carry fields an admin may see; `CandidateRecordSelf` and
  `TimelineEntrySelf` structurally cannot carry `Internal_Review_Rationale`. The
  privacy invariant is enforced by type, not by runtime masking
  (Requirements 2.7, 6.7, 8.6).
- **Two-layer authorization (router role dependency + service-layer rule),
  always both**, per `structure.md` and Requirement 9. The router rejects wrong
  roles; the service layer independently re-checks the acting role for
  admin-only actions and applies the row-level ownership rule for candidate
  reads, so neither layer alone can be bypassed.
- **Notification as an outbound seam with a local no-op/logging
  implementation.** Decline issues a `Notification` through a `Notifier`
  interface. The real delivery mechanics are owned by `transactional-email`
  (spec 3); here the seam has a local logging implementation only. Decline is
  durable: a notification failure never rolls back the `Declined` state, stored
  message or timeline entry (Requirement 6.6). **No AWS resource is designed,
  required or contacted.**
- **Current-record semantics for re-registration.** An `Account_Identifier` has
  at most one *current* `Candidate_Record`. After a cooling period elapses,
  re-registration creates a new current record that supersedes the prior
  `Declined` record rather than mutating the terminal record
  (Requirement 7.4), preserving the append-only history.

New dependencies (all permissive-licensed, no AGPL) added to
`backend/services/candidate-service/pyproject.toml`:

- **httpx** (BSD-3-Clause) — async HTTP client for the typed `IdentityClient`.
  Already present as a dev dependency for the test ASGI transport; this design
  promotes it to a runtime dependency. Chosen over `aiohttp` because it is
  already in use, has first-class async support, timeouts and a test transport,
  and is permissively licensed.
- **Hypothesis** (MPL-2.0, permissive) — property-based testing library for the
  Correctness Properties (test/dev dependency only).

This is a single-service design with exactly one cross-service dependency. No
other service is modified and no new microservice is introduced.

## Architecture

`candidate-service` keeps the standard layered layout
(`app/api` → `app/services` → `app/models`/`app/db`), with outbound calls
isolated in `app/clients`. Routers stay thin and carry RBAC dependencies; all
business rules — registration, validation, the lifecycle machine, the review
queue, approve/decline, cooling-period evaluation and the row-level ownership
rule — live in the service layer with no FastAPI imports. The `IdentityClient`
is the only place `identity-service`'s address or contract is known, and the
`Notifier` is the only outbound notification seam.

```mermaid
graph TD
    FE[Frontend SPA<br/>single public API origin<br/>Session carries Account_Identifier + Role] -->|HTTP| API

    subgraph candidate-service
        API[app/api routers<br/>thin + RBAC deps]
        DEP[app/api/deps.py<br/>get_current_session / require_role]
        CSVC[app/services/candidates.py<br/>CandidateService]
        LSM[app/services/lifecycle.py<br/>LifecycleStateMachine<br/>transition table as data]
        TSVC[app/services/timeline.py<br/>TimelineService append-only]
        NOTIF{{Notifier seam}}
        API --> DEP
        DEP --> IDC
        API --> CSVC
        CSVC --> LSM
        CSVC --> TSVC
        CSVC --> NOTIF
        CSVC --> MODELS[app/models<br/>CandidateRecord, CandidateTimelineEntry]
        MODELS --> DB[(candidate DB<br/>own schema + Alembic)]
        IDC[app/clients/identity.py<br/>IdentityClient typed]
        CSVC --> IDC
        NOTIF -.local logging impl now.-> LOG[LoggingNotifier]
        NOTIF -.future, spec 3.-> EMAIL[transactional-email]
    end

    IDC -->|REST/OpenAPI contract<br/>timeout <= 10s| IDSVC[identity-service<br/>accounts, roles, sessions<br/>SOURCE OF TRUTH]
    IDSVC --- IDDB[(identity DB<br/>NOT accessed directly)]

    style EMAIL stroke-dasharray: 5 5
    style IDDB stroke-dasharray: 5 5
```

**Data ownership (AGENTS.md multi-service rule).**
`candidate-service` owns the candidate domain: `Candidate_Record`,
`Candidate_Profile`, `Lifecycle_State`, decline message/time and
`Candidate_Timeline`, in its own database/schema with its own Alembic history.
`identity-service` owns accounts, roles and sessions. The only link is the
`Account_Identifier` string, stored on `Candidate_Record` as a plain value with
**no cross-service foreign key** (cross-service FKs are forbidden; a service may
not reference another service's tables). Account or role facts are never cached
as canonical data; they are fetched per dependent request through the
`IdentityClient` (Requirements 10.1–10.4).

**Cross-service contract consumed from `identity-service`.** The
`IdentityClient` consumes `identity-service`'s published contract to (a) confirm
the acting session's `Account_Identifier` and `Role`, and (b) confirm that a
registering account's `Role` is `Candidate`. The contract is addressed by a
configured base URL; no internal address is ever placed in a response returned
to the Frontend (Requirement 10.8).

**Failure/error behavior for the identity dependency.** If the contract does
not respond within the configured timeout (≤ 10 s), returns an error, or is
unreachable, the `IdentityClient` raises `IdentityUnavailableError`;
`CandidateService` maps it to a `dependency-unavailable` error, performs no
mutation, and leaves every `Candidate_Record` unchanged
(Requirements 10.5, 10.6). If the contract confirms the registering account's
role is not `Candidate`, registration is rejected with a not-a-candidate error
and no record is created (Requirement 10.7).

## Components and Interfaces

### Thin routers — candidate self endpoints

- **Responsibility:** Expose the candidate-facing surface: register a profile,
  read own record, update own profile. Routers only validate request shape via
  Pydantic, resolve the `Session` and role dependency, and delegate to
  `CandidateService`. They return role-appropriate schemas
  (`CandidateRecordSelf`).
- **Location:** `app/api/candidates.py`, included in `app/api/router.py`.
- **Interface (sketch):**

```python
@router.post("/candidates", status_code=201)          # register (role Candidate)
async def register(body: CandidateProfileIn, session=Depends(require_role(Role.CANDIDATE))) -> CandidateRecordSelf: ...

@router.get("/candidates/me")                          # read own record
async def read_me(session=Depends(get_current_session)) -> CandidateRecordSelf: ...

@router.put("/candidates/me/profile")                  # edit own profile
async def update_me(body: CandidateProfileIn, session=Depends(get_current_session)) -> CandidateRecordSelf: ...
```

- **Depends on:** `app/api/deps.py`, `CandidateService`, candidate schemas.

### Thin routers — admin review endpoints

- **Responsibility:** Expose the HL_Admin review surface: list the review queue,
  read any record, move a `Registered` record into review, approve, decline,
  and read the full timeline. Every handler is gated by `require_role(HL_Admin)`
  and returns admin schemas (`CandidateRecordAdmin`, `TimelineEntryAdmin`).
- **Location:** `app/api/admin_review.py`, included in `app/api/router.py`.
- **Interface (sketch):**

```python
dep = Depends(require_role(Role.HL_ADMIN))

@router.get("/admin/review-queue")                      async def queue(session=dep) -> list[CandidateRecordAdmin]: ...
@router.get("/admin/candidates/{record_id}")            async def get_one(record_id: UUID, session=dep) -> CandidateRecordAdmin: ...
@router.post("/admin/candidates/{record_id}/review")    async def move_to_review(record_id: UUID, session=dep) -> CandidateRecordAdmin: ...
@router.post("/admin/candidates/{record_id}/approve")   async def approve(record_id: UUID, session=dep) -> CandidateRecordAdmin: ...
@router.post("/admin/candidates/{record_id}/decline")   async def decline(record_id: UUID, body: DeclineIn, session=dep) -> CandidateRecordAdmin: ...
@router.get("/admin/candidates/{record_id}/timeline")   async def timeline(record_id: UUID, session=dep) -> list[TimelineEntryAdmin]: ...
```

- **Depends on:** `app/api/deps.py`, `CandidateService`, admin schemas.

### RBAC dependencies

- **Responsibility:** Authentication before authorization for every protected
  endpoint. `get_current_session` resolves the acting `Session`
  (`Account_Identifier` + `Role`) by presenting the inbound credentials to
  `identity-service` through the `IdentityClient`; it raises **401** when there
  is no authenticated session (Requirement 9.6) and when the resolved role is
  outside the three recognized values (Requirement 9.7, surfaced as 403 per the
  requirement). `require_role(*allowed)` depends on `get_current_session`, so an
  unauthenticated request can only ever yield 401, never 403.
- **Location:** `app/api/deps.py`.
- **Interface:**

```python
async def get_current_session(...) -> Session: ...          # 401 if unauthenticated / dependency unavailable
def require_role(*allowed: Role) -> Callable[..., Awaitable[Session]]: ...   # 401 first, then 403 on role mismatch
```

- **Depends on:** `IdentityClient`, `Role` enum, `Session`.

### CandidateService

- **Responsibility:** All candidate business rules: register a profile
  (uniqueness, required/optional field validation, atomic record + timeline
  creation), read/edit own profile with the editable-state guard, move into
  review, approve, decline (message bounds, store message + decline time, issue
  notification, remain durable on notification failure), evaluate the cooling
  period and perform superseding re-registration, and apply the service-layer
  authorization rules (admin re-check, row-level ownership filter). It calls the
  `IdentityClient` where account/role confirmation is required and persists
  record + timeline atomically.
- **Location:** `app/services/candidates.py` (no FastAPI imports).
- **Interface (selected):**

```python
async def register(self, *, session: Session, profile: CandidateProfileIn) -> CandidateRecord: ...
async def read_own(self, *, session: Session) -> CandidateRecord: ...
async def update_own_profile(self, *, session: Session, profile: CandidateProfileIn) -> CandidateRecord: ...
async def list_review_queue(self, *, session: Session) -> list[CandidateRecord]: ...
async def get_record_admin(self, *, session: Session, record_id: UUID) -> CandidateRecord: ...
async def move_to_review(self, *, session: Session, record_id: UUID) -> CandidateRecord: ...
async def approve(self, *, session: Session, record_id: UUID) -> CandidateRecord: ...
async def decline(self, *, session: Session, record_id: UUID, message: str) -> CandidateRecord: ...
def visible_records(self, *, session: Session, query): ...   # row-level ownership rule
```

- **Depends on:** `LifecycleStateMachine`, `TimelineService`, `IdentityClient`,
  `Notifier`, models, settings, the async DB session.

### LifecycleStateMachine

- **Responsibility:** The single source of truth for permitted transitions.
  Holds the permitted `(from, to)` set as data, exposes `can_transition` and a
  `transition` that validates and returns the resulting state or raises
  `TransitionNotPermitted`. Encodes terminal states (`Placed`, `Declined` have
  no outgoing transition) and the invariant that transitions to
  `Approved_Active` and `Declined` require an explicit admin action (never an
  automatic path). A rejected transition mutates nothing and causes no timeline
  entry.
- **Location:** `app/services/lifecycle.py` (pure, no FastAPI, no DB).
- **Interface:**

```python
PERMITTED: frozenset[tuple[LifecycleState, LifecycleState]] = frozenset({
    (REGISTERED, UNDER_REVIEW),
    (UNDER_REVIEW, ONE_ON_ONE_SCHEDULED),
    (ONE_ON_ONE_SCHEDULED, APPROVED_ACTIVE),
    (APPROVED_ACTIVE, PLACED),
    (UNDER_REVIEW, DECLINED),
    (ONE_ON_ONE_SCHEDULED, DECLINED),
})
def can_transition(self, frm: LifecycleState, to: LifecycleState) -> bool: ...
def transition(self, frm: LifecycleState, to: LifecycleState) -> LifecycleState: ...  # raises TransitionNotPermitted
```

- **Depends on:** `LifecycleState` enum only.

### TimelineService

- **Responsibility:** Append `Candidate_Timeline` entries and read them back in
  order. Append-only: it offers no update or delete path, so an existing entry
  cannot be modified or removed (and any attempt is rejected, leaving entries
  unchanged). Reads return entries chronologically ascending by timestamp with a
  stable tie-break by append order (a monotonic sequence column).
- **Location:** `app/services/timeline.py`.
- **Interface:**

```python
async def append(self, *, record_id: UUID, event_type: TimelineEventType,
                 from_state: LifecycleState | None, to_state: LifecycleState | None,
                 actor_id: str, at: datetime) -> CandidateTimelineEntry: ...
async def list_for_record(self, *, record_id: UUID) -> list[CandidateTimelineEntry]: ...
```

- **Depends on:** models, the async DB session. Append is always invoked inside
  the same transaction as the triggering mutation.

### IdentityClient (typed outbound client)

- **Responsibility:** The only place `identity-service`'s address and contract
  are known. Confirms the acting session's `Account_Identifier` and `Role`, and
  confirms a registering account's role. Enforces a configured request timeout
  (≤ 10 s); on timeout, transport error, or non-success response it raises
  `IdentityUnavailableError`. It never exposes the internal `identity-service`
  address in any value returned toward the Frontend.
- **Location:** `app/clients/identity.py`.
- **Interface:**

```python
class IdentityClient(Protocol):
    async def resolve_session(self, credentials: str) -> Session: ...     # raises IdentityUnavailableError / Unauthenticated
    async def get_account_role(self, account_id: str) -> Role: ...        # raises IdentityUnavailableError
```

- **Depends on:** httpx `AsyncClient`, settings (`IDENTITY_SERVICE_BASE_URL`,
  `IDENTITY_CLIENT_TIMEOUT_SECONDS`).

### Notifier (outbound notification seam)

- **Responsibility:** Issue a `Notification` to a candidate carrying the
  decline message. A seam only; real delivery is owned by `transactional-email`
  (spec 3). The local implementation logs the intent. Issuing is best-effort
  with respect to durability: `CandidateService.decline` commits the `Declined`
  state, stored message and timeline entry first, then issues the notification;
  a failure is caught and does not roll back the committed decline
  (Requirement 6.6).
- **Location:** `app/services/notifications.py` (`Notifier` protocol +
  `LoggingNotifier`).
- **Interface:**

```python
class Notifier(Protocol):
    async def notify_decline(self, *, account_id: str, message: str) -> None: ...
```

- **Depends on:** logging only. No AWS, no email transport.

### Role-restricted schemas

- **Responsibility:** Enforce the privacy invariant by type. Admin and
  candidate representations are distinct Pydantic models so a candidate-facing
  payload structurally cannot carry `Internal_Review_Rationale`.
- **Location:** `app/schemas/candidate.py`, `app/schemas/timeline.py`.
- **Shapes:**
  - `CandidateProfileIn` — validated request body (required + optional fields
    with the bounds from Requirements 1.2, 1.3).
  - `CandidateRecordSelf` — profile + lifecycle state + the candidate-visible
    decline message when declined; **no** internal rationale field exists on
    this model.
  - `CandidateRecordAdmin` — everything an admin may see for the record.
  - `TimelineEntrySelf` / `TimelineEntryAdmin` — candidate vs admin timeline
    representations; the self shape omits any internal-rationale content.
  - `DeclineIn` — `{ message: str }` validated to 1..2000 chars after trimming.

  (Full admin-notes detail is owned by `candidate-file-and-admin-notes`,
  spec 6; here the internal-rationale seam is kept minimal, but the self schemas
  are guaranteed never to carry it.)

## Data Models

All tables live in `candidate-service`'s own database/schema, declared on the
existing `Base` in `app/db/base.py`, with one autogenerated Alembic revision per
schema-changing task in `candidate-service/alembic/versions/`. Timestamps are
timezone-aware UTC. There is **no foreign key to `identity-service`**:
`account_identifier` is a plain stored string, because cross-service foreign
keys are forbidden and this service may not reference another service's tables.

```python
class LifecycleState(str, enum.Enum):
    REGISTERED = "Registered"
    UNDER_REVIEW = "Under_Review"
    ONE_ON_ONE_SCHEDULED = "One_on_One_Scheduled"
    APPROVED_ACTIVE = "Approved_Active"
    PLACED = "Placed"
    DECLINED = "Declined"

class TimelineEventType(str, enum.Enum):
    REGISTERED = "registered"
    REREGISTERED = "re_registered"
    MOVED_TO_REVIEW = "moved_to_review"
    SCHEDULED_ONE_ON_ONE = "scheduled_one_on_one"   # modeled; driven by spec 5
    APPROVED = "approved"
    DECLINED = "declined"
    PLACED = "placed"                                # modeled; driven by spec 8

# app/models/candidate_record.py
class CandidateRecord(Base):
    id: Mapped[UUID]                     # PK, server default uuid4
    account_identifier: Mapped[str]      # plain string link to identity account; NO cross-service FK
    is_current: Mapped[bool]             # True for the account's current record
    # --- required profile fields (R1.2) ---
    full_name: Mapped[str]               # trimmed non-empty, <= 200
    contact_email: Mapped[str]           # valid email, <= 254
    phone_number: Mapped[str]            # 7..20 chars, digits + optional leading '+'
    location: Mapped[str]                # trimmed non-empty, <= 100
    years_experience: Mapped[int]        # 0..60 inclusive
    # --- optional profile fields (R1.3) ---
    desired_title: Mapped[str | None]    # <= 150
    key_skills: Mapped[list[str] | None] # <= 50 entries, each <= 60   (JSONB)
    preferred_languages: Mapped[list[str] | None]  # <= 20 entries, each <= 60 (JSONB)
    profile_url: Mapped[str | None]      # valid URL, <= 2048
    summary: Mapped[str | None]          # <= 2000
    # --- lifecycle & review ---
    lifecycle_state: Mapped[LifecycleState]
    decline_message: Mapped[str | None]  # candidate-visible; set only on Declined (R6.1)
    declined_at: Mapped[datetime | None] # recorded decline time for cooling-period eval (R6.5, R7.3)
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]
    # Invariants:
    #  - at most one row per account_identifier with is_current = True
    #    (partial unique index on (account_identifier) WHERE is_current),
    #    giving one-to-one current-record semantics (R1.5).
    #  - exactly one lifecycle_state value (R3.1).

# app/models/candidate_timeline.py
class CandidateTimelineEntry(Base):
    id: Mapped[UUID]                     # PK
    seq: Mapped[int]                     # monotonic per-record append order; stable tie-break (R8.4)
    record_id: Mapped[UUID]              # FK -> candidate_record.id (same-service FK, allowed)
    event_type: Mapped[TimelineEventType]
    from_state: Mapped[LifecycleState | None]
    to_state: Mapped[LifecycleState | None]
    actor_id: Mapped[str]                # acting Account_Identifier (R8.1)
    created_at: Mapped[datetime]         # event timestamp (R8.1)
    # Append-only: no update/delete path exposed (R8.2, R8.3).
    # Internal_Review_Rationale is NOT stored on this entry; candidate-facing
    # timeline representation uses TimelineEntrySelf which cannot carry it (R8.6).
```

### Session (in-memory, not a table)

```python
@dataclass(frozen=True)
class Session:
    account_identifier: str
    role: Role            # resolved via IdentityClient; one of the three values
```

### One-to-one current-record & re-registration semantics

An `Account_Identifier` has at most one record with `is_current = True`
(partial unique index), so a second registration while a current record exists
is a conflict (Requirement 1.5). On re-registration after a cooling period, the
prior `Declined` record is left intact (it is terminal and append-only) and its
`is_current` flag is cleared as the new `Registered` record is inserted with
`is_current = True`, atomically — the new record supersedes the prior one as the
account's current record (Requirement 7.4). A new timeline entry
(`re_registered`) is appended for the new record (Requirement 7.5).

### New configuration keys (documented in `.env.example`)

| Key | Purpose | Local default / placeholder |
|-----|---------|-----------------------------|
| `IDENTITY_SERVICE_BASE_URL` | base URL of the identity-service contract | `http://localhost:8001` |
| `IDENTITY_CLIENT_TIMEOUT_SECONDS` | identity request timeout, must be ≤ 10 | `5` |
| `COOLING_PERIOD_DAYS` | re-registration cooling period | `180` (≈ six months) |
| `NOTIFIER` | notification seam implementation selector | `logging` |

The cooling period is resolved as a non-negative duration; an absent,
non-numeric or negative value falls back to the six-month default
(Requirements 7.1, 7.2). No key's absence blocks local development, and no AWS
key exists.

## Sequence / Data Flow

### Registration with identity confirmation

```mermaid
sequenceDiagram
    participant FE as Frontend
    participant API as Router (+require_role Candidate)
    participant SVC as CandidateService
    participant IDC as IdentityClient
    participant IDSVC as identity-service
    participant DB as candidate DB

    FE->>API: POST /candidates {profile}
    API->>IDC: resolve_session(credentials)
    IDC->>IDSVC: GET session (timeout <= 10s)
    alt dependency unavailable / timeout / error
        IDC-->>API: IdentityUnavailableError
        API-->>FE: 503 dependency-unavailable (no record changed)
    else role not Candidate
        IDSVC-->>IDC: role != Candidate
        API-->>FE: 403 not-a-candidate (no record)
    else Candidate session
        API->>SVC: register(session, profile)
        SVC->>SVC: validate required/optional fields (R1.2/1.3/1.4)
        SVC->>DB: find current record for account_identifier
        alt current record exists
            SVC-->>API: 409 conflict (no second record)
        else prior Declined within cooling period
            SVC-->>API: 409 cooling-period (earliest-permitted time)
        else create
            SVC->>DB: INSERT CandidateRecord(Registered) + TimelineEntry (atomic)
            SVC-->>API: CandidateRecordSelf
            API-->>FE: 201
        end
    end
```

### Admin decline issuing a notification (durable)

```mermaid
sequenceDiagram
    participant FE as Frontend (HL_Admin)
    participant API as Router (+require_role HL_Admin)
    participant SVC as CandidateService
    participant LSM as LifecycleStateMachine
    participant DB as candidate DB
    participant N as Notifier

    FE->>API: POST /admin/candidates/{id}/decline {message}
    API->>SVC: decline(session, id, message)
    SVC->>SVC: validate message 1..2000 trimmed (R6.4)
    SVC->>LSM: transition(current -> Declined)
    alt not permitted from current state
        LSM-->>SVC: TransitionNotPermitted
        SVC-->>API: 409 (state unchanged, no timeline)
    else permitted
        SVC->>DB: UPDATE Declined + store message + declined_at + TimelineEntry (atomic COMMIT)
        SVC->>N: notify_decline(account_id, message)
        alt notification fails
            N-->>SVC: error (caught)
            Note over SVC,DB: Declined state, message, timeline all retained (R6.6)
        end
        SVC-->>API: CandidateRecordAdmin
        API-->>FE: 200
    end
```

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all
valid executions of a system — essentially, a formal statement about what the
system should do. Properties serve as the bridge between human-readable
specifications and machine-verifiable correctness guarantees.*

The properties below were derived from the acceptance-criteria prework and
consolidated to remove redundancy. They target the service layer, the lifecycle
state machine, the timeline, the schema boundary and the `IdentityClient`
contract — the parts with meaningful input variation. Router wiring, "no
internal address exposed", and the no-AWS constraint are covered by example,
integration and smoke tests in the Testing Strategy instead, since they do not
express a useful "for all inputs" statement.

### Property 1: Registration creates exactly one current record with an atomic timeline entry

*For any* Candidate session whose `Account_Identifier` has no current
`Candidate_Record` and *any* valid profile, registering creates exactly one
`Candidate_Record` with `Lifecycle_State` `Registered` linked to that
`Account_Identifier`, together with exactly one `Candidate_Timeline` entry for
the creation, such that either both are persisted or neither is.

**Validates: Requirements 1.1, 1.7**

### Property 2: Required and optional field validation enforces the bounds

*For any* profile submission, it is accepted iff every required field is present
and within its bound (name trimmed 1..200, email valid ≤ 254, phone 7..20 of
digits with optional leading `+`, location trimmed 1..100, experience integer
0..60) and every provided optional field is within its bound (title ≤ 150,
skills ≤ 50 × ≤ 60, languages ≤ 20 × ≤ 60, URL valid ≤ 2048, summary ≤ 2000);
otherwise it is rejected with a validation error naming each offending field and
no `Candidate_Record` is created or changed.

**Validates: Requirements 1.2, 1.3, 1.4, 2.4**

### Property 3: Duplicate current record is always a conflict

*For any* `Account_Identifier` that already has a current `Candidate_Record`, a
further registration is rejected with a conflict and no second current record is
created for that `Account_Identifier`.

**Validates: Requirements 1.5**

### Property 4: Registration is gated to the Candidate role

*For any* session whose role is not `Candidate`, registration is rejected with a
forbidden result and no `Candidate_Record` is created.

**Validates: Requirements 1.6**

### Property 5: A candidate reads and edits only its own record

*For any* two distinct `Account_Identifier`s, a Candidate session may read and
update the record linked to its own `Account_Identifier` and is rejected with a
forbidden result when requesting or updating a record linked to a different
`Account_Identifier`, leaving that other record unchanged.

**Validates: Requirements 2.1, 2.2, 2.6, 9.4, 9.5**

### Property 6: Profile is editable only in pre-terminal review states

*For any* own `Candidate_Record`, a valid profile update is applied iff the
`Lifecycle_State` is `Registered`, `Under_Review` or `One_on_One_Scheduled`;
in any other state the update is rejected with a not-editable result and the
profile is left unchanged.

**Validates: Requirements 2.3, 2.5**

### Property 7: Candidate representations never carry internal rationale

*For any* `Candidate_Record` and *any* timeline, the candidate-facing
representation (`CandidateRecordSelf` / `TimelineEntrySelf`) contains no
`Internal_Review_Rationale`, while the candidate-visible decline message (when
declined) is present.

**Validates: Requirements 2.7, 6.7, 8.6**

### Property 8: Only the permitted transition set is applied; rejections change nothing

*For any* `(from, to)` state pair, the state machine applies the transition iff
the pair is one of the six permitted transitions; every other requested
transition is rejected with a not-permitted result, leaves the
`Lifecycle_State` unchanged, and appends no timeline entry.

**Validates: Requirements 3.1, 3.2, 3.3**

### Property 9: Every applied transition appends exactly one timeline entry

*For any* applied `Lifecycle_State` transition, exactly one `Candidate_Timeline`
entry is appended capturing the originating state, the resulting state, the
acting actor identifier and the timestamp.

**Validates: Requirements 3.4, 5.5, 8.1**

### Property 10: Approve and decline never happen automatically

*For any* sequence of non-admin operations, no `Candidate_Record` ever reaches
`Approved_Active` or `Declined`; those states are reached only through an
explicit HL_Admin approve or decline action.

**Validates: Requirements 3.5**

### Property 11: Placed and Declined are terminal

*For any* `Candidate_Record` whose `Lifecycle_State` is `Placed` or `Declined`,
every requested transition is rejected and the state is left unchanged.

**Validates: Requirements 3.6**

### Property 12: Concurrent transitions apply at most one

*For any* `Candidate_Record` and *any* set of transitions requested
concurrently, at most one is applied and every other is rejected, so the record
retains exactly one `Lifecycle_State`.

**Validates: Requirements 3.7**

### Property 13: Review queue is deterministic, role-gated and empty when none pending

*For any* set of `Candidate_Record`s and *any* HL_Admin session, the review
queue returns exactly the records whose state is `Under_Review`, in the same
deterministic order (by the time each entered `Under_Review`) across repeated
requests over the same data, and is empty when none are `Under_Review`; for a
non-admin session it is rejected with a forbidden result and returns no record.

**Validates: Requirements 4.1, 4.2**

### Property 14: Move-to-review requires the Registered state

*For any* `Candidate_Record`, an HL_Admin move-to-review sets the state to
`Under_Review` and records the transition iff the record is `Registered`;
otherwise it is rejected and the state is left unchanged.

**Validates: Requirements 4.3, 4.4**

### Property 15: Admin record fetch returns any record or not-found

*For any* HL_Admin session, requesting an existing record returns it regardless
of the owning `Account_Identifier`, and requesting a non-existent record is
rejected with a not-found result returning no record.

**Validates: Requirements 4.5, 4.6**

### Property 16: Approve transitions only from One-on-one Scheduled

*For any* approve action by an HL_Admin, the record transitions to
`Approved_Active` with one appended timeline entry iff its state is
`One_on_One_Scheduled`; approve by a non-admin is forbidden, approve from any
other state is a conflict, and approve of a non-existent record is not-found —
each leaving the state unchanged and creating/altering no record.

**Validates: Requirements 5.1, 5.2, 5.3, 5.4, 5.5**

### Property 17: Decline enforces message bounds, state, role and records decline time

*For any* decline action by an HL_Admin with a message of trimmed length 1..2000
against a record in `Under_Review` or `One_on_One_Scheduled`, the record
transitions to `Declined`, stores the message, records the decline time, and
appends one timeline entry; a message of trimmed length 0 or > 2000 is a
validation error, a non-admin is forbidden, and a record not in those two states
is rejected — each leaving the state unchanged.

**Validates: Requirements 6.1, 6.2, 6.3, 6.4, 6.5**

### Property 18: Decline is durable across notification failure

*For any* decline that transitions a record to `Declined`, if issuing the
notification fails the record still retains the `Declined` state, the stored
decline message and the recorded timeline entry.

**Validates: Requirements 6.6**

### Property 19: Cooling period computes the earliest re-registration and defaults safely

*For any* most-recent `Declined` record and *any* submission time, re-registration
is rejected with the earliest permitted time (decline time + cooling period)
while elapsed time is less than the cooling period, and succeeds — creating a new
current `Registered` record that supersedes the prior `Declined` record with a
`re_registered` timeline entry — once elapsed time is greater than or equal to
the cooling period; and *for any* absent, non-numeric or negative configured
value, the six-month default is used.

**Validates: Requirements 7.1, 7.2, 7.3, 7.4, 7.5**

### Property 20: The timeline is append-only and chronologically ordered

*For any* `Candidate_Record`, no operation modifies or removes an existing
`Candidate_Timeline` entry (any such attempt is rejected, leaving all entries
unchanged), and reading the timeline returns all entries for that record
ascending by timestamp with a stable tie-break by append order.

**Validates: Requirements 8.2, 8.3, 8.4**

### Property 21: Timeline access is role- and ownership-gated

*For any* `Candidate_Record`, the timeline is returned to an HL_Admin session and
to the Candidate that owns the record, and is rejected with a forbidden result
for a session that is neither HL_Admin nor the owner, returning no entry.

**Validates: Requirements 8.5**

### Property 22: Two-layer authorization and row-level ownership hold independently of the router

*For any* admin-only action, it succeeds iff the acting role is `HL_Admin` when
checked at the service layer and is forbidden otherwise; and *for any* set of
`Candidate_Record`s, the service-layer row rule returns all records for an
`HL_Admin` session and exactly the owner's records for a `Candidate` session —
both independently of any router check.

**Validates: Requirements 9.1, 9.2, 9.3, 9.4, 9.8**

### Property 23: Unknown or absent session yields unauthenticated, before any role check

*For any* request with no authenticated session, the result is unauthenticated
(401) and the protected logic does not run; *for any* request whose resolved
role is not one of the three recognized values, the request is rejected and the
protected logic does not run.

**Validates: Requirements 9.6, 9.7**

### Property 24: Identity dependency failures leave every record unchanged

*For any* dependent request, if the `identity-service` contract does not respond
within the configured timeout (≤ 10 s), returns an error, or is unavailable, the
request is rejected with a dependency-unavailable error and every
`Candidate_Record` is left unchanged; and if the contract confirms the
registering account's role is not `Candidate`, the request is rejected with a
not-a-candidate error and no record is created.

**Validates: Requirements 10.5, 10.6, 10.7**

### Property 25: Identity linkage is by Account_Identifier only, through the typed client

*For any* account/role confirmation, the value used in the dependent request is
the `Account_Identifier` and `Role` returned by the `IdentityClient` consuming
`identity-service`'s contract; `candidate-service` stores no account credential
or role definition and reads no `identity-service` table directly.

**Validates: Requirements 10.1, 10.2, 10.3, 10.4**

## Error Handling

All API errors share one envelope so the frontend can branch consistently:

```json
{ "error": { "code": "string", "message": "i18n-safe string", "field": "optional" } }
```

- **401 vs 403.** 401 means "not authenticated" (no session, or the identity
  dependency could not establish one); 403 means "authenticated but not
  permitted" (wrong role, or not the record owner). `require_role` depends on
  `get_current_session`, so an unauthenticated request can never surface as 403.
- **Dependency unavailable.** A timeout (≤ 10 s), transport error or
  non-success from `identity-service` is a 503 `dependency-unavailable`; no
  mutation occurs.
- **Privacy.** Candidate-facing responses use the self schemas, which cannot
  carry `Internal_Review_Rationale`.

| Situation | Detection | Response | Requirement |
|-----------|-----------|----------|-------------|
| Missing/invalid required field or out-of-bounds field | Pydantic + service validation | 422 validation error, `field` per offender; no record change | 1.2, 1.3, 1.4, 2.4 |
| Registration by non-Candidate role | service role check | 403 forbidden, no record | 1.6 |
| Second registration while current record exists | partial unique index / current-record lookup | 409 conflict, no second record | 1.5 |
| Candidate requests/edits another's record | service row-level rule | 403 forbidden, record unchanged | 2.2, 2.6, 9.5 |
| Profile edit in non-editable state | lifecycle-state guard | 409 not-editable, profile unchanged | 2.5 |
| Transition not in permitted set | `LifecycleStateMachine.transition` | 409 not-permitted, state unchanged, no timeline | 3.3 |
| Transition from terminal state | permitted set (terminal has none) | 409 not-permitted, state unchanged | 3.6 |
| Concurrent transitions on one record | row lock / version guard | at most one applied; others 409 | 3.7 |
| Review queue by non-admin | `require_role` + service re-check | 403 forbidden, no record | 4.2 |
| Move-to-review from non-Registered | lifecycle-state guard | 409, state unchanged | 4.4 |
| Admin fetch of non-existent record | record lookup miss | 404 not-found | 4.6 |
| Approve by non-admin | service actor-role check (+ router dep) | 403 forbidden, state unchanged | 5.2 |
| Approve from non-`One_on_One_Scheduled` | permitted set | 409 conflict (names current state), state unchanged | 5.3 |
| Approve of non-existent record | record lookup miss | 404 not-found, nothing altered | 5.4 |
| Decline by non-admin | service actor-role check | 403 forbidden, state unchanged | 6.2 |
| Decline from invalid state | lifecycle-state guard | 409, state unchanged | 6.3 |
| Decline message trimmed length 0 or > 2000 | message validation | 422 validation error, `field: message`, state unchanged | 6.4 |
| Notification issuance fails after decline commit | caught in `decline` | decline retained (Declined, message, timeline) | 6.6 |
| Re-registration before cooling period elapsed | decline time + cooling period | 409 with earliest-permitted time, no record | 7.3 |
| Attempt to modify/remove a timeline entry | no update/delete path | rejected, entries unchanged | 8.3 |
| Timeline request by non-admin, non-owner | role + ownership check | 403 forbidden, no entry | 8.5 |
| Admin-only action at service layer by non-admin | service actor-role re-check | 403 forbidden, protected logic not run | 9.2 |
| No authenticated session | `get_current_session` | 401, logic not run | 9.6 |
| Resolved role outside the three values | role validation | 403, logic not run | 9.7 |
| identity-service timeout/error/unreachable | `IdentityClient` → `IdentityUnavailableError` | 503 dependency-unavailable, no record change | 10.5, 10.6 |
| identity confirms role != Candidate on register | `IdentityClient` role result | 403/422 not-a-candidate, no record | 10.7 |

The frontend maps 401 → clear session + redirect to sign-in, 403 →
not-authorized view, and 503 → a retryable "service unavailable" message.

## Testing Strategy

Per-service commands (run from
`backend/services/candidate-service/`): `uv run ruff check .`,
`uv run ruff format --check .`, `uv run mypy .`, `uv run pytest`. Frontend
(from `frontend/`): `npm run lint && npm run format:check && npm run typecheck
&& npm run test && npm run build`.

**Unit tests (no database).**
- `LifecycleStateMachine`: permitted-set membership, terminal states, rejection
  returns unchanged, no-automatic-approve/decline.
- Profile validation: required/optional bounds, trimming, email/URL/phone
  formats, offending-field reporting.
- Cooling-period computation with an injected clock: earliest-permitted time,
  default fallback for absent/non-numeric/negative config.
- Schema boundary: `CandidateRecordSelf` / `TimelineEntrySelf` cannot carry
  internal rationale (type/shape assertions).
- Row-level ownership rule and service-layer admin re-check with a fake identity
  client and in-memory records (no DB).

**Property-based tests.** The library is **Hypothesis** (MPL-2.0, permissive).
Each Correctness Property is implemented by a single property-based test,
configured to run **at least 100 iterations** (`@settings(max_examples=100)`),
using an injected clock and a stubbed `IdentityClient`/`Notifier`. Each test
carries a comment tag of the form
`# Feature: candidate-registration-and-review, Property {n}: {property text}`.
Pure properties (2, 7, 8, 10, 11, 19-default, 25) run without a database;
invariants that span persistence (1, 3, 5, 6, 9, 12, 13, 14, 15, 16, 17, 18,
19-supersede, 20, 21, 22) run as marked `integration` property tests against a
transactional test database and are skipped when `DATABASE_URL` is unset.

**Integration tests (marked `integration`, skipped when `DATABASE_URL` unset),
following the existing `requires_db` pattern in `tests/conftest.py`.**
- End-to-end flows against the ASGI app via `httpx.AsyncClient` with the
  `IdentityClient` and `Notifier` stubbed: register → move-to-review →
  (scheduled) → approve; register → move-to-review → decline → notification;
  decline → cooling-period reject → re-registration supersede.
- RBAC matrix: 401 vs 403 vs 404 across self and admin endpoints and roles,
  including authentication-before-authorization ordering and the dependency-
  unavailable (503) path.
- Timeline append-only and chronological ordering against a real database.

**Contract tests for the typed `IdentityClient` (AGENTS.md cross-service
rule).** Because this is a multi-service design, the `IdentityClient` is
verified against `identity-service`'s **published REST/OpenAPI contract** with
the identity dependency **stubbed** (a fixture responding per the contract, plus
fault fixtures for timeout, error status and connection failure). The tests
assert: the client confirms session `Account_Identifier` + `Role`; the client
confirms a registering account's role; the configured timeout is honored and a
slow response raises `IdentityUnavailableError`; and the internal
`identity-service` address never appears in any value returned toward the
Frontend (Requirements 10.3, 10.4, 10.5, 10.6, 10.8). No real
`identity-service` instance and no AWS environment are required.

**Frontend (Vitest + Testing Library).** Component tests for the candidate
registration form (field validation and offending-field display), the own-record
view/edit, and the admin review queue/record/decline views. All user-facing
strings go through i18n keys present in `en.json`, `ar.json` and `he.json`, and
layouts are verified under RTL (`dir="rtl"`).

**Smoke / structural tests.** Every new config key is documented in
`.env.example` with a non-secret placeholder and no secret is committed; the
`IDENTITY_CLIENT_TIMEOUT_SECONDS` default is ≤ 10; `identity-service`'s address
is read only from configuration and never embedded in a response; the
`LifecycleState` enum equals exactly the six states (Requirement 3.1); the
timeline model exposes no update/delete path; the `Notifier` has a local
logging implementation and imports no AWS/email SDK.

**No AWS present.** The entire candidate suite — unit, property, integration and
contract — runs and passes with no AWS credentials or environment configured and
with the identity dependency stubbed. No AWS resource, Cognito pool, Terraform,
ECS, S3 or SQS is created or contacted.

## Requirements Traceability

| Requirement | Design element(s) |
|-------------|-------------------|
| 1.1 | CandidateService.register; CandidateRecord; Property 1 |
| 1.2 | CandidateProfileIn required-field validation; Property 2 |
| 1.3 | CandidateProfileIn optional-field validation; Property 2 |
| 1.4 | Profile validation offending-field reporting; Property 2 |
| 1.5 | Partial unique index on current record; register conflict; Property 3 |
| 1.6 | require_role(Candidate) + service role check; Property 4 |
| 1.7 | register atomic record+timeline; TimelineService.append; Property 1 |
| 2.1 | CandidateService.read_own; CandidateRecordSelf; Property 5 |
| 2.2 | visible_records row rule; Property 5 |
| 2.3 | update_own_profile editable-state guard; Property 6 |
| 2.4 | update_own_profile validation; Property 2 |
| 2.5 | editable-state guard rejects non-editable states; Property 6 |
| 2.6 | row-level ownership on update; Property 5 |
| 2.7 | CandidateRecordSelf (no internal rationale); Property 7 |
| 3.1 | LifecycleState enum (six values); Property 8; structural test |
| 3.2 | LifecycleStateMachine.PERMITTED; Property 8 |
| 3.3 | transition rejection leaves state + no timeline; Property 8 |
| 3.4 | TimelineService.append on transition; Property 9 |
| 3.5 | admin-only approve/decline paths; Property 10 |
| 3.6 | terminal states in PERMITTED; Property 11 |
| 3.7 | row lock / version guard on transition; Property 12 |
| 4.1 | list_review_queue deterministic order; Property 13 |
| 4.2 | require_role(HL_Admin) + service re-check; Property 13 |
| 4.3 | move_to_review; Property 14 |
| 4.4 | move_to_review state guard; Property 14 |
| 4.5 | get_record_admin any owner; Property 15 |
| 4.6 | get_record_admin not-found; Property 15 |
| 5.1 | approve transition One_on_One_Scheduled→Approved_Active; Property 16 |
| 5.2 | approve actor-role check + router dep; Property 16 |
| 5.3 | approve conflict on wrong state; Property 16 |
| 5.4 | approve not-found; Property 16 |
| 5.5 | TimelineService.append on approve; Property 9, 16 |
| 6.1 | decline sets Declined + stores message; Property 17 |
| 6.2 | decline actor-role check; Property 17 |
| 6.3 | decline state guard; Property 17 |
| 6.4 | DeclineIn message bounds 1..2000; Property 17 |
| 6.5 | timeline entry + declined_at recorded; Property 9, 17 |
| 6.6 | decline commit before Notifier; failure caught; Property 18 |
| 6.7 | CandidateRecordSelf exposes message, excludes rationale; Property 7 |
| 7.1 | cooling period resolved as non-negative, default six months; Property 19 |
| 7.2 | default fallback for absent/non-numeric/negative; Property 19 |
| 7.3 | register cooling-period reject with earliest-permitted time; Property 19 |
| 7.4 | superseding re-registration (is_current swap); Property 19 |
| 7.5 | re_registered timeline entry; Property 19 |
| 8.1 | TimelineService.append event-type/actor/timestamp; Property 9 |
| 8.2 | append-only model (no update/delete path); Property 20 |
| 8.3 | modify/remove rejected; Property 20; structural test |
| 8.4 | seq-ordered chronological read; Property 20 |
| 8.5 | timeline role+ownership gate; Property 21 |
| 8.6 | TimelineEntrySelf excludes rationale; Property 7 |
| 9.1 | router require_role + service re-check; Property 22 |
| 9.2 | service-layer admin re-check; Property 22 |
| 9.3 | admin row rule returns all; Property 22 |
| 9.4 | candidate row rule returns own only; Property 5, 22 |
| 9.5 | candidate specific-record forbidden on non-owned; Property 5 |
| 9.6 | get_current_session 401 on no session; Property 23 |
| 9.7 | role-value validation; Property 23 |
| 9.8 | server-side enforcement independent of frontend; Property 22 |
| 10.1 | Account_Identifier link only; IdentityClient; Property 25 |
| 10.2 | no stored credentials/role definition; Property 25 |
| 10.3 | no direct identity DB access; typed client; Property 25; contract test |
| 10.4 | IdentityClient consumes contract; Property 25; contract test |
| 10.5 | IdentityClient timeout ≤ 10 s → unavailable; Property 24; contract test |
| 10.6 | dependency-unavailable leaves records unchanged; Property 24 |
| 10.7 | register rejects non-Candidate role; Property 24 |
| 10.8 | base URL from config, no internal address exposed; contract + smoke test |
