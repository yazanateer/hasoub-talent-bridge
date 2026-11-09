# Design Document

**Status:** approved (2026-11-08)

## Overview

This design implements the HasoubLabs (HL) one-on-one scheduling flow
(`requirements.md`, Requirements 1 to 15) entirely inside **`candidate-service`**.
No new microservice is introduced (Requirement 15.1). The feature adds:

- a Scheduling_Request / Meeting / Meeting_Outcome data model and the service
  layer that drives it (propose, accept, counter-propose, reschedule, cancel,
  record outcome);
- one new permitted lifecycle edge, `One_on_One_Scheduled -> Under_Review`,
  reachable only by a Meeting cancellation (Requirement 11.2);
- a Calendar_Invitation (`.ics`) printer and parser (Requirement 7.6);
- a local, replaceable 24-hour Reminder mechanism (Requirement 8);
- a scheduling notification layer on top of the shared `Email_Capability`;
- two additive extensions to `shared.email` (message attachments, and
  scheduling Templates) and one additive, service-to-service contract on
  `identity-service` (contact lookup without a user bearer token);
- HL_Admin and Candidate screens in the Frontend, in EN/AR/HE with RTL.

Reuse, not rebuild. The design extends what already exists and cites it:

| Existing asset | How this design uses it |
|---|---|
| `LifecycleStateMachine` / `PERMITTED` (`app/services/lifecycle.py`) | Adds one edge to the data table; the edge is gated by a cause |
| `TimelineService.append` (`app/services/timeline.py`) | One entry per applied action, in the action's transaction |
| `CandidateService._transition`, `approve`, `decline` (`app/services/candidates.py`) | The meeting outcome calls the same transition code (split into an uncommitted core and a committing wrapper) |
| `get_current_session`, `require_role` (`app/api/deps.py`) | Router-level role check; the service layer re-checks |
| `HttpIdentityClient` (`app/clients/identity.py`) | Extended with one contact-lookup call |
| `build_notifier` / `NOTIFIER` setting, `DeliveryEngine`, `SqlDeliveryStore` (`app/main.py`) | Scheduling notifications use the same channel selector and the same engine instance |
| `shared.email` (`PreparedMessage`, `TemplateRenderer`, `LocalEmailSink`) | Gains attachments and nine scheduling Templates, nothing else |

### The three open questions, resolved

**1. How the Reminder runs without a caller's bearer credentials.**
`identity-service` exposes `GET /accounts/{id}` only to the account itself or an
admin caller, and the decline notifier borrows the acting admin's token. A
Reminder has no caller. Decision: add an **additive service-to-service contact
lookup** to `identity-service`, `GET /internal/accounts/{account_id}/contact`,
authenticated by a shared secret header (`X-Internal-Api-Key`, configured as
`IDENTITY_INTERNAL_API_KEY` in both services). It returns only `email` and
`preferred_locale`, and only for `Active` accounts. `candidate-service` consumes
it through a typed client in `app/clients/identity.py`. All scheduling
notifications, including those sent inside a request, use this one resolver, so
there is a single recipient-resolution path.

Alternatives rejected:

- *Store the admin's or candidate's bearer token and reuse it later.* Tokens are
  short-lived (default 900 s) and storing credentials is a security liability.
- *Snapshot email and locale on the Meeting at confirmation time.* It copies
  identity data into `candidate-service`, goes stale when an address or
  language changes, and contradicts the "fetched per request, never cached as
  canonical data" rule in `clients/identity.py`.
- *Let an admin-role service account log in and call `/accounts/{id}`.* It
  needs a long-lived password and a login round trip per tick.

The key is a local-development placeholder by default and both services refuse
to start in a non-`dev` `APP_ENV` while it still holds the placeholder (same
pattern as identity's `DEV_JWT_SECRET`). The endpoint lives under `/internal`,
which production ingress must not route publicly (already the rule for
`/internal/cv-versions/...`).

**2. Shape of the additive attachment extension to `shared.email`.**
A frozen `Attachment` value object (`filename`, `media_type`, `content: bytes`,
`parameters`) and an `attachments: tuple[Attachment, ...] = ()` field on both
`PreparedMessage` and `RenderedMessage`. The default is empty, so every existing
caller and test is unaffected. `EmailSender.send` keeps its signature. The
engine validates attachments (count, size, media-type allow-list, safe
filename) before any Send_Attempt, the renderer passes them through untouched,
and `LocalEmailSink` records them in full and, in `smtp` mode, attaches them to
the MIME message. `Delivery_State` gains nothing: records still hold no message
content. Details in "Components and Interfaces".

**3. Data model relating Scheduling_Request, Meeting, Meeting_Outcome, and the
Meeting owner admin.** Five new tables in the `candidate-service` schema:

- `scheduling_request` is one attempt to agree a time. It owns `scheduling_slot`
  rows (the admin's proposal slots and the candidate's single counter-proposal
  slots, told apart by `origin`).
- `meeting` is the confirmed appointment. It is **one row per appointment that
  survives rescheduling**: a reschedule updates the same row (stable UID, sequence
  number incremented) and re-points `meeting.scheduling_request_id` at the
  request that agreed the new time. A replacement `scheduling_request` carries
  `replaces_meeting_id` while it is open.
- `meeting_outcome` is a **separate table**, one row per meeting (unique FK). The
  write-up never sits on a table or row the Candidate-facing queries read, so a
  Candidate query cannot return it by accident.
- `meeting_reschedule_request` records candidate-initiated reschedule requests.
- `meeting_reminder` holds one row per (meeting, start instant, party); it is the
  persistent idempotency and scheduling record for Reminders.

**Meeting owner admin.** `meeting.owner_admin_account_id` is the HL_Admin who
created the Slot_Proposal (`scheduling_request.proposed_by_account_id`) of the
request whose slot was agreed. When a reschedule is agreed, the owner becomes the
proposer of the replacement request, since that admin is now running the
meeting. The owner is the recipient of admin-side notifications and the admin
Reminder. Ownership does **not** gate authorization: every `HL_Admin` may act on
any meeting (Requirement 13 is role-based). If the owner's account is later
disabled, the contact lookup returns not-found, the admin email is recorded as a
`Failed` Delivery_Record (Requirement 9.8), the Candidate is still notified, and
another admin takes over by proposing a reschedule.

### Other decisions between alternatives

- **Functional core, imperative shell.** All scheduling rules (slot validation,
  state-machine guards, effects, reminder planning, invitation building) are pure
  functions over small immutable views in `app/services/scheduling_rules.py`,
  `slots.py`, `reminder_rules.py` and `invitations.py`. `SchedulingService`
  loads rows, calls the rules, applies the returned effects and commits. This is
  what lets the state-machine and idempotency properties run for 100+ iterations
  without a database. Alternative: rules inline in the service; rejected because
  stateful property tests would then need Postgres.
- **One lock per operation: the candidate record row.** Every mutating scheduling
  operation first locks the `candidate_record` row (`SELECT ... FOR UPDATE`, the
  existing `get_visible_record(lock=True)` pattern), then re-reads the request or
  meeting. This serializes concurrent actions for a candidate (Requirement 3.6)
  with a single, ordered lock acquisition, so no deadlock cycle exists. Partial
  unique indexes are a backstop; an `IntegrityError` is mapped to the same
  conflict result.
- **Notifications are issued after commit, from a collected list.** The service
  builds `NotificationIntent`s inside the transaction, commits, then sends. A
  rollback discards the list (Requirement 9.9). Alternative: a transactional
  outbox table; rejected for now because the existing decline notification uses
  the same commit-then-send pattern and a durable outbox needs its own worker.
  The residual gap (process crash between commit and send loses the email) is
  accepted and listed under "Design decisions that clarify the requirements".
- **Reminder is at-most-once.** A reminder row is claimed (`Pending ->
  Dispatching`, committed) before the send. A crash after the claim loses that
  Reminder rather than duplicating it. This matches Requirement 8.3 ("at most one
  Reminder") and 8.10 (no resend after a failed send).
- **No new runtime dependency.** `.ics` generation and parsing are a small
  in-repo implementation of the RFC 5545 subset needed. `icalendar` is added as a
  **dev-only** test oracle (BSD-2-Clause per its project; confirm the licence when
  the lock file is updated) to check that generated output is valid iCalendar.
  Alternative: use `icalendar` at runtime; rejected to keep the printer and parser
  as a matched pair we control, which Requirement 7.6 asks for.

New dependencies: `icalendar` (dev group of `candidate-service` only). Hypothesis
is already a dev dependency of `candidate-service` and `shared`. Frontend: none
(the time formatting uses `Intl.DateTimeFormat`, already used in
`CandidateProfileForm.tsx`).

## Architecture

```mermaid
graph TD
    FE[Frontend: admin scheduling panel + candidate scheduling page] -->|single public API origin| API

    subgraph candidate[candidate-service - owner of this feature]
        API[api/: admin_scheduling, candidate_scheduling, meetings<br/>router role check] --> SS[SchedulingService<br/>OutcomeService]
        SS --> RULES[pure rules: slots, scheduling_rules,<br/>reminder_rules, invitations]
        SS --> CS[CandidateService<br/>uncommitted approve / decline]
        SS --> TL[TimelineService]
        SS --> LC[LifecycleStateMachine<br/>+ cancel-only edge]
        SS --> DB[(candidate DB: scheduling_request, scheduling_slot,<br/>meeting, meeting_outcome,<br/>meeting_reschedule_request, meeting_reminder)]
        SS -->|after commit: intents| SN[SchedulingNotifier]
        TRIG[ReminderTrigger<br/>local interval / test double] --> DISP[ReminderDispatcher]
        DISP --> DB
        DISP --> SN
        SN --> RES[ServiceRecipientResolver]
        SN --> ENG[DeliveryEngine - shared.email]
    end

    RES -->|X-Internal-Api-Key<br/>GET /internal/accounts/id/contact| IDS[identity-service<br/>additive contact endpoint]
    ENG --> SINK[LocalEmailSink<br/>records body + .ics attachments]
    ENG -.future, config only.-> SES[SesEmailSender - infra-baseline]
    TRIG -.future, config only.-> CLOUD[Cloud scheduler/queue - infra-baseline]

    style SES stroke-dasharray: 5 5
    style CLOUD stroke-dasharray: 5 5
```

### Multi-service documentation (AGENTS.md)

**Owning service(s).** `candidate-service` owns every new table, rule, endpoint
and the Reminder. `identity-service` owns the new contact endpoint (a read of its
own accounts). `backend/shared` (`shared.email`) owns only technical additions
(attachments, renderer helper, Template assets).

**Cross-service contracts.**

| Contract | Direction | Detail |
|---|---|---|
| `GET /auth/me` | candidate -> identity | Unchanged. Resolves the caller's Session per request |
| `GET /internal/accounts/{account_id}/contact` | candidate -> identity | **New, additive.** Header `X-Internal-Api-Key`. 200 `{email, preferred_locale}` for an `Active` account; 401 for a missing or wrong key; 404 for an unknown or non-`Active` account. No role, state, or password data is returned |
| `GET /accounts/{id}` | candidate -> identity | Unchanged; still used only by the decline notifier |

No cross-service foreign key exists: accounts are referenced by the
`Account_Identifier` string, as in `candidate_record.account_identifier`.

**Data ownership.** All scheduling data lives in the `candidate-service` schema
and is never read by another service. Delivery_Records live in the existing
`email_delivery` table (owned by `candidate-service`). `identity-service` stores
nothing new.

**Failure and error behavior.** See "Error Handling". Summary: a business rule
failure rejects the request and changes nothing; an identity or email failure
after commit never rolls back committed state; an identity failure during
Session resolution rejects the request with `503` and changes nothing
(Requirement 13.11).

**Integration testing strategy.** Contract test of the new contact endpoint
(identity-service OpenAPI shape vs the candidate-service client); end-to-end
tests per flow through the service layer to the `LocalEmailSink` with a fake
identity contact client and a real Postgres (skipped without `DATABASE_URL`);
concurrency tests on the record-row lock. See "Testing Strategy".

## Components and Interfaces

### Routers (thin)

- **Responsibility:** parse input, check role via `require_role`, call a service,
  return a role-specific schema. No business rules.
- **Location:** `backend/services/candidate-service/app/api/`
  - `admin_scheduling.py` (prefix `/admin`)
  - `candidate_scheduling.py` (prefix `/candidates/me`)
  - `meetings.py` (prefix `/meetings`, the cancel action shared by both roles)
  - registered in `app/api/router.py`.

| Method and path | Role | Action | Success |
|---|---|---|---|
| `POST /admin/candidates/{record_id}/scheduling-requests` | HL_Admin | Propose slots; also the admin reschedule (Req 5.1) | 201 `SchedulingRequestAdmin` |
| `GET /admin/candidates/{record_id}/scheduling-requests` | HL_Admin | History, oldest first (Req 2.6, 2.8) | 200 list |
| `POST /admin/scheduling-requests/{id}/withdraw` | HL_Admin | Withdraw (Req 1.9) | 200 |
| `POST /admin/scheduling-requests/{id}/counter-proposal/accept` | HL_Admin | Accept one counter slot (Req 4.6) | 200 |
| `POST /admin/scheduling-requests/{id}/counter-proposal/reject` | HL_Admin | Reject counter (Req 4.7) | 200 |
| `POST /admin/meetings/{id}/outcome` | HL_Admin | Record outcome (Req 10.1) | 200 `MeetingAdmin` |
| `GET /admin/meetings/pending-outcome` | HL_Admin | Req 10.13 | 200 list |
| `GET /admin/meetings?day=YYYY-MM-DD&utc_offset_minutes=N` | HL_Admin | Req 10.14 | 200 list |
| `GET /candidates/me/scheduling-request` | Candidate | Current request (Req 2.1, 2.7) | 200 `SchedulingRequestSelf` |
| `POST /candidates/me/scheduling-requests/{id}/select` | Candidate | Accept a slot (Req 3.1) | 200 `MeetingSelf` |
| `POST /candidates/me/scheduling-requests/{id}/counter-proposal` | Candidate | One counter (Req 4.1) | 200 `SchedulingRequestSelf` |
| `POST /candidates/me/meetings/{id}/reschedule-request` | Candidate | Req 5.2 | 200 `MeetingSelf` |
| `POST /meetings/{id}/cancel` | HL_Admin or Candidate | Req 6.1, 13.5 | 200 `MeetingAdmin` / `MeetingSelf` by role |

The static path `/admin/meetings/pending-outcome` is declared before any
`/{id}` route. `day` is interpreted in the fixed UTC offset given by
`utc_offset_minutes` (range -840 to 840, default 0), so the server needs no
timezone database; the Frontend sends the viewer's offset for the viewer's local
day.

The "current" Scheduling_Request for a Candidate is the open one
(`Proposed`/`Countered`) if it exists, otherwise the most recently created one.

Notification timing. For the admin propose endpoint the router **awaits**
`pending.send()` so the response can carry `notification_delivered: bool`
(Requirement 1.13). For every other action the router registers `pending.send`
as a FastAPI `BackgroundTask`, so the response (for example the 3-second budget in
Requirement 3.1) never waits on identity or email.

### Pure rule modules (no FastAPI, no SQLAlchemy)

**`app/services/slots.py`** - slot and format validation.

```python
MIN_PROPOSAL_SLOTS, MAX_SLOTS = 2, 5
MIN_COUNTER_SLOTS = 1
MIN_LEAD = timedelta(minutes=60)          # slot start >= now + 60 min (1.3, 4.1)
SELECT_LEAD = timedelta(hours=1)          # select/accept start >= now + 1 h (3.1, 4.6)
MIN_DURATION_MIN, MAX_DURATION_MIN = 15, 120

@dataclass(frozen=True)
class SlotValue:
    start: datetime          # tz-aware, UTC, whole minutes
    duration_minutes: int
    @property
    def end(self) -> datetime: ...

def normalize_start(value: datetime) -> datetime:
    """Naive -> ValueError; any offset -> the same instant in UTC, seconds and microseconds dropped."""

def validate_slot_set(
    slots: Sequence[SlotValue], *, now: datetime, min_count: int, max_count: int = MAX_SLOTS
) -> list[FieldProblem]:
    """Every offending field, as paths like 'slots', 'slots[2].start', 'slots[1].duration_minutes'.
    Empty list means valid. Intervals are half-open: back-to-back slots do not overlap."""

def is_selectable(slot: SlotValue, *, now: datetime) -> bool:   # start >= now + SELECT_LEAD

@dataclass(frozen=True)
class FormatValue:
    kind: Literal["video", "phone", "in_person"]
    detail: str

def validate_format(kind: str, detail: str) -> list[FieldProblem]:
    # video: https URL, 1..2048 chars; phone: ^\+?\d{6,19}$ i.e. 7..20 chars; in_person: trimmed 1..300

def normalize_reason(raw: str | None, *, max_len: int = 500) -> str | None:
    """Trim; None for absent; raises ValidationFailed(field='reason') when > max_len after trim."""
```

Slot starts are truncated to whole minutes on input (see "Design decisions that
clarify the requirements"). `FieldProblem` is `(path: str, code: str)`; a
`ValidationFailed` raised from a non-empty list carries every `path` in
`fields` (the existing `ErrorBody.fields`), satisfying "identifying each
offending field" (Requirements 1.5, 4.4).

**`app/services/scheduling_rules.py`** - the Scheduling_Request / Meeting state
machine as data, plus guards and effects.

```python
REQUEST_TRANSITIONS: frozenset[tuple[RequestStatus, RequestStatus]] = frozenset({
    (PROPOSED, CONFIRMED), (PROPOSED, COUNTERED), (PROPOSED, WITHDRAWN),
    (COUNTERED, CONFIRMED), (COUNTERED, UNRESOLVED), (COUNTERED, WITHDRAWN),
    (CONFIRMED, CANCELLED),
})
MEETING_TRANSITIONS = frozenset({(CONFIRMED, CANCELLED), (CONFIRMED, COMPLETED)})
OPEN_STATUSES = frozenset({PROPOSED, COUNTERED})
# Terminal request statuses: Withdrawn, Cancelled, Unresolved (appear only as targets).

@dataclass(frozen=True)
class RecordView:   id: UUID; lifecycle_state: LifecycleState
@dataclass(frozen=True)
class RequestView:  id: UUID; status: RequestStatus; proposed_by: str
                    slots: tuple[SlotView, ...]; replaces_meeting_id: UUID | None
@dataclass(frozen=True)
class MeetingView:  id: UUID; status: MeetingStatus; start: datetime; duration_minutes: int
                    owner_admin_id: str; request_id: UUID; has_outcome: bool; ics_sequence: int

# Each decide_* checks guards in a fixed order and returns an Effects value or raises a
# ServiceError subclass. None of them mutate anything.
def decide_propose(record, open_request, live_meeting, *, now, slots, fmt, admin_id) -> ProposeEffects
def decide_withdraw(request, *, admin_id) -> Effects
def decide_select(request, slot_id, *, now) -> ConfirmEffects
def decide_counter(request, slots, *, now) -> CounterEffects
def decide_counter_accept(request, slot_id, *, now) -> ConfirmEffects
def decide_counter_reject(request) -> Effects
def decide_cancel(meeting, record, *, now, reason) -> CancelEffects
def decide_reschedule_request(meeting, *, now, reason) -> Effects
def decide_outcome(meeting, record, *, now, decision, write_up, decline_message) -> OutcomeEffects
```

`Effects` names the new request status, meeting changes (create or update to a
slot; status; `ics_sequence + 1`), the lifecycle target and cause (or none), the
timeline event type and detail, the reminders to cancel and to plan, and the
notification kinds. The service applies them in one transaction.

Guard order, fixed so error results are deterministic: authorization (done
before) -> existence -> state/status (409) -> payload validity (422) -> time
availability (409). Concretely, a Candidate selecting on a non-`Proposed`
request gets 409 before any slot check (3.4); a slot id that is not in the
proposal gets 422 (3.2); a slot that starts within the hour gets 409 (3.3).

Propose has two modes selected from server state, not from the client:

| Mode | Condition | Result |
|---|---|---|
| Fresh | record `Under_Review`; no open request; no live Meeting | new request, `replaces_meeting_id = NULL` |
| Reschedule | record `One_on_One_Scheduled`; a `Confirmed` Meeting that has not started; no open request | new request, `replaces_meeting_id = meeting.id`; the Meeting stays `Confirmed` |
| otherwise | | 409 with the current Lifecycle_State (Requirements 1.6, 1.7, 5.6, 11.7) |

A "live Meeting" is a `Confirmed` Meeting. After a cancel the Meeting is
`Cancelled` and the record is back in `Under_Review`, so a fresh proposal is
accepted again.

**`app/services/reminder_rules.py`** - reminder planning and dispatch decision.

```python
MIN_LEAD, MAX_LEAD, DEFAULT_LEAD = timedelta(minutes=1), timedelta(days=30), timedelta(hours=24)

def resolve_reminder_lead(raw: str | None) -> timedelta:
    """Minutes as text. Absent, non-numeric, non-finite, <= 0 or outside [1 min, 30 d] -> DEFAULT_LEAD."""

def plan_reminders(*, meeting_id, start, now, lead, candidate_id, admin_id) -> list[ReminderPlan]:
    """Two plans (candidate, admin) with due_at = start - lead, or [] when start - now < lead (8.6)."""

class DispatchDecision(StrEnum): NOT_YET, SEND, SKIP

def decide_dispatch(row: ReminderRowView, meeting: MeetingView, record: RecordView, *, now) -> DispatchDecision:
    # NOT_YET when now < due_at. SKIP when the meeting is not Confirmed, meeting.start != row.start,
    # now >= meeting.start, or record.lifecycle_state is not One_on_One_Scheduled. Else SEND.
```

The last SKIP condition (record no longer `One_on_One_Scheduled`) covers the case
where an admin approved or declined the candidate directly while a Meeting was
still `Confirmed` (see "Design decisions that clarify the requirements", item 2).

**`app/services/invitations.py`** - the Calendar_Invitation Pretty_Printer and
parser (Requirement 7.4, 7.6).

```python
class CalendarMethod(StrEnum): REQUEST = "REQUEST"; CANCEL = "CANCEL"

@dataclass(frozen=True)
class CalendarInvitation:                 # equality == "equivalent" in Requirement 7.6
    method: CalendarMethod
    uid: str                               # f"{meeting_id}@hasoub-talent-bridge"; stable
    sequence: int                          # >= 0
    start: datetime                        # UTC, whole seconds
    end: datetime                          # UTC, > start
    title: str                             # single line
    description: str                       # may contain '\n'
    format_kind: Literal["video", "phone", "in_person"]
    format_detail: str

@dataclass(frozen=True)
class InvitationEnvelope:                  # NOT part of equivalence
    organizer_email: str                   # SCHEDULING_ORGANIZER_EMAIL
    attendee_email: str                    # the recipient only; never the other party
    stamp: datetime                        # DTSTAMP

def render_invitation(inv: CalendarInvitation, envelope: InvitationEnvelope) -> bytes: ...
def parse_invitation(data: bytes) -> CalendarInvitation: ...   # InvalidInvitation on malformed input
def meeting_uid(meeting_id: UUID) -> str: ...
```

Output rules: CRLF line endings; lines folded at 75 octets on UTF-8 character
boundaries (never splitting a multi-byte character, which matters for Arabic and
Hebrew text); TEXT values escape `\`, `;`, `,` and newline; `DTSTART`/`DTEND`/
`DTSTAMP` as `YYYYMMDDTHHMMSSZ` (UTC); `PRODID`, `VERSION:2.0`, `CALSCALE:GREGORIAN`,
`METHOD`, one `VEVENT` with `UID`, `SEQUENCE`, `SUMMARY`, `DESCRIPTION`,
`LOCATION` (= `format_detail`), `X-HASOUB-FORMAT` (= `format_kind`),
`ORGANIZER`, `ATTENDEE`, and `STATUS:CONFIRMED` or `STATUS:CANCELLED`. A cancel
invitation carries the same UID and the next sequence number. The title and
description come from the localized Templates `calendar_event` and
`calendar_event_cancelled` (see shared additions), not from literals in code
(Requirement 7.4). Text values accept any Unicode except C0 control characters
other than LF; the caller rejects other control characters at input validation.

**`app/services/invitation_builder.py`** - maps a `MeetingView` + recipient
locale + counterparty label to a `CalendarInvitation`, taking `sequence` from
`meeting.ics_sequence` and `method` from the event. Pure.

### SchedulingService and OutcomeService

- **Responsibility:** load, lock, call the rules, apply effects, append the
  timeline entry, commit, and return a `PendingNotifications`.
- **Location:** `app/services/scheduling.py`, `app/services/meeting_outcomes.py`
- **Interface:**

```python
class SchedulingService:
    def __init__(self, db: AsyncSession, candidates: CandidateService, settings: Settings,
                 clock: Clock = utcnow) -> None: ...

    async def propose(self, *, session: Session, record_id: UUID, slots: Sequence[SlotIn],
                      fmt: MeetingFormatIn) -> Result[SchedulingRequest]: ...
    async def withdraw(self, *, session: Session, request_id: UUID) -> Result[SchedulingRequest]: ...
    async def select_slot(self, *, session: Session, request_id: UUID, slot_id: UUID) -> Result[Meeting]: ...
    async def submit_counter(self, *, session: Session, request_id: UUID,
                             slots: Sequence[SlotIn]) -> Result[SchedulingRequest]: ...
    async def accept_counter(self, *, session: Session, request_id: UUID, slot_id: UUID) -> Result[Meeting]: ...
    async def reject_counter(self, *, session: Session, request_id: UUID) -> Result[SchedulingRequest]: ...
    async def request_reschedule(self, *, session: Session, meeting_id: UUID,
                                 reason: str | None) -> Result[Meeting]: ...
    async def cancel(self, *, session: Session, meeting_id: UUID, reason: str | None) -> Result[Meeting]: ...

    # reads
    async def current_for_candidate(self, *, session: Session) -> SchedulingRequest: ...
    async def history_for_admin(self, *, session: Session, record_id: UUID) -> Sequence[SchedulingRequest]: ...

@dataclass
class Result(Generic[T]):
    value: T
    pending: PendingNotifications          # .send() -> list[NotificationReport]; safe to call once

class OutcomeService:
    async def record(self, *, session: Session, meeting_id: UUID, decision: OutcomeDecision,
                     write_up: str, decline_message: str | None) -> Result[Meeting]: ...
    async def pending_outcome(self, *, session: Session) -> Sequence[Meeting]: ...
    async def meetings_on_day(self, *, session: Session, day: date, utc_offset_minutes: int) -> Sequence[Meeting]: ...
```

Operation outline (all mutating operations): check role (service-layer
`_require_admin` or candidate ownership) -> resolve the target's `record_id`
without a lock -> lock the record row -> re-read target with
`populate_existing` -> `decide_*` -> apply effects -> append one timeline entry
-> `commit()` -> return `Result` with the collected intents. Any exception before
`commit()` triggers `rollback()`, which also rolls back the timeline entry
(Requirements 3.8, 6.9, 11.9, 12.3, 12.4).

Row-level rule for Candidate sessions: the target is looked up **joined to the
Candidate's own current record**. A target that is missing and a target that
belongs to someone else both produce `Forbidden`, so existence is never
disclosed (Requirements 2.4, 3.5, 6.6, 13.4). This differs deliberately from the
spec-2 record fetch (404 vs 403), whose existence disclosure Requirement 13.4
does not allow for scheduling data. Admin lookups of a missing target return
`NotFound`.

Counter-proposal rules: only one counter per request. Submitting when the status
is `Countered` returns `counter_proposal_exists` (409); any other non-`Proposed`
status returns `scheduling_request_status_conflict` (409).

Confirm effects (`select_slot`, `accept_counter`), one transaction:

1. If the request has `replaces_meeting_id`: update that Meeting to the new slot
   and format, set `owner_admin_account_id` to the request's proposer,
   `ics_sequence += 1`, re-point `scheduling_request_id`. Else: insert a Meeting
   (`Confirmed`, `ics_sequence = 0`, owner = proposer).
2. Request -> `Confirmed`.
3. Fresh mode only: record `Under_Review -> One_on_One_Scheduled` via the
   lifecycle machine. Reschedule mode: no lifecycle change and no lifecycle
   fields on the timeline entry (Requirement 11.4).
4. Cancel the Meeting's `Pending` reminder rows; insert new ones from
   `plan_reminders` (Requirement 8.4).
5. One timeline entry (`slot_accepted` or `counter_accepted`, or
   `meeting_rescheduled` in reschedule mode), with `from_state`/`to_state` set only
   if the lifecycle changed.
6. Intents: `meeting_confirmed` to both parties, or `meeting_rescheduled` to both
   parties in reschedule mode; for a counter acceptance the Candidate gets
   `counter_accepted` in place of `meeting_confirmed` (same attachment).

Cancel effects (one transaction): Meeting -> `Cancelled` with reason, actor and
time; the Meeting's current request -> `Cancelled`; any **open** replacement
request for the record -> `Withdrawn` (otherwise a stale `Proposed` request could
later be "confirmed" onto a cancelled Meeting); lifecycle `One_on_One_Scheduled ->
Under_Review` with cause `MEETING_CANCELLED`; `Pending` reminder rows ->
`Cancelled`; `ics_sequence += 1`; one `meeting_cancelled` timeline entry (plus one
`proposal_withdrawn` entry if a replacement request was withdrawn); intents
`meeting_cancelled` with a `CANCEL` invitation to both parties.

Outcome effects (one transaction): insert `meeting_outcome`; Meeting ->
`Completed`; lifecycle `One_on_One_Scheduled -> Approved_Active` or `Declined`
through `CandidateService.approve_uncommitted` / `decline_uncommitted`; one
`meeting_outcome_recorded` timeline entry carrying the from/to states and
`detail = {decision, meeting_id}` (never the write-up or decline text); pending
reminders cancelled. After commit, a decline sends the existing decline
notification through the credential-bound `Notifier` (unchanged behavior, 10.3).
If the approve/decline transition raises, the whole transaction rolls back and the
caller gets the transition error (10.9).

### Changes to existing candidate-service code

1. **`lifecycle.py`.** Add `(ONE_ON_ONE_SCHEDULED, UNDER_REVIEW)` to `PERMITTED`
   and a data table of edges that need a cause:

   ```python
   class TransitionCause(StrEnum): MEETING_CANCELLED = "meeting_cancelled"
   CAUSE_REQUIRED: dict[tuple[LifecycleState, LifecycleState], frozenset[TransitionCause]] = {
       (_S.ONE_ON_ONE_SCHEDULED, _S.UNDER_REVIEW): frozenset({TransitionCause.MEETING_CANCELLED}),
   }
   def transition(self, frm, to, *, cause: TransitionCause | None = None) -> LifecycleState
   ```

   An edge in `CAUSE_REQUIRED` is rejected with `TransitionNotPermitted` unless
   `cause` is in its set. This is necessary because `CandidateService.move_to_review`
   targets `Under_Review` from any state; without the guard the new edge would let
   an admin send a scheduled candidate back to review (Requirement 11.3). The
   spec-2 test that asserts "exactly six permitted transitions" is updated to seven
   (Requirement 11.6: the extension changes nothing else). `TERMINAL` and
   `ADMIN_ONLY_TARGETS` are unchanged.
2. **`candidates.py`.** `_transition` gains optional `cause` and `detail`
   parameters and an `event_type` that scheduling callers set. `approve` and
   `decline` are split into `approve_uncommitted` / `decline_uncommitted` (no
   commit; the latter also calls `withdraw_open_requests`, below) and the existing
   committing wrappers, whose behavior is unchanged. `decline_uncommitted` also
   withdraws a `Proposed`/`Countered` request in the same transaction
   (Requirement 11.8) via a pure-DB helper `withdraw_open_requests(db, record_id,
   actor, at)` in `scheduling.py`'s data module (a function, not a `SchedulingService`
   call, so there is no import cycle), appending one `proposal_withdrawn` entry.
3. **`list_review_queue` fix (necessary).** It currently joins every timeline
   entry with `to_state == Under_Review`. After a cancel, a record has two such
   entries and would appear twice. The query becomes a join to
   `SELECT record_id, MAX(created_at) AS entered FROM candidate_timeline_entry
   WHERE to_state = 'Under_Review' GROUP BY record_id`, ordered by `entered`, so a
   re-entered record queues from its most recent entry into review.
4. **`models/enums.py`.** `TimelineEventType` gains `slot_proposed`,
   `proposal_withdrawn`, `slot_accepted`, `counter_proposed`, `counter_accepted`,
   `counter_rejected`, `reschedule_requested`, `meeting_rescheduled`,
   `meeting_cancelled`, `meeting_outcome_recorded`. The existing
   `SCHEDULED_ONE_ON_ONE` stays defined but is not emitted by this feature (see
   decision 4 below).
5. **`schemas/timeline.py`.** `TimelineEntryAdmin` gains `detail: dict | None`;
   `TimelineEntrySelf` is unchanged (no `detail`, no `actor_id`).
6. **`schemas/errors.py` / `api/errors.py`.** `ErrorBody` gains
   `current_status: str | None` (set on conflicts that must "indicate the current
   status or Lifecycle_State"). `fields` already exists.
7. **`services/errors.py`.** New error classes: `SchedulingConflict(Conflict)`
   with codes `scheduling_request_exists`, `scheduling_request_status_conflict`,
   `counter_proposal_exists`, `slot_unavailable`, `meeting_not_started`,
   `meeting_not_cancellable`, `meeting_not_reschedulable`,
   `outcome_exists`; and `SlotNotInProposal(ValidationFailed)`.
8. **`main.py`.** Store the engine on `application.state.email_engine`; build the
   `SchedulingNotifier`; start and stop the `ReminderTrigger` in `lifespan`.
9. **`core/config.py`.** New settings (below).

### SchedulingNotifier and NotificationIntent

- **Responsibility:** turn intents into emails through the Email_Capability;
  resolve recipients; attach invitations; report per-recipient results.
- **Location:** `app/services/scheduling_notifications.py`
- **Interface:**

```python
class NotificationKind(StrEnum):
    SLOT_PROPOSED = "slot_proposed"            # -> Candidate
    COUNTER_PROPOSED = "counter_proposed"      # -> owner Admin
    COUNTER_ACCEPTED = "counter_accepted"      # -> Candidate (carries the invitation)
    COUNTER_REJECTED = "counter_rejected"      # -> Candidate
    MEETING_CONFIRMED = "meeting_confirmed"    # -> both (carries the invitation)
    RESCHEDULE_REQUESTED = "reschedule_requested"  # -> owner Admin
    MEETING_RESCHEDULED = "meeting_rescheduled"    # -> both (carries the invitation)
    MEETING_CANCELLED = "meeting_cancelled"        # -> both (carries the CANCEL invitation)
    MEETING_REMINDER = "meeting_reminder"          # -> both

@dataclass(frozen=True)
class NotificationIntent:
    kind: NotificationKind
    recipient_account_id: str
    recipient_role: Literal["candidate", "admin"]
    entity_id: UUID                 # scheduling_request id or meeting id
    event_version: int              # timeline entry seq of the action; start epoch for reminders
    data: Mapping[str, str]         # allow-listed, already formatted, no Internal_Content
    invitation: InvitationSpec | None   # meeting id, method, sequence, start/end, format

class SchedulingNotifier(Protocol):
    async def send(self, intents: Sequence[NotificationIntent]) -> list[NotificationReport]: ...

class PendingNotifications:
    async def send(self) -> list[NotificationReport]: ...   # one-shot; never raises

def notification_key(intent: NotificationIntent) -> str:
    # f"sched:{kind}:{entity_id}:{recipient_account_id}:{event_version}"
```

`build_scheduling_notifier(settings, engine, resolver)` follows the **same
`NOTIFIER` setting** as the decline notifier (Requirement 9.11): `logging` logs
the intent (kind and ids only) and reports it delivered, so local development
needs no provider; `email` sends through the shared engine. An unknown value
already fails startup in `build_notifier`.

`EmailSchedulingNotifier.send` processes each intent independently, so a failure
for one party never prevents the other (Requirements 7.9, 7.10):

1. `ServiceRecipientResolver.resolve(account_id)` -> `ResolvedRecipient | None`.
2. Build the localized calendar text with `renderer.render_text("calendar_event"
   or "calendar_event_cancelled", locale, data)` and the `.ics` bytes with
   `render_invitation` (per recipient; `ATTENDEE` is the recipient only).
3. Build a `PreparedMessage` (template per kind, `attachments=(Attachment(
   filename="meeting.ics", media_type="text/calendar", content=..., parameters=
   {"method": "REQUEST", "charset": "utf-8"}),)`, idempotency key from
   `notification_key`, `correlation_ref = f"sched:{kind}:{entity_id}"`).
4. `engine.submit`. An unresolved recipient passes `recipient_email=None`, and the
   engine records a terminal `Failed` with no Send_Attempt (existing behavior).
   `EmailCapabilityError` is caught and logged; nothing propagates.

The `data` mapping is built by `NotificationData` factory functions that accept
**only** the allow-listed scheduling fields (slot list, formatted times,
format detail, reason, link, counterparty label). They take no `MeetingOutcome`
argument, so the write-up cannot reach a Template, an invitation or a Delivery_Record
by construction (Requirements 7.5, 9.12).

Template data conventions (no display string in business logic): times are ISO
8601 UTC (`2026-11-05T14:00:00Z`), durations are ISO 8601 (`PT30M`), the slot list
is one slot per line, `format_details` is the raw link, number or address, and an
absent reason is the literal `-`. `counterparty` is the organization name
`HasoubLabs` for Candidate recipients and the candidate's `full_name` for admin
recipients. `link` is `EMAIL_LINK_BASE_URL` plus the scheduling page path.

### ReminderDispatcher, ReminderStore and ReminderTrigger

- **Responsibility:** find due reminder rows, decide, send once, record the result.
- **Location:** `app/services/reminders.py`, `app/services/reminder_trigger.py`
- **Interface:**

```python
class ReminderStore(Protocol):
    async def claim_due(self, *, now: datetime, limit: int) -> list[ReminderClaim]:
        """Atomically move Pending rows with due_at <= now to Dispatching and return them with
        a snapshot of the meeting and record state. Safe under concurrent callers
        (SELECT ... FOR UPDATE SKIP LOCKED)."""
    async def finish(self, row_id: UUID, status: ReminderStatus) -> None: ...   # Sent | Failed | Skipped
    async def plan(self, meeting_id: UUID, plans: Sequence[ReminderPlan]) -> None
    async def cancel_pending(self, meeting_id: UUID) -> None

class ReminderDispatcher:
    def __init__(self, store: ReminderStore, notifier: SchedulingNotifier, clock: Clock,
                 batch_size: int) -> None: ...
    async def dispatch_due(self) -> int:    # number sent; never raises
        # claim -> decide_dispatch -> SKIP: finish(Skipped) | SEND: notifier.send([intent]) -> finish(Sent|Failed)

class ReminderTrigger(Protocol):
    async def start(self, tick: Callable[[], Awaitable[None]]) -> None: ...
    async def stop(self) -> None: ...

class LocalIntervalTrigger:   # asyncio task: tick immediately, then every REMINDER_POLL_INTERVAL_SECONDS
class ManualTrigger:          # test double: `await trigger.fire()` calls tick once
class DisabledTrigger:        # REMINDER_TRIGGER=disabled: start/stop do nothing
```

`build_reminder_trigger(settings)` selects by `REMINDER_TRIGGER` (`local` |
`disabled`); an unknown value fails startup naming the setting (Requirement 15.8).
The trigger only calls `tick`; every decision is in `ReminderDispatcher`, so
replacing the trigger with a cloud scheduler (spec 12) changes no business logic
and `ManualTrigger` exercises the identical path (Requirement 15.7).

Reminder lifecycle:

- Planned when a Meeting is confirmed or rescheduled (`plan_reminders`). One row
  per party, unique on `(meeting_id, start_utc, party)`.
- Reschedule or cancel: `cancel_pending(meeting_id)` marks `Pending` rows
  `Cancelled` in the same transaction as the change (Requirements 6.4, 8.4).
- Tick: `claim_due` returns rows due now. The first tick runs at process start, so
  after downtime a still-valid reminder is sent within one poll interval of
  resuming (Requirement 8.7). Rows whose Meeting started, was cancelled or was
  rescheduled are marked `Skipped` and never sent (8.5).
- Idempotency (8.3): row uniqueness gives one row per (meeting, start, party); the
  `Pending -> Dispatching` claim gives one dispatcher at most one send; the
  Idempotency_Key `reminder:{meeting_id}:{start_iso}:{recipient_account_id}` is the
  third layer inside the engine's dedup window.
- A failed send sets the row `Failed` and is never retried by the dispatcher
  (Requirement 8.10); the engine's own bounded retries (`EMAIL_MAX_ATTEMPTS`)
  happen inside the single send and the outcome is in the Delivery_Record.

Residual window: a reminder claimed (`Dispatching`) before a cancel commits may
still be delivered shortly after the cancel returns, because an email cannot be
recalled. "Cancel every pending Reminder" (Requirement 6.4) is implemented for all
rows not yet claimed. The window is one in-flight send.

The poll interval is validated to 1 to 120 seconds (default 30), which keeps the
5-minute delivery bound in Requirements 8.1 and 8.7 with margin.

### ServiceRecipientResolver and the identity contact client

- **Location:** `app/clients/identity.py` (extended)
- **Interface:**

```python
class IdentityContactClient(Protocol):
    async def get_contact(self, account_id: str) -> ResolvedRecipient: ...
    # raises AccountNotFoundError (404), IdentityUnavailableError (timeout, 5xx, bad body, 401)

class HttpIdentityClient:      # existing class gains: internal_api_key ctor arg + get_contact
class ServiceRecipientResolver:
    def __init__(self, client: IdentityContactClient) -> None: ...
    async def resolve(self, account_id: str) -> ResolvedRecipient | None   # None on any failure
```

The existing `IdentityRecipientResolver` (bearer-bound, used by the decline
notifier) is untouched. Error messages stay fixed strings (httpx errors embed the
internal URL, which must never reach the Frontend; Requirement 15.5). A 401 from
identity here means misconfiguration, not a user error, so it is treated as
`IdentityUnavailableError` and logged.

### identity-service additive endpoint

- **Location:** `backend/services/identity-service/app/api/internal_accounts.py`,
  registered at `/internal` in `app/api/router.py`; schema `AccountContactRead`
  in `app/schemas/auth.py`; setting `IDENTITY_INTERNAL_API_KEY` in
  `app/core/config.py` and `.env.example`.
- **Behavior:** compare `X-Internal-Api-Key` with `hmac.compare_digest`; 401 on a
  missing or wrong key; 404 when the account does not exist or its
  `account_state` is not `Active`; else `{email, preferred_locale}`. The
  `AccountService` gains `get_contact(account_id)` (no actor, no row-level rule,
  because the caller is a trusted service, and no other fields returned).
- **Startup rule:** when `APP_ENV != "dev"` and the key equals the placeholder,
  startup fails naming the setting.

### Shared Email_Capability additions (`backend/shared/shared/email/`)

These are technical, free of product logic, and additive.

1. **`messages.py`**

   ```python
   @dataclass(frozen=True)
   class Attachment:
       filename: str                      # basename only, <= 100 chars, no path separators or control chars
       media_type: str                    # "type/subtype"; must be in ALLOWED_ATTACHMENT_MEDIA_TYPES
       content: bytes
       parameters: Mapping[str, str] = field(default_factory=dict)   # e.g. {"method": "REQUEST"}

   # PreparedMessage and RenderedMessage each gain:  attachments: tuple[Attachment, ...] = ()
   ```

2. **`attachments.py` (new)**: `ALLOWED_ATTACHMENT_MEDIA_TYPES = frozenset({"text/calendar"})`
   (a later spec widens it), `MAX_ATTACHMENTS = 3`, `MAX_ATTACHMENT_BYTES = 262_144`,
   and `validate_attachments(attachments) -> list[str]` returning offending
   problems. `DeliveryEngine.submit` calls it next to the template check and raises
   `EmailValidationError(["attachments"])` **before any Send_Attempt**.
3. **`templates.py`**: `TEMPLATE_IDS` gains `slot_proposed`, `counter_proposed`,
   `counter_accepted`, `counter_rejected`, `meeting_confirmed`,
   `reschedule_requested`, `meeting_rescheduled`, `meeting_cancelled`,
   `meeting_reminder`, `calendar_event`, `calendar_event_cancelled`, each with
   `en.txt`, `ar.txt`, `he.txt` (the registry already refuses a template missing
   any locale). `TemplateRenderer` gains
   `render_text(template_id, locale, data) -> RenderedText(subject, body, locale,
   direction)`, which does the same substitution without needing a recipient, so
   the calendar title and description come from the same Template mechanism.
   `render` passes `attachments` through unchanged.
4. **`senders/local.py`**: `LocalEmailSink` records the whole `RenderedMessage`,
   including attachments, in `RecordedEmail` (so media type, parameters such as
   `method`, and full bytes are inspectable). In `smtp` mode it adds each
   attachment with `EmailMessage.add_attachment(content, maintype, subtype,
   filename=..., params=...)`. In `console` mode it logs filename, media type and
   method, not the bytes.
5. **`senders/ses.py`** (documented slot): the future SES sender must map
   attachments to a raw MIME send, or return `TERMINAL_FAILURE`; it must never
   drop an attachment silently. The shared conformance suite asserts this for every
   sender.
6. **`store.py` / `models.py`**: unchanged. Delivery_Records still hold no message
   content and no attachment data.

### Frontend

- **Location and responsibility**
  - `frontend/src/lib/scheduling/`: `paths.ts` (`CANDIDATE_SCHEDULING_PATH =
    "/candidate/scheduling"`), `schedulingApi.ts` (axios calls through the shared
    `api` instance; **separate TypeScript types** `SchedulingRequestSelf`,
    `MeetingSelf` and `SchedulingRequestAdmin`, `MeetingAdmin`, `MeetingOutcomeAdmin`,
    so the Candidate types have no write-up field), `useScheduling.ts` (TanStack
    Query hooks), `time.ts` (`formatInstant(isoUtc, locale)` using
    `Intl.DateTimeFormat` with `timeZoneName: "short"`, and `toUtcIso(localValue)`).
  - `frontend/src/components/scheduling/`: `AdminSchedulingPanel.tsx` (embedded
    in `AdminCandidateRecordPage.tsx`), `SlotProposalForm.tsx`,
    `CounterProposalReview.tsx`, `OutcomeForm.tsx`, `SlotListEditor.tsx`.
  - `frontend/src/pages/CandidateSchedulingPage.tsx`, route
    `CANDIDATE_SCHEDULING_PATH` inside the existing `RouteGuard roles={["Candidate"]}`
    block in `App.tsx`.
- **Forms:** React Hook Form + Zod. The slot-count rule (2 to 5 for a proposal,
  1 to 5 for a counter) is checked in the Zod schema and blocks submission before
  any request (Requirement 14.8). Inputs are `datetime-local`; `toUtcIso` converts
  to UTC.
- **i18n:** every string is a `scheduling.*` key present in `en.json`, `ar.json`
  and `he.json` (the existing `locales.test.ts` guards parity). Layout uses
  logical Tailwind utilities (`ms-*`, `me-*`, `text-start`) so the `dir` switch the
  i18n module already makes on `<html>` mirrors the layout without a reload.
- **Errors:** a mutation error maps `error.code` to `scheduling.errors.<category>`
  (`validation`, `conflict`, `dependency_unavailable`, `generic`); the form keeps
  its values and stays enabled (Requirement 14.7), following the pattern in
  `AdminCandidateRecordPage.tsx` (`actionErrorKey`).
- **Privacy:** the Candidate page imports only the `*Self` types and has no
  component that renders `write_up`.

### New configuration (documented in `.env.example`, each with a local default)

| Key (service) | Default | Validation |
|---|---|---|
| `REMINDER_LEAD_TIME_MINUTES` (candidate) | `1440` | Lenient, read as text: absent, non-numeric, zero, negative or outside 1 to 43200 falls back to 1440 (Requirement 8.2) |
| `REMINDER_TRIGGER` (candidate) | `local` | `local` or `disabled`; anything else fails startup naming the key |
| `REMINDER_POLL_INTERVAL_SECONDS` (candidate) | `30` | Integer 1 to 120; otherwise startup fails naming the key |
| `REMINDER_BATCH_SIZE` (candidate) | `50` | Integer 1 to 500; otherwise startup fails |
| `SCHEDULING_ORGANIZER_EMAIL` (candidate) | `no-reply@hasoub.local` | Syntactic email; otherwise startup fails |
| `IDENTITY_INTERNAL_API_KEY` (candidate and identity) | `local-dev-identity-internal-key` | Non-`dev` `APP_ENV` with the placeholder fails startup |

`NOTIFIER`, `EMAIL_*`, `IDENTITY_SERVICE_BASE_URL` and
`IDENTITY_CLIENT_TIMEOUT_SECONDS` already exist and are reused. Only the lead time
is lenient (its requirement says to default); the rest fail fast per Requirement
15.8. With none of the new keys set, the service starts on the local defaults
(Requirement 15.3). No key is an AWS key (Requirement 15.2).

## Data Models

All tables are in the `candidate-service` schema, created by Alembic revision
`0005_one_on_one_scheduling` (`down_revision = "0004_email_delivery"`), generated
with autogenerate and reviewed by hand. The revision also runs
`ALTER TYPE candidate_timeline_event_type ADD VALUE IF NOT EXISTS ...` for each new
event type inside `op.get_context().autocommit_block()` (PostgreSQL cannot add an
enum value inside a transaction block that then uses it). `tests/alembic/
test_migrations.py` is extended to cover upgrade and downgrade.

```mermaid
erDiagram
    CANDIDATE_RECORD ||--o{ SCHEDULING_REQUEST : has
    CANDIDATE_RECORD ||--o{ MEETING : has
    SCHEDULING_REQUEST ||--|{ SCHEDULING_SLOT : proposes
    SCHEDULING_REQUEST }o--o| MEETING : "replaces_meeting_id (while open)"
    MEETING }o--|| SCHEDULING_REQUEST : "scheduling_request_id (current)"
    MEETING ||--o| MEETING_OUTCOME : "recorded after"
    MEETING ||--o{ MEETING_RESCHEDULE_REQUEST : receives
    MEETING ||--o{ MEETING_REMINDER : schedules
```

```python
# models/enums.py (additions)
class SchedulingRequestStatus(StrEnum): PROPOSED="Proposed"; COUNTERED="Countered"; CONFIRMED="Confirmed"; WITHDRAWN="Withdrawn"; CANCELLED="Cancelled"; UNRESOLVED="Unresolved"
class MeetingStatus(StrEnum):           CONFIRMED="Confirmed"; CANCELLED="Cancelled"; COMPLETED="Completed"
class MeetingFormat(StrEnum):           VIDEO="video"; PHONE="phone"; IN_PERSON="in_person"
class SlotOrigin(StrEnum):              PROPOSAL="proposal"; COUNTER="counter"
class OutcomeDecision(StrEnum):         APPROVE="approve"; DECLINE="decline"
class ReminderParty(StrEnum):           CANDIDATE="candidate"; ADMIN="admin"
class ReminderStatus(StrEnum):          PENDING="Pending"; DISPATCHING="Dispatching"; SENT="Sent"; FAILED="Failed"; CANCELLED="Cancelled"; SKIPPED="Skipped"
```

| Table | Columns (type, constraint) | Indexes and invariants |
|---|---|---|
| `scheduling_request` | `id` uuid pk; `record_id` fk `candidate_record.id`; `status` enum; `proposed_by_account_id` varchar(64); `meeting_format` enum; `format_detail` varchar(2048); `replaces_meeting_id` fk `meeting.id` null (`use_alter`); `created_at`, `updated_at` tz | `ix(record_id)`; **partial unique `(record_id) WHERE status IN ('Proposed','Countered')`** = at most one open request per record |
| `scheduling_slot` | `id` uuid pk; `request_id` fk; `origin` enum; `start_utc` tz; `duration_minutes` smallint; `ordinal` smallint | `CHECK duration_minutes BETWEEN 15 AND 120`; `unique(request_id, origin, start_utc)`; `ix(request_id)`; counts (2 to 5, 1 to 5) enforced by the rules, not the schema |
| `meeting` | `id` uuid pk; `record_id` fk; `scheduling_request_id` fk (the request that set the current slot); `owner_admin_account_id` varchar(64); `start_utc` tz; `duration_minutes` smallint; `meeting_format` enum; `format_detail` varchar(2048); `status` enum; `ics_sequence` int default 0; `cancel_reason` varchar(500) null; `cancelled_by_account_id` varchar(64) null; `cancelled_by_role` varchar(16) null; `cancelled_at` tz null; `created_at`, `updated_at` | **partial unique `(record_id) WHERE status = 'Confirmed'`**; `CHECK duration_minutes BETWEEN 15 AND 120`; `ix(status, start_utc)` serves the pending-outcome and day queries |
| `meeting_outcome` | `id` uuid pk; `meeting_id` fk **unique**; `decision` enum; `write_up` text; `recorded_by_account_id` varchar(64); `recorded_at` tz | `CHECK char_length(btrim(write_up)) BETWEEN 1 AND 10000`; no other table references it |
| `meeting_reschedule_request` | `id` uuid pk; `meeting_id` fk; `requested_by_account_id` varchar(64); `reason` varchar(500) null; `requested_at` tz | `ix(meeting_id)` |
| `meeting_reminder` | `id` uuid pk; `meeting_id` fk; `party` enum; `recipient_account_id` varchar(64); `start_utc` tz (the slot instant this row is for); `due_at` tz; `status` enum; `created_at`, `updated_at` | **`unique(meeting_id, start_utc, party)`**; `ix(status, due_at)` for the due scan |

Notes on the model:

- **Current request of a Meeting.** `meeting.scheduling_request_id`. A request that
  once confirmed a Meeting and was later superseded by a reschedule keeps status
  `Confirmed` as history (the six statuses are fixed by the glossary). "Active"
  therefore means: `Proposed`/`Countered`, or the `Confirmed` request that is a
  `Confirmed` Meeting's current request. The propose guard uses this definition
  (see the propose-mode table).
- **No decline text is stored twice.** The Decline_Message stays on
  `candidate_record.decline_message` (existing column).
- **Instants.** All `*_utc`/`*_at` columns are `timestamptz`; the API returns ISO
  8601 with `Z`. Slot starts are whole minutes (normalized on input).
- **Timeline `detail`** for scheduling entries is exactly `{scheduling_request_id,
  meeting_id (if any), slot_start (ISO UTC)}`. It never holds a reason, write-up or
  decline text (Requirement 12.7). The reschedule reason lives only in
  `meeting_reschedule_request`; the cancel reason only on `meeting`.
- **System actor.** `SYSTEM_ACTOR_ID = "system:scheduling"` is defined for
  Requirement 12.8. No scheduling action in this design is system-initiated
  (Reminders append no timeline entry, per 12.6), so the constant is reserved for
  later specs.

### Pydantic schemas (`app/schemas/scheduling.py`)

Request models: `SlotIn(start: AwareDatetime, duration_minutes: int)`;
`MeetingFormatIn(kind: Literal[...], detail: str)`; `SlotProposalIn(slots:
list[SlotIn], format: MeetingFormatIn)`; `CounterProposalIn(slots: list[SlotIn])`;
`SelectSlotIn(slot_id: UUID)`; `ReasonIn(reason: str | None)`;
`OutcomeIn(decision, write_up: str, decline_message: str | None)`. They enforce
types only; counts, ranges and overlaps are checked by `slots.py` so that **every**
offending field is reported in one response.

Response models (separate classes, never one class with blanked fields):

| Candidate-facing | HL_Admin-facing |
|---|---|
| `SlotSelf(id, start, duration_minutes)` | `SlotAdmin(id, origin, start, duration_minutes)` |
| `MeetingFormatSelf(kind, detail)` | `MeetingFormatAdmin(kind, detail)` |
| `SchedulingRequestSelf(id, status, slots, counter_slots, format, meeting, replaces_meeting)` | `SchedulingRequestAdmin(id, record_id, status, proposed_by, slots, format, meeting, replaces_meeting_id, created_at, notification_delivered)` |
| `MeetingSelf(id, status, start, duration_minutes, format, cancel_reason)` | `MeetingAdmin(id, record_id, status, start, duration_minutes, format, owner_admin_account_id, cancel_reason, cancelled_by_role, reschedule_requests, outcome: MeetingOutcomeAdmin \| None)` |
| (none) | `MeetingOutcomeAdmin(decision, write_up, recorded_by_account_id, recorded_at)` |

`*Self` classes declare no field named or typed as an outcome, write-up or admin
note (Requirements 2.5, 13.8). The Meeting_Format `detail` is present for the
HL_Admin and for the Candidate linked to the record; the schemas are only ever
built for those two audiences, so no other requester receives it (Requirement 2.3).

## Sequence / Data Flow

### Candidate accepts a slot

```mermaid
sequenceDiagram
    participant C as Candidate
    participant R as Router
    participant S as SchedulingService
    participant DB as Postgres
    participant N as SchedulingNotifier
    participant I as identity-service
    participant E as DeliveryEngine / LocalEmailSink

    C->>R: POST /candidates/me/scheduling-requests/{id}/select {slot_id}
    R->>S: select_slot(session, id, slot_id)
    S->>DB: lock candidate_record FOR UPDATE; re-read request
    S->>S: decide_select (status, slot membership, 1 h lead)
    S->>DB: insert meeting, request=Confirmed, record=One_on_One_Scheduled,<br/>plan reminders, 1 timeline entry
    S->>DB: COMMIT (any failure: ROLLBACK, nothing persisted)
    S-->>R: Result(meeting, pending)
    R-->>C: 200 MeetingSelf
    R->>N: BackgroundTask pending.send()
    loop each party, independently
        N->>I: GET /internal/accounts/{id}/contact (X-Internal-Api-Key)
        I-->>N: email, preferred_locale
        N->>E: PreparedMessage + text/calendar attachment
        E-->>N: Delivery_State (Sent / Failed)
    end
```

### Reminder tick

```mermaid
sequenceDiagram
    participant T as ReminderTrigger
    participant D as ReminderDispatcher
    participant ST as ReminderStore
    participant N as SchedulingNotifier

    T->>D: tick (at start, then every interval)
    D->>ST: claim_due(now, batch) Pending to Dispatching (SKIP LOCKED)
    ST-->>D: claims + meeting/record snapshot
    loop each claim
        D->>D: decide_dispatch(row, meeting, record, now)
        alt SKIP (cancelled, completed, moved, started, record not scheduled)
            D->>ST: finish(row, Skipped)
        else SEND
            D->>N: send(meeting_reminder intent)
            N-->>D: report
            D->>ST: finish(row, Sent or Failed)
        end
    end
```

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all
valid executions of a system — essentially, a formal statement about what the
system should do. Properties serve as the bridge between human-readable
specifications and machine-verifiable correctness guarantees.*

This feature suits property-based testing: it is mostly pure rule logic (slot and
format validation, a state machine, reminder planning and dispatch, an `.ics`
printer and parser, key derivation, template rendering) with large input spaces.
The I/O layer (SQL, HTTP to identity, SMTP) is covered by integration tests, not
properties. Reflection merged the 150 acceptance criteria into the 20 properties
below; criteria that are examples, integration checks or smoke checks are covered
in "Testing Strategy".

### Property 1: Slot-set validation

*For any* list of Slots, any `now`, and any minimum count of 2 (proposal) or 1
(counter), the validator accepts the list if and only if its length is between the
minimum and 5, every Slot starts at or after `now` + 60 minutes, every duration is
between 15 and 120 minutes inclusive, and no two half-open intervals overlap or
share a start; when it rejects, it reports a path for **every** offending Slot
field and for the list itself when the count is out of range.

**Validates: Requirements 1.2, 1.3, 1.5, 4.1, 4.4**

### Property 2: Slot instants are normalized to UTC

*For any* timezone-aware datetime with any UTC offset, normalization yields the same
instant expressed in UTC with seconds and microseconds dropped, and every instant
returned by a response serializes with a `Z` suffix; *for any* naive datetime,
normalization is rejected.

**Validates: Requirements 2.2, 14.5**

### Property 3: Slot selectability boundary

*For any* Slot start and any `now`, a Slot is selectable (Candidate selection or
admin counter acceptance) if and only if `start >= now + 1 hour`; a Slot starting
less than one hour ahead, or already started, is never selectable.

**Validates: Requirements 3.1, 3.3, 4.6, 4.8**

### Property 4: Meeting_Format validation

*For any* format kind and detail string, `validate_format` accepts it if and only if:
for `video`, the detail is an `https` URL of 1 to 2048 characters; for `phone`, it
is 7 to 20 characters of digits with an optional leading `+`; for `in_person`, it
is 1 to 300 characters after trimming. A rejection names the offending field.

**Validates: Requirements 1.4, 1.5**

### Property 5: Bounded free-text validation

*For any* string, `normalize_reason` (limit 500) and the outcome validators (write-up
1 to 10000 characters, decline message 1 to 2000 characters, both after trimming)
accept it if and only if its trimmed length is within the limit, and an accepted
value is stored trimmed; *for any* decision value other than `approve` or `decline`,
and any `decline` without a valid decline message, validation fails and names each
offending field.

**Validates: Requirements 5.3, 6.1, 6.8, 10.1, 10.7**

### Property 6: Reminder lead-time resolution

*For any* raw configuration string or absence of one, `resolve_reminder_lead`
returns a duration within [1 minute, 30 days]; it returns the supplied value when
that value is a finite number inside the range, and 24 hours otherwise (absent,
non-numeric, non-finite, zero, negative, or out of range).

**Validates: Requirements 8.2**

### Property 7: Reminder planning

*For any* Meeting start, `now` and lead time, `plan_reminders` returns two rows
(one per party) with `due_at = start - lead` if and only if `start - now >= lead`,
and returns none otherwise; *for any* reschedule of a Meeting, the resulting set of
`Pending` rows is exactly the plan for the new start, with none left for the old
start.

**Validates: Requirements 8.1, 8.4, 8.6**

### Property 8: Reminder dispatch is idempotent and state-aware

*For any* sequence of Meeting events (confirm, reschedule, cancel, complete),
dispatcher ticks at increasing times, dispatcher restarts (a fresh dispatcher over
the same store), downtime gaps and send failures, the number of Reminder sends per
(meeting, start instant, party) is at most one; no Reminder is sent for a Meeting
that is `Cancelled` or `Completed`, whose start has passed, whose start was moved
since the row was planned, or whose candidate is no longer `One_on_One_Scheduled`;
a still-valid Reminder that came due during downtime is sent exactly once on the
first tick after resuming; and a failed send is never retried by the dispatcher.

**Validates: Requirements 6.4, 8.3, 8.4, 8.5, 8.7, 8.10**

### Property 9: Scheduling request and Meeting state machine

*For any* sequence of commands (propose, withdraw, select, counter-propose,
accept-counter, reject-counter, request-reschedule, cancel, record-outcome,
decline-candidate) issued with any actors and any times against the rule model:
every applied change is an edge in `REQUEST_TRANSITIONS` or `MEETING_TRANSITIONS`;
`Withdrawn`, `Cancelled` and `Unresolved` are never left; a record has at most one
`Proposed`/`Countered` request and at most one `Confirmed` Meeting at any time; a
request holds at most one counter-proposal; a Meeting is created at most once per
fresh confirmation and a reschedule keeps the same Meeting id and UID; a command
whose guards fail (wrong status, slot not in the set, slot too soon, record in the
wrong lifecycle state, meeting started or finished, outcome already recorded)
leaves the entire model state unchanged; rejecting a counter-proposal during a
reschedule leaves the original Meeting `Confirmed` at its original slot; and
declining a candidate withdraws any open request.

**Validates: Requirements 1.6, 1.7, 1.9, 1.10, 3.1, 3.2, 3.4, 4.2, 4.3, 4.5, 4.6, 4.7, 4.9, 5.1, 5.4, 5.6, 5.7, 6.1, 6.5, 10.1, 10.5, 10.6, 11.7, 11.8**

### Property 10: Lifecycle transition table and the cancel-only edge

*For any* pair of Lifecycle_States and any transition cause (or none), the
state machine permits the pair if and only if it is one of the six edges of
`candidate-registration-and-review` or the pair `(One_on_One_Scheduled,
Under_Review)` with cause `MEETING_CANCELLED`; `(One_on_One_Scheduled,
Under_Review)` without that cause, and every other pair, raises
`TransitionNotPermitted`; `Placed` and `Declined` remain terminal; `Approved_Active`
and `Declined` remain reachable only through explicit admin approve or decline.

**Validates: Requirements 11.2, 11.3, 11.5, 11.6**

### Property 11: Lifecycle consistency across scheduling sequences

*For any* sequence of the commands in Property 9, the candidate's Lifecycle_State
changes only along permitted edges; it becomes `One_on_One_Scheduled` exactly when
a first Meeting is confirmed from `Under_Review`; it stays `One_on_One_Scheduled`
through reschedules and through rejected or unresolved replacement requests; it
returns to `Under_Review` exactly on cancel of a `Confirmed` Meeting; it becomes
`Approved_Active` or `Declined` only by an explicit outcome (or explicit approve or
decline) command whose decision matches; and while no outcome, approve or decline
command has been issued, neither of those two states is ever reached.

**Validates: Requirements 5.4, 5.7, 6.2, 10.2, 10.3, 10.12, 11.1, 11.4**

### Property 12: One timeline entry per applied action

*For any* sequence of commands, each applied command appends exactly one scheduling
Candidate_Timeline entry (plus one `proposal_withdrawn` entry when it also
withdraws a request) with a non-empty actor and a UTC timestamp, entry `seq` is
strictly increasing per record, the entry carries `from_state` and `to_state` if and
only if the command changed the Lifecycle_State, a reschedule carries neither, and
a rejected command appends no entry.

**Validates: Requirements 11.1, 11.4, 11.5, 12.1, 12.2, 12.9**

### Property 13: Calendar invitation round trip

*For any* valid `CalendarInvitation` (any method, UID, sequence >= 0, UTC start and
end with end after start, title and description of arbitrary Unicode text including
Arabic and Hebrew, commas, semicolons, backslashes and newlines, and any
Meeting_Format kind and detail), `parse_invitation(render_invitation(x, e)) == x`,
and rendering the parsed value again yields the same bytes as the first rendering
for the same envelope.

**Validates: Requirements 7.6**

### Property 14: Calendar invitation well-formedness and sequence progression

*For any* Meeting and *for any* history of confirm, reschedule and cancel events,
every rendered invitation uses CRLF line endings, no physical line exceeds 75
octets and no multi-byte character is split by folding, start and end are UTC
(`Z`), the `ATTENDEE` is only the recipient, the output is accepted by an
independent iCalendar parser, the UID is identical across all invitations of that
Meeting, the first invitation is `REQUEST` with sequence 0, each later invitation
has sequence exactly one higher than the previous, and a cancel invitation has
method `CANCEL`.

**Validates: Requirements 5.5, 6.3, 7.1, 7.2, 7.3, 7.4**

### Property 15: Notification idempotency key

*For any* two notification intents, `notification_key` is equal if and only if they
have the same kind, entity id, recipient account id and event version; the key is
the same on every call for the same intent.

**Validates: Requirements 9.6**

### Property 16: Template rendering completeness and locale handling

*For any* scheduling notification kind, any locale string (including missing,
unsupported or mixed-case values) and any data values supplied by the data factory
(including values containing `$`, newlines in body fields and non-ASCII text),
rendering succeeds with every placeholder filled, embeds each slot and the format
detail verbatim, uses the Default_Locale `en` unless the locale is exactly `en`,
`ar` or `he`, sets direction `rtl` if and only if the resolved locale is `ar` or
`he`, never contains a line break in the subject, and renders the Reminder time as
the UTC ISO instant.

**Validates: Requirements 1.12, 8.9, 9.3, 9.4, 9.5**

### Property 17: Attachment passthrough in the Email_Capability

*For any* valid attachment set (media type `text/calendar`, arbitrary bytes up to
the size cap, any `method` parameter), submitting a message through the
`DeliveryEngine` to the `LocalEmailSink` records the same attachments with equal
bytes, media type and parameters; *for any* invalid attachment set (disallowed media
type, unsafe filename, too many, too large) the engine raises a validation error
before any Send_Attempt and records no send; and *for any* sender in the
conformance suite, an attachment is either delivered or reported as a failure, never
silently dropped.

**Validates: Requirements 7.7, 7.8**

### Property 18: Candidate-facing artifacts never carry the write-up

*For any* Meeting with *any* recorded Outcome_Write_Up (generated with a unique
marker), every Candidate-bound artifact built for that Meeting (the `*Self`
response bodies, the Candidate timeline view, every notification `data` mapping,
every rendered email subject and body, every `.ics` file, and every Delivery_Record)
does not contain the write-up text, and no `*Self` schema, recursively, defines a
field for it; the Candidate timeline view exposes no `detail` or actor field; and
the scheduling timeline `detail` contains only the keys `scheduling_request_id`,
`meeting_id` and `slot_start`.

**Validates: Requirements 2.5, 7.5, 9.12, 10.10, 10.11, 12.7, 12.10, 13.8**

### Property 19: Authorization matrix and row-level ownership

*For any* session (role `HL_Admin`, `Candidate` linked or not linked to the target
record, `Referrer`, unrecognized role, or none), any scheduling action and any
target (existing own, existing foreign, missing), the outcome equals the matrix:
no session -> unauthenticated; `Referrer` or unrecognized -> forbidden; admin-only
actions with a non-admin -> forbidden; Candidate actions on a foreign **or missing**
target -> the identical forbidden result (no existence disclosure); cancel allowed
for any `HL_Admin` and for the linked `Candidate` only; and every forbidden or
unauthenticated outcome leaves scheduling state unchanged. The service-layer check
produces this result even when the router dependency is bypassed.

**Validates: Requirements 2.3, 2.4, 3.5, 4.10, 5.8, 6.6, 10.8, 13.1, 13.2, 13.3, 13.4, 13.5, 13.7**

### Property 20: Pending-outcome and day queries

*For any* set of Meetings and any `now`, the pending-outcome predicate selects
exactly those with status `Confirmed`, `start <= now` and no outcome, ordered by
start ascending; *for any* day and UTC offset in [-840, 840] minutes, the day query
selects exactly the Meetings whose start lies in `[day 00:00, day 24:00)` at that
offset, ordered by start ascending, and is empty when none match.

**Validates: Requirements 10.13, 10.14**

## Error Handling

All errors use the existing envelope (`{"error": {code, message, field, fields,
...}}`) from `app/api/errors.py`. Messages are fixed strings; none contains an
internal address (Requirement 15.5).

| Situation | Detection | Response | Requirement |
|---|---|---|---|
| Slot count, range, lead, overlap or format invalid | `validate_slot_set`, `validate_format` | 422 `validation_error`, `fields` lists every path (e.g. `slots[2].start`); nothing created | 1.5, 4.4 |
| Reason over 500, write-up empty or over 10000, bad decision, decline without message | `normalize_reason`, outcome validators | 422 `validation_error` with `fields`; state unchanged | 5.3, 6.8, 10.7 |
| Record not `Under_Review` (or `One_on_One_Scheduled` in reschedule mode) | `decide_propose` | 409 `scheduling_request_status_conflict` with `current_status` set to the Lifecycle_State | 1.6, 11.5, 11.7 |
| Active request already exists | partial unique index or guard | 409 `scheduling_request_exists`; existing request unchanged | 1.7 |
| Withdraw or counter on a wrong status | `decide_*` | 409 `scheduling_request_status_conflict` with `current_status`; `counter_proposal_exists` when already `Countered` | 1.10, 4.3, 4.5, 4.9 |
| Selected slot id not in the proposal or counter | `decide_select`, `decide_counter_accept` | 422 `slot_not_in_proposal`, `field=slot_id` | 3.2, 4.8 |
| Slot starts within the hour or has started | `is_selectable` | 409 `slot_unavailable` | 3.3, 4.8 |
| Admin unknown record or request | lookup | 404 `not_found` | 1.8, 1.11 |
| Candidate target missing **or** foreign | joined-to-own-record lookup | 403 `forbidden`, identical body in both cases | 2.4, 3.5, 6.6, 13.4 |
| Wrong role | `require_role` then service re-check | 403 `forbidden` | 4.10, 5.8, 10.8, 13.2, 13.7 |
| No or invalid session | `get_current_session` | 401 `unauthenticated` | 13.6 |
| identity-service unavailable during Session resolution | `get_current_session` | 503 `dependency_unavailable`; no retry; state unchanged | 13.11 |
| Reschedule, cancel or outcome on a started, cancelled or completed Meeting | `decide_*` | 409 `meeting_not_cancellable` / `meeting_not_reschedulable` / `meeting_not_started` / `outcome_exists` | 5.6, 6.5, 10.5, 10.6 |
| New edge attempted without the cancel cause | `LifecycleStateMachine` | 409 `transition_not_permitted` with `current_status`; no entry | 11.3, 11.5 |
| Approve/decline transition fails during outcome | exception from `*_uncommitted` | whole transaction rolled back; the transition error is returned | 10.9 |
| Concurrent actions on one candidate | record row lock; unique-index `IntegrityError` mapped | exactly one applies; others 409 | 3.6 |
| Flush, timeline or commit failure | any exception before `commit()` | `rollback()`; 500-class error for the caller to retry; nothing persisted, no email | 3.8, 6.9, 10.4, 11.9, 12.3, 12.4 |
| Email send fails or is rejected | `EmailCapabilityError` or `FAILED` state | logged; Delivery_Record `Failed`; committed state untouched; other party still attempted; admin propose response sets `notification_delivered=false` | 1.13, 7.9, 9.10 |
| Recipient unresolved (identity down, no email, account not `Active`) | resolver returns `None` | engine records terminal `Failed` with no Send_Attempt; other party still sent | 7.10, 9.8 |
| Invalid attachment | `validate_attachments` | `EmailValidationError("attachments")` before any send | 7.7 |
| Reminder send fails | engine `FAILED` or exception | row `Failed`; never retried by the dispatcher; Meeting unchanged | 8.10 |
| Reminder tick raises | dispatcher catches per claim | logged; the loop continues; next tick runs | 8.1 |
| Invalid new setting | pydantic validation or `build_reminder_trigger` at startup | process refuses to start, message names the setting; no data touched | 15.8 |
| Malformed `.ics` passed to the parser | `parse_invitation` | `InvalidInvitation` (test and tooling use; never user input) | 7.6 |

## Testing Strategy

The feature uses both kinds of tests. Property tests cover the pure rule modules;
example, integration and smoke tests cover I/O, wiring and UI. Everything runs with
no AWS credentials against the `LocalEmailSink` and a local Postgres
(Requirements 15.2, 15.6).

### Property-based tests

- **Library:** Hypothesis (already a dev dependency of `candidate-service` and
  `shared`). Frontend slot-count blocking is example-tested; no frontend property
  library is added.
- **Iterations:** every property test runs at least 100 examples
  (`@settings(max_examples=100)` or a registered profile with a floor of 100).
- **One test per property.** Each carries a comment tag in the form
  `Feature: one-on-one-scheduling, Property N: <property title>`.
- **Stateful properties (9, 11, 12)** use `hypothesis.stateful.RuleBasedStateMachine`
  with rules for each command. They run in two bindings: the **pure binding**
  (in-memory interpreter of the `Effects` values, 100+ examples, no database), and
  the **DB binding** (the real `SchedulingService` on Postgres, marked
  `integration`, skipped when `DATABASE_URL` is unset, 25 examples because each step
  costs a transaction). Both compare against the same invariants. This follows the
  decision guide: high-cost I/O uses a mock-backed property plus an integration run.
- **Property 8** drives `ReminderDispatcher` with an in-memory `ReminderStore`, a
  `ManualTrigger`, a fake clock and a fake `SchedulingNotifier` that can be told to
  fail.
- **Property 14** uses `icalendar` (dev only) as the independent validity oracle and
  asserts the folding and CRLF rules directly.
- **Property 17** lives in `backend/shared/tests/` and runs the shared sender
  conformance suite against `LocalEmailSink`.
- **Generators:** slot lists from a bounded `datetime` strategy around `now` that
  deliberately hits the 60-minute, 1-hour, 15/120-minute and adjacent-interval
  boundaries; text from `st.text` with `blacklist_categories=("Cs", "Cc")` plus `\n`,
  mixed with Arabic and Hebrew ranges; write-ups as `"WRITEUP-" + uuid4().hex + text`
  so a substring match is unambiguous.

| Property | Test file (mirrors `app/`) |
|---|---|
| 1, 2, 3, 4, 5 | `tests/services/test_slots.py` |
| 6, 7 | `tests/services/test_reminder_rules.py` |
| 8 | `tests/services/test_reminders_property.py` |
| 9, 11, 12 | `tests/services/test_scheduling_machine_property.py` (pure) and `tests/integration/test_scheduling_machine_db.py` (DB) |
| 10 | `tests/services/test_lifecycle.py` (extended) |
| 13, 14 | `tests/services/test_invitations.py` |
| 15, 16 | `tests/services/test_scheduling_notifications.py` |
| 17 | `backend/shared/tests/email/test_attachments.py` |
| 18 | `tests/services/test_candidate_visibility.py` |
| 19 | `tests/api/test_scheduling_authorization.py` |
| 20 | `tests/services/test_scheduling_queries.py` (predicate) with a SQL equivalence check in `tests/integration/` |

### Example and edge-case tests

- 1.8, 1.11, 2.1, 2.6 to 2.8: lookup and read examples.
- 1.13, 7.9, 7.10, 9.8, 9.10: fake sender or resolver failures after commit; assert
  committed state, `notification_delivered`, Delivery_Record and that the other
  party is still sent.
- 4.11, 5.2, 6.7, 9.2: the intent kinds and recipients per event, including that a
  counter acceptance sends `counter_accepted` to the Candidate and
  `meeting_confirmed` to the admin, each with one invitation.
- 11.6: the transition set equals the six spec-2 edges plus one.
- 12.5, 12.6, 12.8, 12.11, 12.12: immutability of new event types, no timeline entry
  from a Reminder, the reserved system actor, ordering, foreign timeline rejection.
- 13.6, 13.11, 15.5: unauthenticated and identity-down paths; error bodies contain no
  host or port.
- 13.8: a schema introspection test walks every `*Self` class and fails if any field
  or nested type is the outcome or contains `write_up`.
- 15.7: the same dispatcher scenario run under `LocalIntervalTrigger` (with a short
  interval) and `ManualTrigger` yields identical sends.
- 15.8: each new setting with an invalid value fails startup and names the setting;
  an unset environment starts on defaults (15.3).
- Frontend (Vitest + Testing Library): 14.1 and 14.2 render the right controls per
  screen; 14.4 language switch to `ar`/`he` sets `dir="rtl"` without reload; 14.5
  `formatInstant` shows local time and zone name; 14.6 the Candidate page renders no
  write-up; 14.7 error mapping keeps values and leaves the form editable; 14.8
  slot-count blocking sends no request. `locales.test.ts` enforces the `scheduling.*`
  keys in all three locales (14.3).

### Integration tests (Postgres, marked, skipped without `DATABASE_URL`)

- Atomicity and rollback by fault injection at flush, timeline append and commit for
  select, accept-counter, cancel, outcome and decline (3.8, 6.9, 10.4, 10.9, 11.9,
  12.3, 12.4); no notification is sent after a rollback (9.9).
- Concurrency: N parallel `select_slot` / `cancel` calls on one request leave exactly
  one applied, one Meeting (3.6).
- Partial unique indexes reject a second open request or second `Confirmed` Meeting.
- Alembic upgrade and downgrade of `0005_one_on_one_scheduling` (including the enum
  `ADD VALUE`).
- Review-queue ordering after a cancel returns each re-entered record once.
- Latency smoke checks for 3.1 (3 seconds), 5.2 and 5.5 (60 seconds) and 8.1/8.7
  (5 minutes) using the local trigger with a shortened interval.

### Cross-service contract tests

- identity-service: `GET /internal/accounts/{id}/contact` returns 401 without or with a
  wrong key, 404 for unknown and non-`Active` accounts, and exactly
  `{email, preferred_locale}` otherwise; startup fails with the placeholder key when
  `APP_ENV != dev`.
- candidate-service: `HttpIdentityClient.get_contact` against a mock transport using
  that response shape, covering 200, 401, 404, timeout and an invalid body.

### Smoke tests

9.1, 9.3, 9.7, 9.11, 13.9, 13.10, 15.1, 15.2, 15.4, 15.6: no direct provider imports in
`app/services/scheduling_*`, every Template loads in all three locales, no
`shared.email` bypass, no AI import reaches `meeting_outcome`, and the suite passes
with no AWS environment variables.

### Verification commands

Per `AGENTS.md`, from `backend/services/candidate-service`, `backend/services/identity-service`
and `backend/shared`: `uv run ruff check . && uv run ruff format --check . && uv run mypy . && uv run pytest`.
From `frontend/`: `npm run lint && npm run format:check && npm run typecheck && npm run test && npm run build`.

## Design decisions that clarify the requirements

The requirements left these points open or in tension. The design chose as follows.
Items 2 and 4 may warrant a requirements revision; the design offers to return to
requirements for them.

1. **Propose has two modes (Requirements 1.1, 1.6, 1.7 vs 5.1).** Requirement 1.1
   and 1.6 describe a proposal against an `Under_Review` record with no `Confirmed`
   request, while 5.1 lets an admin propose against a `Confirmed` Meeting. The server
   derives the mode (fresh vs reschedule) from state; the client sends the same
   payload. See the propose-mode table.
2. **Direct approve or decline while a Meeting is `Confirmed` (gap).** Requirements
   10.12 and 11.8 allow the existing approve and decline actions on a
   `One_on_One_Scheduled` record, but only a `Proposed`/`Countered` request is
   withdrawn. A `Confirmed` Meeting would stay `Confirmed` for a candidate who is
   already `Approved_Active` or `Declined`, would appear in the pending-outcome list
   (10.13), and could not be completed (the outcome transition would fail, 10.9). The
   design does the minimum that does not contradict the text: Reminders are
   suppressed when the record is no longer `One_on_One_Scheduled` (Property 8), and
   10.13 is implemented literally. **Recommended requirements change:** make a direct
   approve or decline complete or cancel the `Confirmed` Meeting in the same
   transaction, or exclude such Meetings from the pending-outcome list.
3. **Cancel also withdraws an open replacement request.** Requirement 6 is silent.
   Without this, a cancelled Meeting could be "rescheduled" by confirming a stale
   replacement request.
4. **One timeline entry per action, event type is the action.** Requirements 12.1 and
   12.2 require exactly one entry per action with the state change in the same entry,
   so the entry for an acceptance is `slot_accepted` or `counter_accepted` carrying
   `from_state`/`to_state`, and for an outcome is `meeting_outcome_recorded` with
   `detail.decision`. The spec-2 event types `scheduled_one_on_one`, `approved` and
   `declined` are therefore not emitted for scheduling-driven transitions; consumers
   (spec 6 and spec 11) must read `to_state`, not only the event type. The cancel
   transition adds a second `Under_Review` entry, which is why the review-queue query
   is changed to use the latest entry per record.
5. **Counter-proposal acceptance notification.** Requirement 4.11 asks for a
   notification to the other party and Requirement 7.1 for a confirmation to both.
   To keep "exactly one notification of the matching kind per recipient" (9.2), the
   Candidate receives `counter_accepted` (which carries the invitation) instead of a
   second `meeting_confirmed`; the admin receives `meeting_confirmed`.
6. **Slot starts are truncated to whole minutes.** Invitations carry second
   precision, so the round trip (7.6) needs a canonical form. Truncation never
   rejects an otherwise valid Slot; validation runs on the truncated value.
7. **"Calendar day" (10.14) is a fixed UTC offset.** The query takes
   `utc_offset_minutes` so the server needs no timezone database (the slim Docker
   image has none). DST-crossing days are handled by the client sending the offset
   for that day.
8. **Existence non-disclosure differs from spec 2.** Spec 2's record fetch returns
   404 for missing and 403 for foreign. Requirement 13.4 forbids disclosing
   existence for scheduling targets, so Candidate lookups return the same 403 for
   both.
9. **Notifications are not durable across a crash; Reminders are at-most-once.** A
   process crash between commit and send loses that email (the same behavior as the
   decline notification). A Reminder claimed just before a cancel may still be
   delivered. Both are listed so the trade-off is deliberate. A transactional outbox
   is the upgrade path if it matters.
10. **Only the Reminder lead time is lenient.** Requirement 8.2 says to default on an
    invalid value; Requirement 15.8 says to refuse to start on an invalid required
    setting. The lead time follows 8.2; every other new setting follows 15.8.
11. **No automatic expiry of a `Proposed` request.** If every proposed slot passes
    without a response, the request stays `Proposed` and the admin withdraws it. The
    requirements define no expiry, so none is built.
12. **Ownership follows the latest proposer.** The Meeting owner changes to the
    proposer of the replacement request when a reschedule is agreed. Authorization
    does not depend on ownership.

## Requirements Traceability

| Requirement | Design element(s) |
|---|---|
| 1.1, 1.6, 1.7 | `decide_propose` and propose-mode table; partial unique index on open requests; Property 9 |
| 1.2, 1.3, 1.5 | `validate_slot_set`; Property 1 |
| 1.4 | `validate_format`; Property 4 |
| 1.8, 1.11 | Admin lookups return `NotFound`; example tests |
| 1.9, 1.10 | `decide_withdraw`; `REQUEST_TRANSITIONS`; Property 9 |
| 1.12 | `slot_proposed` Template and data factory; Property 16 |
| 1.13 | `PendingNotifications.send` awaited by the admin propose router; `notification_delivered` |
| 2.1, 2.5, 2.6, 2.7, 2.8 | `*Self` / `*Admin` schemas, current-request rule, history endpoint; Properties 18 |
| 2.2 | `normalize_start`; Property 2 |
| 2.3, 2.4 | Joined-to-own-record lookup; Property 19 |
| 3.1 | Confirm effects, single transaction; Properties 9, 11 |
| 3.2, 3.3, 3.4 | Guard order in `decide_select`; `is_selectable`; Properties 3, 9 |
| 3.5 | Ownership lookup returning `Forbidden`; Property 19 |
| 3.6 | Record row lock, partial unique indexes; concurrency integration test |
| 3.7, 4.11 | `meeting_confirmed` / `counter_*` intents; example tests |
| 3.8, 6.9, 10.4, 10.9, 11.9, 12.3, 12.4 | Single transaction with rollback; fault-injection tests |
| 4.1, 4.4 | `validate_slot_set` with min 1; `decide_counter`; Properties 1, 9 |
| 4.2, 4.3, 4.5, 4.9 | `counter_proposal_exists`, status guards; Property 9 |
| 4.6, 4.7, 4.8 | `decide_counter_accept`, `decide_counter_reject`; Properties 3, 9, 11 |
| 4.10 | `require_role` plus service re-check; Property 19 |
| 5.1, 5.4, 5.6, 5.7 | Reschedule mode, Meeting update in place; Properties 9, 11 |
| 5.2 | `request_reschedule`, `meeting_reschedule_request`, `reschedule_requested` intent |
| 5.3, 6.8 | `normalize_reason`; Property 5 |
| 5.5, 6.3, 7.1 to 7.4 | `invitation_builder`, `render_invitation`, `ics_sequence`; Property 14 |
| 5.8, 6.6 | Ownership and role checks; Property 19 |
| 6.1, 6.2, 6.5, 6.7 | Cancel effects; Properties 5, 9, 11 |
| 6.4, 8.3 to 8.5, 8.7, 8.10 | `meeting_reminder`, `ReminderDispatcher`, `decide_dispatch`; Property 8 |
| 7.5, 9.12, 10.10, 10.11, 12.7, 12.10, 13.8 | Separate schemas, `meeting_outcome` table, allow-listed data factories; Property 18 |
| 7.6 | `render_invitation` / `parse_invitation`; Property 13 |
| 7.7, 7.8 | `Attachment`, `validate_attachments`, `LocalEmailSink`; Property 17 |
| 7.9, 7.10, 9.8, 9.10 | `EmailSchedulingNotifier` per-intent isolation; engine `Failed` handling; example tests |
| 8.1, 8.6 | `plan_reminders`; Property 7 |
| 8.2 | `resolve_reminder_lead`; Property 6 |
| 8.4 | `cancel_pending` + `plan` on reschedule; Properties 7, 8 |
| 8.8, 15.7 | `ReminderTrigger` interface, `LocalIntervalTrigger`, `ManualTrigger`; settings table |
| 8.9, 9.3, 9.4, 9.5 | Shared Templates and `render_text`; Property 16 |
| 9.1, 9.7, 9.11 | `SchedulingNotifier` over `DeliveryEngine`; typed client; `NOTIFIER` setting |
| 9.2 | Intent kinds table; example tests |
| 9.6 | `notification_key`; Property 15 |
| 9.9 | Intents collected in the transaction and sent after `commit()`; integration test |
| 10.1, 10.5, 10.6, 10.7 | `decide_outcome`; Properties 5, 9 |
| 10.2, 10.3, 10.12 | `approve_uncommitted` / `decline_uncommitted`; Properties 10, 11 |
| 10.8, 13.1, 13.2, 13.3, 13.4, 13.5, 13.7 | Router `require_role` plus service re-check; Property 19 |
| 10.13, 10.14 | `pending_outcome`, `meetings_on_day`; Property 20 |
| 11.1, 11.4 | Confirm effects; Properties 11, 12 |
| 11.2, 11.3, 11.5, 11.6 | `CAUSE_REQUIRED`, `TransitionCause`; Property 10 |
| 11.7, 11.8 | `decide_propose`, `decline_uncommitted` + `withdraw_open_requests`; Property 9 |
| 12.1, 12.2, 12.9 | `TimelineService.append` per action; Property 12 |
| 12.5, 12.6, 12.8, 12.11, 12.12 | Existing mapper listeners; no timeline entry from Reminders; `SYSTEM_ACTOR_ID`; example tests |
| 13.6, 13.11 | `get_current_session`; existing behavior |
| 13.9, 13.10 | No AI path touches `meeting_outcome`; server-side enforcement; smoke tests |
| 14.1 to 14.8 | Frontend components, `lib/scheduling/`, i18n keys, Zod schemas; Vitest examples |
| 15.1 to 15.6 | No new service; local trigger and sink; `.env.example`; `app/clients/` only; offline tests |
| 15.8 | Settings validation and `build_reminder_trigger`; edge-case tests |
