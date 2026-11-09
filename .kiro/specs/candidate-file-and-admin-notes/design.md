# Design Document

**Status:** approved (2026-11-08)

## Overview

This design implements the candidate file for Hasoub Talent Bridge (roadmap
spec 6): the complete admin file view, the restricted Candidate self-view,
two-tier admin notes, the HL_Admin file view audit log, and candidate data
deletion on request with erasure. The feature is owned end to end by
**`candidate-service`**. No microservice is introduced and no AWS resource is
provisioned.

`candidate-service` is the sole owner of everything this feature persists: the
two admin-note stores, the `File_View_Audit_Log`, the `Deletion_Request`, the
`Erasure_Tombstone`, the declined-account cooling retention, and the new
timeline events. It reads, and does not copy, the data it composes into the
file: the `Candidate_Record` and `Candidate_Timeline` (spec 2) and the
`CV_Version`s and `Confirmed_CV_Facts` (spec 4). `identity-service` remains the
source of truth for accounts and roles (spec 1) and is reached only through the
existing `IdentityClient`.

`ai-matching-service` is involved in exactly two narrow ways, both through
contracts and never through shared storage:

1. **Erasure (candidate-service calls ai-matching-service).** When a Candidate
   is erased, candidate-service asks ai-matching-service to erase the AI-derived
   artifacts it holds for that candidate. That erasure endpoint does not exist
   yet, so this design adds one small, additive contract to
   ai-matching-service (`POST /erasure-requests`, plus a tombstone table that
   prevents an in-flight parse from resurrecting erased data). This is the only
   change outside `candidate-service`.
2. **AI-usable notes (ai-matching-service may call candidate-service).** A
   dedicated internal contract, the `AI_Notes_Contract`, returns AI-usable notes
   on request. Nothing is ever pushed to ai-matching-service. Consumption by
   search and scoring belongs to `matching-and-scoring` (spec 10).

Key decisions made between alternatives:

- **Human-only notes are isolated by storage and import structure, not by
  filtering.** `AI_Usable` and `Human_Only` notes live in two separate tables
  with two separate ORM classes. The code that serves the AI contract, the
  outbound clients and the internal routers never imports the human-only model
  or table. A single table with a `WHERE tier = 'AI_Usable'` filter was rejected:
  one forgotten or wrong predicate would leak a human-only note, and the
  requirement is that no query used to serve the contract *can* return one
  (Requirement 6.3). The separation is enforced by tests that inspect imports and
  captured SQL, so the invariant is checkable (Requirements 6.8, 6.9).
- **Role-restricted responses are separate Pydantic schemas**, never one schema
  with fields blanked out (`structure.md`). `CandidateFileAdmin` and
  `CandidateFileSelf` are unrelated types. `CandidateFileSelf` is composed only
  from the existing `*Self` schemas, so admin-internal content cannot be added to
  it by accident. A test walks the generated JSON schema and fails if a forbidden
  field name appears (Requirements 4.1, 4.3).
- **Candidate timeline visibility is a default-deny allow-list.** A new
  `TimelineEventType` is invisible to Candidates until someone deliberately adds
  it to `CANDIDATE_VISIBLE_EVENT_TYPES` (Requirements 4.4 to 4.6).
- **Audit recording lives in the service layer, in the same transaction as the
  read.** A router cannot forget to audit, and if the audit entry cannot be
  written the data is never returned (Requirements 9.1 to 9.7, 9.11).
- **Erasure is a resumable, idempotent pipeline, not one big transaction.**
  Object-storage deletion and the ai-matching-service call cannot join a
  database transaction. The pipeline orders them so that every failure leaves a
  state that a retry can finish: files first (references still in the database),
  then one atomic local database transaction, then the downstream call
  (Requirements 13.7 to 13.10, 13.15).
- **An erased candidate becomes an inert shell, not a deleted row.** Requirement
  13.12 requires timeline entries for deletion status changes after the data is
  gone, and the timeline references the record. The `candidate_record` row is
  kept as a shell: every personal column is overwritten, `account_identifier` is
  replaced with an opaque value, and an `erased_at` marker makes every query
  treat it as absent (Requirements 1.6, 13.16). The alternative, deleting the row,
  would orphan or destroy the timeline entries Requirement 13.12 asks for.
- **Cooling-period retention after erasure is a separate tiny table**
  (`declined_erasure_retention`) holding only the `Account_Identifier` and the
  decline time. It is consulted by registration and removed once the cooling
  period has elapsed (Requirements 14.2, 14.3).

New dependencies: **none at runtime.** Hypothesis is already a dev dependency
from specs 2 and 4 and is the property-based testing library for this spec.
Frontend: no new package; the delete-confirmation step is an inline confirmation
region, not a modal library.

### Gaps and decisions needing confirmation

Requirements are not changed by this document. Where they were silent, the
design chose the least surprising behavior and lists it here so it can be
confirmed or turned into a requirements revision.

| # | Topic | Design choice | Why it needs a look |
|---|-------|---------------|---------------------|
| D1 | ai-matching-service erasure contract | Requirement 13.5 assumes a "published" contract; none exists. This design adds `POST /erasure-requests` and an `erased_cv_version` tombstone table to ai-matching-service (its own migration). | Touches a second service. Requirement 15.9 is read as covering candidate-service's schema only. |
| D2 | Leaving `Erasing` | Requirement 13.10 leaves status `Erasing` on storage failure but defines no way out. A `retry` action is accepted for `Erasing` and `Completed_Pending_Downstream`, and is a no-op for `Completed`. `fulfil` still rejects anything except `Requested` (13.2). | Requirement 13.8 defines retry only for `Completed_Pending_Downstream`. |
| D3 | Erased shell | The record row stays as an inert shell carrying its `lifecycle_state` (a NOT NULL column that is not a profile field). Nothing reads it. | If `lifecycle_state` must also go, `candidate_record.lifecycle_state` must become nullable, which ripples through spec 2 types. |
| D4 | Which reads are audited | All HL_Admin `GET` endpoints that return record data, the timeline, notes or CV data. The review queue writes one `file` entry per record it lists. State-changing endpoints (approve, decline, review) are not audited as views; they already write timeline entries with actor and time. | Requirement 9.11 says "views"; View_Type has no value for the queue. |
| D5 | Cooling retention purge | Expired retention rows are ignored by time and deleted lazily (on registration and on every fulfil). There is no scheduler until a worker exists. | Requirement 14.2 says "delete them once it has"; strictly this needs a scheduled sweep (candidate for spec 12). |
| D6 | Audit scrub on erasure | Requirement 14.4 keeps only four fields per audit entry, but 9.3 adds a `cv_version_id`. Erasure sets that column to null on the record's entries. This is the one sanctioned mutation of audit rows. | It is an exception to append-only, performed by the erasure transaction only. |
| D7 | Completion email address | The contact email is held on the `deletion_request` row from fulfil until the `Completed` transaction, where it is cleared in the same commit and passed to the notifier in memory. A crash between commit and send loses the notice, which Requirement 13.14 tolerates. | Personal data is retained during `Erasing` and `Completed_Pending_Downstream`; Requirement 13.13 only constrains retention after the notice. |

## Architecture

```mermaid
graph TD
    FE[Frontend SPA<br/>single public API origin] -->|HTTP, bearer token| API

    subgraph candidate-service
        API[app/api routers<br/>thin, role dependency only]
        DEP[app/api/deps.py<br/>get_current_session / require_role / require_internal_caller]
        FILE[services/candidate_file.py<br/>CandidateFileService]
        NOTES[services/admin_notes.py<br/>AdminNoteService<br/>admin only, both tiers]
        AINOTES[services/ai_notes.py<br/>AiNotesService<br/>AI-usable table ONLY]
        AUD[services/file_audit.py<br/>FileViewAuditService]
        DEL[services/deletion.py<br/>DeletionService]
        ERA[services/erasure.py<br/>ErasureService]
        VIS[services/timeline_visibility.py<br/>allow-list]
        CAND[CandidateService / CvService / TimelineService<br/>existing, extended]
        STORE{{ObjectStore<br/>+ delete, exists}}
        NOTIF{{Notifier<br/>+ notify_erasure_completed}}
        AIC[clients/ai_matching.py<br/>+ erase_artifacts]
        API --> DEP
        API --> FILE & NOTES & AINOTES & DEL & ERA
        FILE --> CAND & NOTES & AUD & VIS
        NOTES --> TL[TimelineService]
        DEL --> TL
        ERA --> STORE & AIC & NOTIF & TL
        CAND --> AUD
        FILE & NOTES & DEL & ERA & AINOTES --> DB[(candidate DB<br/>own schema + Alembic)]
    end

    AIC -->|POST /erasure-requests<br/>timeout <= 30s| AIM[ai-matching-service<br/>erase artifacts + tombstone]
    AIM -.->|GET /internal/.../ai-notes<br/>internal credential, on request only| AINOTES
    DEP --> IDC[clients/identity.py] --> IDS[identity-service]

    style AINOTES stroke:#2a7,stroke-width:3px
```

The green box is the AI boundary. Everything that can be reached by an internal
caller (`AiNotesService`, `app/api/internal_ai_notes.py`, `app/schemas/ai_notes.py`)
and everything that can talk to another service (`app/clients/*`) sits on the
AI side of an import wall. `AdminNoteService` and the human-only model are on
the other side. No module on the AI side may import them.

```mermaid
graph LR
    subgraph human side - admin only
        HM[models/human_only_note.py]
        AS[services/admin_notes.py]
        AR[api/candidate_file.py notes routes]
    end
    subgraph AI side - reachable by internal callers and outbound clients
        AM[models/ai_usable_note.py]
        IS[services/ai_notes.py]
        IR[api/internal_ai_notes.py]
        CL[clients/*]
    end
    AS --> HM
    AS --> AM
    IS --> AM
    IR --> IS
    IS -. forbidden .-> HM
    IR -. forbidden .-> HM
    CL -. forbidden .-> HM
    CL -. forbidden .-> AS
```

### Owning service per concern (AGENTS.md multi-service rule)

| Concern | Owner |
|---------|-------|
| Candidate file composition, self and admin views, visibility rule | candidate-service |
| Admin notes (both tiers), `AI_Notes_Contract` | candidate-service |
| `File_View_Audit_Log` | candidate-service |
| `Deletion_Request`, erasure orchestration, `Erasure_Tombstone`, cooling retention | candidate-service |
| Erasure of AI-derived artifacts (`Raw_Extraction`, `Structured_Extraction`, `Parse_Job`) and the erased-version tombstone | ai-matching-service (new additive endpoint) |
| Accounts, roles, sessions | identity-service (unchanged) |
| Email templates and delivery mechanics | `backend/shared/email` (spec 3), one new template added |

### Data ownership and the no-cross-service rules

- candidate-service stores nothing about ai-matching-service beyond the opaque
  `cv_version_id` strings it already owns as `cv_version.id`. No cross-service
  foreign key exists in either direction.
- ai-matching-service never reads candidate-service data. It is *given* the
  `cv_version_id`s to erase. It reads AI-usable notes only by calling the
  published contract, on request.
- candidate-service never imports ai-matching-service models, repositories or
  logic, and never touches its database. The only outbound call is the typed
  `AiMatchingClient` in `app/clients/ai_matching.py` (Requirements 15.2, 15.3).

### Cross-service contracts

**Consumed by candidate-service (new): ai-matching-service erasure.**

```
POST /erasure-requests
  body:     { "erasure_id": "<deletion_request uuid>",
              "record_id": "<candidate record uuid>",
              "cv_version_ids": ["<uuid>", ...] }
  200 OK:   { "erasure_id": "...", "erased_cv_version_ids": ["...", ...] }
  idempotent: a repeat with the same ids returns 200 and the same body.
```

`record_id` is carried now so artifacts that spec 10 will key by candidate
(embeddings, match results) can be erased through the same contract without a
second change. Until then ai-matching-service ignores it. ai-matching-service
erases, in one transaction, the `extracted_field`, `structured_extraction`,
`raw_extraction` and `parse_job` rows for each id (the parse job stores a
presigned file URL, so it is erased too) and records each id in
`erased_cv_version`. A later `POST /parse-jobs` for a recorded id is refused with
409, and the parse worker re-checks the tombstone in the same transaction in
which it writes artifacts and drops the job when the id is recorded. This closes
the race where a parse still running at erasure time writes results afterward.
A non-2xx answer, timeout or connection failure is `AiMatchingUnavailableError`.

**Published by candidate-service (new): AI_Notes_Contract.**

```
GET /internal/candidates/{record_id}/ai-notes
  header:   X-Internal-Credential: <INTERNAL_AI_NOTES_TOKEN>
  200 OK:   { "record_id": "...", "notes": [ { "note_id", "body", "created_at", "updated_at" } ] }
GET /internal/ai-notes/{note_id}
  200 OK:   { "note_id", "body", "created_at", "updated_at" }   |   404 for any id not in the AI-usable table
```

Not routed publicly (same rule as the existing `/internal/*` callback).
Human-only note ids return the same 404 as unknown ids (Requirement 6.6).

**Failure and error behavior across the boundary.**

| Failure | Behavior |
|---------|----------|
| ai-matching-service unavailable during erasure | `Completed_Pending_Downstream`; local erasure kept; retry repeats only the call (13.7, 13.8) |
| ai-matching-service unavailable for any other candidate-service request | No effect. The file never calls it (2.5) and notes never trigger a call (6.7) |
| identity-service unavailable | 503 `dependency_unavailable`, no record data returned (11.6) |
| Object storage `exists` fails while building the file | That version is marked `file_available: false`; the rest of the file is returned (2.7) |
| Object storage `delete` fails during erasure | Status stays `Erasing`, references kept, 502 `erasure_storage_failed` (13.10) |
| Audit entry cannot be written | Data withheld, 503 `audit_unavailable` (9.7) |

## Components and Interfaces

All paths below are service paths. The frontend reaches them through the
existing `/api/candidates` proxy segment (see `cvApi.ts`: `/candidates` +
`/candidates/me/cv`, and `adminApi.ts`: `/candidates/admin/...`).

### Thin routers

- **`app/api/candidate_file.py`** (admin, mounted under `/admin`): the file,
  notes, audit log and tombstone endpoints. Every handler depends on
  `require_role(Role.HL_ADMIN)`.
- **`app/api/deletion.py`**: Candidate self endpoints (mounted under
  `/candidates`) and admin deletion endpoints (under `/admin`).
- **`app/api/internal_ai_notes.py`** (mounted under `/internal`): the
  `AI_Notes_Contract`. Depends on `require_internal_caller`, never on a user role.
- **`app/api/candidates.py`** gains `GET /candidates/me/file`.

```python
admin_only = require_role(Role.HL_ADMIN)

@router.get("/candidates/{record_id}/file")             # audit: file
async def admin_file(record_id: UUID, session=Depends(admin_only), svc=Depends(get_candidate_file_service)) -> CandidateFileAdmin: ...

@router.get("/candidates/{record_id}/notes")            # audit: notes
async def list_notes(record_id: UUID, ...) -> list[AdminNoteOut]: ...
@router.post("/candidates/{record_id}/notes", status_code=201)
async def create_note(record_id: UUID, body: NoteCreateIn, ...) -> AdminNoteOut: ...
@router.put("/candidates/{record_id}/notes/{note_id}")
async def edit_note(record_id: UUID, note_id: UUID, body: NoteEditIn, ...) -> AdminNoteOut: ...
@router.delete("/candidates/{record_id}/notes/{note_id}", status_code=204)
async def delete_note(record_id: UUID, note_id: UUID, ...) -> Response: ...

@router.get("/candidates/{record_id}/audit-log")        # not audited (10.4)
async def audit_log(record_id: UUID, limit: int | None = None, cursor: str | None = None, ...) -> AuditLogPage: ...
@router.get("/candidates/{record_id}/erasure-tombstone")
async def tombstone(record_id: UUID, ...) -> ErasureTombstoneOut: ...

# deletion (Candidate): the target record is always derived from the session
@router.post("/candidates/me/deletion-request", status_code=201)
async def request_deletion(session=Depends(require_role(Role.CANDIDATE)), ...) -> DeletionRequestSelf: ...
@router.post("/candidates/me/deletion-request/cancel")
async def cancel_deletion(session=Depends(require_role(Role.CANDIDATE)), ...) -> DeletionRequestSelf: ...
@router.get("/candidates/me/file")
async def self_file(session=Depends(require_role(Role.CANDIDATE)), ...) -> CandidateFileSelf: ...

# deletion (HL_Admin)
@router.get("/deletion-requests")                       # ?status=Requested
async def list_deletions(status: DeletionStatus | None = None, ...) -> list[DeletionRequestAdmin]: ...
@router.post("/deletion-requests/{request_id}/fulfil")
async def fulfil(request_id: UUID, ...) -> DeletionRequestAdmin: ...
@router.post("/deletion-requests/{request_id}/retry")
async def retry(request_id: UUID, ...) -> DeletionRequestAdmin: ...
```

PUT, PATCH and DELETE on `/candidates/{record_id}/audit-log` are not registered,
so FastAPI answers 405 and no row changes (Requirement 9.9). No Candidate-facing
endpoint takes a record identifier: the self endpoints derive the target from
the session (3.2, 12.7), and every id-addressed endpoint is under `/admin` and
returns 403 to a Candidate before any lookup (3.5, 4.9).

### Authorization dependencies

- `get_current_session` and `require_role` are reused unchanged (401 before 403).
- **`require_internal_caller`** (new, `app/api/deps.py`): accepts the request iff
  `X-Internal-Credential` equals `Settings.internal_ai_notes_token`, compared
  with `hmac.compare_digest`. A disabled contract (token unset or empty) accepts
  nobody. Otherwise: a request that carries any `Authorization` bearer token is
  rejected **403** (a user session, of any Role, may never use the contract,
  Requirement 7.4); a request with neither is **401** (7.5). Resolution never
  calls identity-service.
- Every service method that is HL_Admin-only begins with the existing
  `_require_admin(session)` check, independent of the router (5.14, 11.1).

### CandidateFileService

- **Responsibility:** Compose the two file views. Holds no persistence of its
  own.
- **Location:** `app/services/candidate_file.py`.
- **Interface:**

```python
async def get_admin_file(self, *, session: Session, record_id: UUID) -> CandidateFileAdmin: ...
async def get_self_file(self, *, session: Session) -> CandidateFileSelf: ...
```

`get_admin_file`:

1. `_require_admin`. Open the transaction at `REPEATABLE READ` so every section
   comes from one snapshot (1.8). It asserts the session has not yet begun a
   transaction, so the isolation level cannot silently not apply.
2. Load the record through `CandidateService.load_record_admin` (the unaudited
   loader; 404 when missing or erased, 1.3, 1.6), the timeline through
   `TimelineService.list_for_record`, the CV view through `CvService.view_for_record`
   (new public wrapper over the existing `_view`; an empty view when no document
   exists), the notes through `AdminNoteService.list_unaudited`, and the open or
   latest deletion request. **No call is made to ai-matching-service** (2.5).
3. For each CV version, check `ObjectStore.exists(ref)`. An error or `False`
   becomes `file_available = False`; it never fails the response (2.7). The
   storage reference is never serialized (2.8).
4. Append exactly one `file` audit entry, commit, and return. If the append
   fails, raise `AuditUnavailable` and return nothing (9.7).

`get_self_file` derives the record from `session.account_identifier` alone (3.2),
404 when the account has no live record (3.3), builds the response only from
`*Self` schemas, filters the timeline through `CANDIDATE_VISIBLE_EVENT_TYPES`,
and appends no audit entry (9.5).

The loaders named `load_*` and `view_for_record` are the unaudited internals.
The existing public methods that return data to an HL_Admin become thin wrappers
that call the loader and then `FileViewAuditService.record(...)`. That is how the
file produces one `file` entry instead of four (9.1) while the existing
endpoints each still produce theirs (9.11).

### AdminNoteService

- **Responsibility:** Create, list, edit and delete notes in both tiers. Admin
  only. Every mutation runs in one transaction with its timeline entry.
- **Location:** `app/services/admin_notes.py`. This is the only module that
  imports `HumanOnlyNote`, besides erasure and the migration.
- **Interface:**

```python
async def create(self, *, session, record_id: UUID, tier: NoteTier, body: str) -> AdminNote: ...
async def list_for_record(self, *, session, record_id: UUID) -> list[AdminNote]: ...      # audited: notes
async def list_unaudited(self, *, record_id: UUID) -> list[AdminNote]: ...                # file composition
async def edit(self, *, session, record_id: UUID, note_id: UUID, body: str, tier: NoteTier | None) -> AdminNote: ...
async def delete(self, *, session, record_id: UUID, note_id: UUID) -> None: ...
```

- `create` validates the tier (required, one of two values) and the body
  (trimmed, 1 to 5000 characters) and reports the offending `field` (5.1 to 5.4);
  locks the record row (404 when missing or erased, 5.5); inserts the note into
  the table for its tier; appends `note_created` with
  `detail = {note_id, note_tier}`; commits. If the timeline append fails the
  whole transaction rolls back (8.1, 8.5).
- `list_for_record` returns both tiers merged and ordered by
  `(created_at, note_seq)`, where `note_seq` is drawn from one shared Postgres
  sequence so ties break by true creation order across the two tables (5.6).
- `edit` locates the note by id in the two tables, requires it to belong to
  `record_id` (else 404), requires `note.author_identifier == session.account_identifier`
  (else 403, 5.10), rejects a `tier` that differs from the stored tier with a
  `tier` validation error (5.8), replaces the body, sets `updated_at`, appends
  `note_edited`. The tier is never written by `edit` (5.7).
- `delete` has the same author rule, deletes the row, appends `note_deleted`.
  Because the AI contract reads the table on request and nothing is copied or
  pushed, deleting the row removes the body from every store (5.11, 7.7, 7.9).
- No method here, and no method anywhere, calls an outbound client (6.7).

### AiNotesService

- **Responsibility:** Serve the `AI_Notes_Contract`.
- **Location:** `app/services/ai_notes.py`. Imports `AiUsableNote` only.
- **Interface:**

```python
async def list_for_record(self, *, record_id: UUID) -> list[AiNote]: ...
async def get(self, *, note_id: UUID) -> AiNote: ...      # NotFound for anything not in the AI table
```

Returns an empty list for an erased or unknown record (7.8). The response schema
(`app/schemas/ai_notes.py`) has exactly `note_id`, `body`, `created_at`,
`updated_at` (7.1, 7.6) and is a separate type from `CandidateFileAdmin` (7.3).

### FileViewAuditService

- **Responsibility:** Append and read `File_View_Audit_Log` entries.
- **Location:** `app/services/file_audit.py`.
- **Interface:**

```python
async def record(self, *, admin_id: str, record_id: UUID, view_type: ViewType,
                 cv_version_id: UUID | None = None) -> None: ...        # flush only; caller commits
async def record_many(self, *, admin_id: str, record_ids: Sequence[UUID], view_type: ViewType) -> None: ...
async def page(self, *, session: Session, record_id: UUID, limit: int | None, cursor: str | None) -> AuditPage: ...
async def scrub_cv_references(self, *, record_id: UUID) -> None: ...      # erasure only (D6)
```

- `record` is called only after authorization and existence checks and only on
  the success path, so a rejected request writes nothing (9.4). It stores no
  profile field and no note body: the table has no column that could (9.6).
- Any exception from `record` or the following commit is converted to
  `AuditUnavailable` (503) after rollback, which is what withholds the data (9.7).
- `page` orders by `(viewed_at DESC, seq DESC)` and pages with a keyset cursor
  that encodes the last `(viewed_at, seq)` of the page. It returns at most
  `limit` entries where `limit` is clamped to `1..100` (10.2), an empty page when
  there are none (10.3), and writes no audit entry (10.4). It works for an erased
  record: existence means "a record or a tombstone exists" (10.6, 14.7).
- The model rejects ORM updates and deletes (same listener pattern as the
  timeline), and no mutating route exists (9.8, 9.9).

### DeletionService

- **Responsibility:** Candidate request and cancel; admin listing.
- **Location:** `app/services/deletion.py`.
- **Interface:**

```python
DELETION_TRANSITIONS: frozenset[tuple[DeletionStatus, DeletionStatus]]   # data, like the lifecycle table

async def request(self, *, session: Session) -> DeletionRequest: ...
async def cancel(self, *, session: Session) -> DeletionRequest: ...
async def list(self, *, session: Session, status: DeletionStatus | None) -> list[DeletionRequest]: ...
```

`request` (Candidate only, record derived from the session) locks the record,
inserts a `Requested` row, and appends `deletion_requested`, atomically. The
partial unique index on open requests makes a concurrent duplicate fail as a
409 `deletion_already_open` instead of creating two rows (12.1, 12.2). It accepts
any lifecycle state and does not touch it (12.10, 12.11). `cancel` locks the
request row and moves `Requested` to `Cancelled` with `deletion_cancelled`; any
other status is a 409 `deletion_not_cancellable` that names the current status
(12.4, 12.5). Fulfil and cancel lock the same row, so they cannot both win.

### ErasureService

- **Responsibility:** Fulfil and retry erasure as a resumable pipeline.
- **Location:** `app/services/erasure.py`.
- **Interface:**

```python
async def fulfil(self, *, session: Session, request_id: UUID) -> DeletionRequest: ...   # Requested only
async def retry(self, *, session: Session, request_id: UUID) -> DeletionRequest: ...    # Erasing | Completed_Pending_Downstream | Completed
```

The pipeline (diagram in Sequence / Data Flow). Each numbered step is
idempotent, and the long ones (storage, HTTP) run outside any row lock:

1. **Start (one transaction).** Lock the request; require `Requested` (else 409
   naming the status, 13.2); lock the record. Capture the contact email, the
   locale (best effort through the existing recipient resolver, default `en`) and
   the list of `cv_version.id` strings onto the request row; set status
   `Erasing`, `fulfilled_by`, append `deletion_erasing`; commit.
2. **Files.** For each `cv_version.storage_ref` still in the database call
   `ObjectStore.delete(ref)`. A missing object is success. On any failure leave
   status `Erasing`, set `last_error_code`, keep every reference (they are still
   in `cv_version`), and raise 502 `erasure_storage_failed` (13.10).
3. **Local erasure (one transaction, 13.15).** Lock the record, then:
   delete `confirmed_cv_facts`, set `cv_document.current_version_id` to null,
   delete `cv_version` and `cv_document`, delete both note tables' rows for the
   record, delete the record's one-on-one-scheduling rows (`meeting_reminder`,
   `meeting_outcome` with its write-up, `meeting_reschedule_request`, `meeting`,
   `scheduling_slot`, `scheduling_request`), scrub the timeline (null `detail` on non-deletion events, replace the
   candidate's own `actor_id` with `erased`), scrub audit `cv_version_id`, copy
   `account_identifier` and `declined_at` into `declined_erasure_retention` when
   the state is `Declined`, then overwrite the record into a shell and set
   `erased_at`. A fault anywhere rolls the whole transaction back. Already-erased
   records are skipped, so a repeat is a no-op (13.9).
4. **Downstream.** `AiMatchingClient.erase_artifacts(...)` with the captured ids.
   Success moves to step 5a, failure to 5b.
5. **Finish (one transaction each, row-locked, skipped if already `Completed`).**
   - **5a, success:** status `Completed`, set `completed_at`, insert the
     `erasure_tombstone`, clear `downstream_cv_version_ids` and the held email,
     append `deletion_completed`; commit; then send the notification from the
     in-memory email, catching every error (13.6, 13.13, 13.14).
   - **5b, failure:** status `Completed_Pending_Downstream`, keep the ids, append
     `deletion_completed_pending_downstream`; local erasure is not reverted
     (13.7).

`retry` re-enters at the first step that is not yet done: from `Erasing` it
repeats steps 2 to 4; from `Completed_Pending_Downstream` it repeats **only**
step 4 (13.8); from `Completed` it returns the current state (13.9).

### Timeline visibility

- **Location:** `app/services/timeline_visibility.py`.

```python
CANDIDATE_VISIBLE_EVENT_TYPES: frozenset[TimelineEventType] = frozenset({
    REGISTERED, REREGISTERED, MOVED_TO_REVIEW, SCHEDULED_ONE_ON_ONE, APPROVED,
    DECLINED, PLACED, CV_UPLOADED, CV_REUPLOADED, CV_PARSING, CV_PARSED,
    CV_PARSE_FAILED, CV_CONFIRMED, DELETION_REQUESTED, DELETION_CANCELLED,
    # one-on-one-scheduling 12.10: scheduling entries are returned to the Candidate
    SLOT_PROPOSED, PROPOSAL_WITHDRAWN, SLOT_ACCEPTED, COUNTER_PROPOSED,
    COUNTER_ACCEPTED, COUNTER_REJECTED, RESCHEDULE_REQUESTED, MEETING_RESCHEDULED,
    MEETING_CANCELLED, MEETING_OUTCOME_RECORDED,
})
def candidate_visible(entries: Iterable[CandidateTimelineEntry]) -> list[CandidateTimelineEntry]: ...
```

Anything not listed is withheld, including `note_*`, `deletion_erasing`,
`deletion_completed` and `deletion_completed_pending_downstream` (4.5) and any
event type added later (4.6). `CandidateService.get_timeline` applies it for
non-admin callers, so the existing spec 2 endpoint obeys the rule too (4.4).

### Existing components extended

| Component | Change |
|-----------|--------|
| `ObjectStore` protocol and `LocalObjectStore` | add `delete(ref)` (idempotent) and `exists(ref)` |
| `AiMatchingClient` | add `erase_artifacts(ErasureRequest) -> ErasureAck` |
| `Notifier` | add `notify_erasure_completed(contact_email, locale, deletion_request_id)`; the logging implementation logs no address |
| `CandidateService` | `_current_record`, `get_visible_record`, `visible_records`, `list_review_queue` filter `erased_at IS NULL`; `register` consults `declined_erasure_retention`; admin reads become audited wrappers over unaudited loaders; `get_timeline` filters for non-admins |
| `CvService` | `_own_record` and the admin lookups filter erased records; `read_document_admin` and the admin branch of `file_access` become audited; add `view_for_record` |
| `TimelineService` | add `scrub_for_erasure` (Core UPDATE, the single sanctioned exception to append-only) |
| `TimelineEntryAdmin` | add `detail` (note id and tier, deletion status; never a body) |
| `ErrorBody` | add `deletion_status` for conflicts that name it |
| `backend/shared/email/templates.py` | register `candidate_erasure_completed` with EN, AR and HE text containing no personal data |

### Role-restricted schemas

- **Location:** `app/schemas/candidate_file.py`, `admin_note.py`, `ai_notes.py`,
  `file_audit.py`, `deletion.py`, `visibility.py`.

```python
class CandidateFileAdmin(BaseModel):
    record: CandidateRecordAdmin                 # profile, lifecycle_state, decline_message
    cv: CandidateFileCvAdmin                     # versions (+file_available), current_facts, current_facts_version_id
    notes: list[AdminNoteOut]                    # both tiers, tier labelled
    timeline: list[TimelineEntryAdmin]
    deletion_request: DeletionRequestAdmin | None

class CandidateFileSelf(BaseModel):
    profile: CandidateRecordSelf                 # lifecycle_state and decline_message live here
    cv: CvDocumentSelf | None                    # own versions, Parse_Status, own Confirmed_CV_Facts
    timeline: list[TimelineEntrySelf]            # allow-listed entries only
    deletion_request: DeletionRequestSelf | None # status + requested_at; no admin identifier
```

`visibility.py` holds `ADMIN_INTERNAL_FIELD_NAMES` (`notes`, `note`, `tier`,
`author_identifier`, `audit`, `write_up`, `one_on_one_write_up`, `assessment`,
`rationale`, `account_identifier`, `detail`, `storage_ref`, and so on). Spec 5
must add the name of its write-up field. A test walks
`CandidateFileSelf.model_json_schema()` recursively and fails on any match.

## Data Models

All tables live in candidate-service's own schema. One additive, hand-reviewed
Alembic revision (`0006_candidate_file_tables`) adds them; it does not alter any
existing column. Timestamps are timezone-aware UTC. There are no foreign keys to
other services.

```python
# app/models/enums.py  (ADDED)
class TimelineEventType(StrEnum):               # new members
    NOTE_CREATED = "note_created"
    NOTE_EDITED = "note_edited"
    NOTE_DELETED = "note_deleted"
    DELETION_REQUESTED = "deletion_requested"
    DELETION_CANCELLED = "deletion_cancelled"
    DELETION_ERASING = "deletion_erasing"
    DELETION_COMPLETED = "deletion_completed"
    DELETION_COMPLETED_PENDING_DOWNSTREAM = "deletion_completed_pending_downstream"
# The Postgres enum candidate_timeline_event_type is extended with
# ALTER TYPE ... ADD VALUE inside op.get_context().autocommit_block().

class NoteTier(StrEnum):      AI_USABLE = "AI_Usable"; HUMAN_ONLY = "Human_Only"
class ViewType(StrEnum):      FILE = "file"; TIMELINE = "timeline"; NOTES = "notes"; CV = "cv"; CV_ORIGINAL_FILE = "cv_original_file"
class DeletionStatus(StrEnum):
    REQUESTED = "Requested"; ERASING = "Erasing"; COMPLETED = "Completed"
    COMPLETED_PENDING_DOWNSTREAM = "Completed_Pending_Downstream"; CANCELLED = "Cancelled"

# app/models/candidate_record.py  (ADDED column)
erased_at: Mapped[datetime | None]      # non-null marks the inert shell (13.16)
```

```python
# Two tables, two classes, two modules. Same columns by design, never a shared base table.
# app/models/ai_usable_note.py
class AiUsableNote(Base):
    __tablename__ = "admin_note_ai_usable"
    id: Mapped[UUID]                    # PK
    note_seq: Mapped[int]               # nextval('admin_note_seq'), shared sequence, tie-break (5.6)
    record_id: Mapped[UUID]             # FK candidate_record.id (same service)
    author_identifier: Mapped[str]      # String(64)
    body: Mapped[str]                   # Text, trimmed 1..5000 enforced in service
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]

# app/models/human_only_note.py          imported by services/admin_notes.py and services/erasure.py only
class HumanOnlyNote(Base):
    __tablename__ = "admin_note_human_only"
    # identical columns to AiUsableNote
```

The tier of a note is therefore *which table it is in*; it cannot be edited
because no code moves a row between tables (5.7). The `admin_note_seq` sequence
is a bare Postgres sequence and holds no data.

```python
# app/models/file_view_audit.py  (append-only; ORM before_update/before_delete raise)
class FileViewAuditEntry(Base):
    __tablename__ = "file_view_audit_entry"
    id: Mapped[UUID]
    seq: Mapped[int]                    # BigInteger Identity(); global append order, tie-break (10.1)
    admin_identifier: Mapped[str]
    record_id: Mapped[UUID]             # plain UUID, NO foreign key: entries outlive the record's data (14.4)
    view_type: Mapped[ViewType]
    cv_version_id: Mapped[UUID | None]  # set for cv_original_file (9.3); nulled by erasure (D6)
    viewed_at: Mapped[datetime]
    # Index: (record_id, viewed_at DESC, seq DESC)

# app/models/deletion_request.py
class DeletionRequest(Base):
    __tablename__ = "deletion_request"
    id: Mapped[UUID]
    record_id: Mapped[UUID]             # FK candidate_record.id (the shell is kept)
    status: Mapped[DeletionStatus]
    requested_at: Mapped[datetime]
    updated_at: Mapped[datetime]
    fulfilled_by: Mapped[str | None]    # HL_Admin identifier
    completed_at: Mapped[datetime | None]
    downstream_cv_version_ids: Mapped[list[str] | None]   # opaque ids; cleared on Completed; retry input (13.7)
    pending_notification_email: Mapped[str | None]        # cleared in the Completed commit (13.13, D7)
    pending_notification_locale: Mapped[str | None]
    last_error_code: Mapped[str | None]                   # a code only, never personal data
    # Partial unique index: UNIQUE (record_id) WHERE status IN
    #   ('Requested','Erasing','Completed_Pending_Downstream')  -> one open request (12.2)

# app/models/erasure_tombstone.py          exactly the four fields of 14.1
class ErasureTombstone(Base):
    __tablename__ = "erasure_tombstone"
    record_id: Mapped[UUID]             # PK, no FK
    erased_at: Mapped[datetime]
    fulfilled_by: Mapped[str]
    deletion_request_id: Mapped[UUID]

# app/models/declined_retention.py         14.2: only these two fields plus the key
class DeclinedErasureRetention(Base):
    __tablename__ = "declined_erasure_retention"
    record_id: Mapped[UUID]             # PK, no FK
    account_identifier: Mapped[str]     # indexed
    declined_at: Mapped[datetime]
```

### Erased shell

Local erasure overwrites the row in place: `full_name`, `contact_email`,
`phone_number`, `location` become `''`; `years_experience` becomes `0`; the
optional profile columns, `decline_message` and `declined_at` become `NULL`;
`account_identifier` becomes `erased:<record_id>`; `is_current` becomes `false`;
`erased_at` is set. The `''` and `0` placeholders exist only because those
columns are NOT NULL; every query filters on `erased_at IS NULL`, so no response
can contain them. `lifecycle_state` is kept (D3).

### Deletion status transitions (data, enforced by `DELETION_TRANSITIONS`)

```mermaid
stateDiagram-v2
    [*] --> Requested : Candidate request
    Requested --> Cancelled : Candidate cancel
    Requested --> Erasing : HL_Admin fulfil
    Erasing --> Erasing : storage failure, retry
    Erasing --> Completed : AI erasure confirmed
    Erasing --> Completed_Pending_Downstream : AI erasure failed
    Completed_Pending_Downstream --> Completed : retry succeeds
    Completed --> [*]
    Cancelled --> [*]
```

A new request may be created once the previous one is `Cancelled` or
`Completed`; only `Requested`, `Erasing` and `Completed_Pending_Downstream` count
as open (12.2).

### ai-matching-service (additive, its own revision `0003`)

```python
# app/models/erased_cv_version.py
class ErasedCvVersion(Base):
    __tablename__ = "erased_cv_version"
    cv_version_id: Mapped[str]          # PK; opaque id from candidate-service
    erased_at: Mapped[datetime]
```

### New configuration keys (documented in `.env.example`, Requirement 15.7)

| Key | Service | Purpose | Local default |
|-----|---------|---------|---------------|
| `INTERNAL_AI_NOTES_TOKEN` | candidate-service | credential an internal caller presents on the `AI_Notes_Contract`; absent or empty disables the contract | placeholder `local-dev-ai-notes-token` in `.env.example`, no code default |
| `AUDIT_LOG_PAGE_SIZE` | candidate-service | default audit page size; raw text; absent, non-numeric or out of range resolves to the nearest of `1..100`, and to `50` when unparseable | `50` |

No other key is needed: the erasure call reuses `AI_MATCHING_SERVICE_BASE_URL`
and `AI_MATCHING_CLIENT_TIMEOUT_SECONDS` (at most 30), and storage reuses
`OBJECT_STORE_*`. ai-matching-service gains no key. No AWS key exists.

## Sequence / Data Flow

### Admin opens a candidate file

```mermaid
sequenceDiagram
    participant FE as Frontend (HL_Admin)
    participant API as Router (require_role HL_Admin)
    participant F as CandidateFileService
    participant DB as candidate DB (REPEATABLE READ)
    participant S as ObjectStore
    participant A as FileViewAuditService

    FE->>API: GET /admin/candidates/{id}/file
    API->>F: get_admin_file(session, id)
    F->>F: _require_admin
    F->>DB: record, timeline, CV view, notes, deletion (one snapshot)
    alt record missing or erased
        F-->>API: 404, nothing audited
    else found
        F->>S: exists(ref) per version (errors => file_available=false)
        F->>A: record(file) in the same transaction
        alt audit write fails
            A-->>F: error
            F-->>API: 503 audit_unavailable, data withheld
        else
            F->>DB: COMMIT
            F-->>API: CandidateFileAdmin
            API-->>FE: 200
        end
    end
```

### Fulfilling a deletion request

```mermaid
sequenceDiagram
    participant FE as Frontend (HL_Admin)
    participant E as ErasureService
    participant DB as candidate DB
    participant S as ObjectStore
    participant AI as ai-matching-service
    participant N as Notifier

    FE->>E: POST /admin/deletion-requests/{id}/fulfil
    E->>DB: TX1 lock; Requested -> Erasing; capture ids + email; timeline entry
    E->>S: delete each Original_File (missing = ok)
    alt storage fails
        E-->>FE: 502 erasure_storage_failed (status stays Erasing, refs kept)
    else
        E->>DB: TX2 atomic local erasure (facts, versions, notes, scrub, retention, shell)
        E->>AI: POST /erasure-requests {erasure_id, record_id, cv_version_ids}
        alt AI confirms
            E->>DB: TX3 Completed + tombstone + clear email/ids + timeline entry
            E->>N: notify_erasure_completed (best effort, errors swallowed)
            E-->>FE: 200 status Completed
        else AI unavailable
            E->>DB: TX3 Completed_Pending_Downstream + timeline entry (local erasure kept)
            E-->>FE: 200 status Completed_Pending_Downstream
        end
    end
```

### AI-notes contract call

```mermaid
sequenceDiagram
    participant C as internal caller (e.g. ai-matching-service)
    participant D as require_internal_caller
    participant I as AiNotesService
    participant DB as admin_note_ai_usable
    C->>D: GET /internal/candidates/{id}/ai-notes + X-Internal-Credential
    alt valid credential
        D->>I: list_for_record(id)
        I->>DB: SELECT from the AI-usable table only
        I-->>C: 200 notes (id, body, timestamps)
    else bearer user token present
        D-->>C: 403
    else nothing valid
        D-->>C: 401
    end
```

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all
valid executions of a system, essentially a formal statement about what the
system should do. Properties serve as the bridge between human-readable
specifications and machine-verifiable correctness guarantees.*

**Applicability.** Property-based testing fits this feature: the logic has large
input spaces (note bodies in three scripts, timelines, histories, fault
schedules, request sequences) and clear universal statements (visibility,
isolation, ordering, idempotence, atomicity, retention). Criteria that describe
UI look and feel (Requirements 16 and 17), structure (15.1, 15.2, 15.3, 15.4,
15.6, 15.9), two-service wiring (1.8, 11.5, 15.8) and one-shot checks (3.2, 12.7,
9.9) are covered by example, smoke or integration tests in the Testing Strategy.

**Property reflection.** The prework produced many overlapping candidates. They
were merged where one statement implied another: 1.1, 1.2 and 2.1 became one
completeness property; 2.2 to 2.4 became one CV property; 4.2, 4.7, 4.8 and 4.9
became one note-body property; 6.1, 6.2, 6.7, 6.8 and 6.9 became one outbound
isolation property while 6.3, 6.4 and 6.6 stayed separate because they observe
different channels (SQL, sinks, ids); 9.1 to 9.6, 9.10 and 9.11 became one
model-based audit property; 12.1 to 12.5, 12.10, 12.11 and 8.3 became one state
machine property; 13.4, 13.11, 13.16, 14.5 and 1.6 became one erasure sweep; and
the authorization criteria across Requirements 1, 5, 10, 11, 12 and 13 became
one matrix property.

### Property 1: The admin file is complete and independent of the record's owner

*For any* existing, non-erased `Candidate_Record` with any owner, profile,
lifecycle state, CV history, notes and timeline, `get_admin_file` called with an
`HL_Admin` session returns the profile, the lifecycle state, the decline message
exactly when one is stored, every note of both tiers, the full timeline, and
every `CV_Version` with its metadata, `Parse_Status` and a flag that is true for
exactly one version when any exists.

**Validates: Requirements 1.1, 1.2, 2.1**

### Property 2: Timeline and notes are ordered chronologically with a stable tie-break

*For any* set of timeline entries or admin notes, including entries with equal
timestamps, the order returned by the file and by the notes listing equals the
sort by `(timestamp, append or creation order)` ascending.

**Validates: Requirements 1.7, 5.6**

### Property 3: The CV section shows confirmed facts only and never calls the AI service

*For any* CV version history, the file's `current_facts` equals the rule
`current_confirmed_facts` over that history, each version carries `confirmed_facts`
exactly when its `Parse_Status` is `Confirmed`, a history with no `Confirmed`
version yields an empty facts section with no extraction content, and building
the file makes zero calls on the `AiMatchingClient`.

**Validates: Requirements 2.2, 2.3, 2.4, 2.5**

### Property 4: Missing original files degrade gracefully and no internal address is exposed

*For any* subset of CV versions whose stored file is missing or whose existence
check errors, the file is still returned in full, exactly those versions have
`file_available = false`, and the serialized response contains no storage
reference and no configured service base URL.

**Validates: Requirements 2.7, 2.8**

### Property 5: Admin-only operations require the HL_Admin role at the router and in the service

*For any* admin-only operation (file, notes create/list/edit/delete, audit log,
tombstone, deletion list, fulfil, retry) and *for any* session, the operation
succeeds only for an `HL_Admin` session; a `Candidate`, `Referrer` or
unrecognized role gets forbidden through the router, no session gets
unauthenticated, and calling the service method directly with a non-`HL_Admin`
session also refuses and leaves state and data unchanged and unreturned.

**Validates: Requirements 1.4, 1.5, 5.12, 5.13, 5.14, 10.5, 11.1, 11.3, 11.4, 12.9, 13.3**

### Property 6: The self-view is derived from the session and scoped to the caller's own record

*For any* two Candidates with distinct records, each Candidate's `get_self_file`
returns exactly its own record's profile, own CV versions with `Parse_Status`,
own confirmed facts and allow-listed timeline, and never any field of the other;
a Candidate without a record gets not-found; every Candidate-facing operation
returns only the session's own data; any endpoint addressed by record identifier
returns forbidden to a Candidate, including the Candidate's own identifier; the
self endpoint rejects non-Candidate and unauthenticated callers.

**Validates: Requirements 3.1, 3.3, 3.4, 3.5, 3.6, 11.2**

### Property 7: Self-view shows the decline message and the open deletion status exactly when they apply

*For any* record state and deletion history, the decline message appears in the
self-view exactly when the lifecycle state is `Declined`, and the deletion status
appears exactly when a request is in `Requested`, `Erasing` or
`Completed_Pending_Downstream`.

**Validates: Requirements 3.7, 3.8**

### Property 8: Candidate response schemas cannot carry admin-internal fields

*For any* field path in the JSON schema of `CandidateFileSelf` and every schema
nested in it (including `TimelineEntrySelf` and `DeletionRequestSelf`), the field
name is not in `ADMIN_INTERNAL_FIELD_NAMES`, and `CandidateFileSelf` is not
related to `CandidateFileAdmin` by inheritance.

**Validates: Requirements 4.1, 4.3, 10.7**

### Property 9: A note body never appears in any Candidate response

*For any* note body text (arbitrary Unicode including English, Arabic and Hebrew),
tier, and *any* Candidate-reachable endpoint called by a Candidate session,
including endpoints that fail with errors, the response body and headers contain
neither the body text nor a note tier, author identifier or note count, and a
request by a Candidate for any note identifier, existing or not, receives the
same forbidden response.

**Validates: Requirements 4.2, 4.7, 4.8, 4.9**

### Property 10: The Candidate timeline is a default-deny allow-list

*For any* timeline and *any* event type, including event types not in the
enumeration at all, a Candidate sees an entry exactly when its type is in
`CANDIDATE_VISIBLE_EVENT_TYPES`; `note_*`, `deletion_erasing`, `deletion_completed`
and `deletion_completed_pending_downstream` are never visible, and
`deletion_requested` and `deletion_cancelled` are.

**Validates: Requirements 4.4, 4.5, 4.6**

### Property 11: Note creation validates the tier and the trimmed body and persists exactly what was given

*For any* tier value and body string (including whitespace-padded and multi-script
text), creation is accepted exactly when the tier is `AI_Usable` or `Human_Only`
and the trimmed body has length 1 to 5000, and then persists the note with its
tier, trimmed body, author and creation time in the table for its tier; otherwise
it is rejected with an error naming `tier` or `body` and nothing is persisted; an
unknown record is not-found.

**Validates: Requirements 5.1, 5.2, 5.3, 5.4, 5.5**

### Property 12: Edits replace the body only, never the tier, and only for the author

*For any* note and *any* edit request, the body is replaced and `updated_at`
advanced exactly when the editor is the author and the body is valid; a request
whose tier differs from the stored tier is rejected with a `tier` validation
error; a non-author edit or delete is forbidden; in every rejected case the note
is unchanged, and in every case the stored tier equals the tier at creation.

**Validates: Requirements 5.7, 5.8, 5.9, 5.10**

### Property 13: Deleting a note removes its body from every readable store

*For any* note that its author deletes, afterwards the body text is absent from
the admin notes listing, the file, both note tables, and the `AI_Notes_Contract`
responses.

**Validates: Requirements 5.11, 7.7**

### Property 14: Every note mutation is atomic with exactly one body-free timeline entry

*For any* create, edit or delete, success persists the note change and exactly one
timeline entry carrying the event type, the note tier, the note identifier, the
acting `HL_Admin` and the time, and the entry contains no part of the body; if
the timeline append is made to fail, neither the note change nor an entry is
persisted and the action is rejected.

**Validates: Requirements 8.1, 8.2, 8.5**

### Property 15: Human-only bodies never reach an outbound client or an internal endpoint

*For any* `Human_Only` note with a unique marker body and *any* sequence of
operations (create, edit, delete, file views, deletion and erasure), no request
captured on any `candidate-service` outbound client (URL, headers and body) and
no response of any endpoint in the internal-route set (enumerated from the route
table) contains the marker, and the `AiMatchingClient` records zero calls caused
by a `Human_Only` create, edit or delete.

**Validates: Requirements 6.1, 6.2, 6.7, 6.8, 6.9, 7.9**

### Property 16: Human-only bodies never reach a log, metric, timeline, audit entry, notification or error

*For any* `Human_Only` note with a unique marker body and *any* sequence of
operations including failing ones, the marker is absent from every captured log
record, every timeline entry (including `detail`), every audit entry, every
notification payload and every error response.

**Validates: Requirements 6.4**

### Property 17: The AI-notes contract exposes exactly the AI-usable notes and nothing else

*For any* mix of `AI_Usable` and `Human_Only` notes on a record, the contract
returns exactly the `AI_Usable` notes, each with only `note_id`, `body`,
`created_at` and `updated_at`; the SQL executed while serving the contract never
references the human-only table; a lookup by the identifier of a `Human_Only`
note is indistinguishable from a lookup of an unknown identifier; and an erased or
unknown record returns an empty set.

**Validates: Requirements 6.3, 6.6, 7.1, 7.2, 7.6, 7.8**

### Property 18: The AI-notes contract accepts only an authenticated internal caller

*For any* combination of an `X-Internal-Credential` value (valid, wrong, absent)
and an `Authorization` bearer token (absent, or a session of any Role), the call
succeeds exactly when the credential is valid; otherwise it is 403 when a bearer
token is present and 401 when not; with the token setting unset or empty, every
call is rejected.

**Validates: Requirements 7.4, 7.5**

### Property 19: The audit log records exactly the expected views

*For any* sequence of requests of mixed kinds, roles and outcomes against the
admin endpoints (file, timeline, notes, cv, original file, and the existing spec 2
and spec 4 read endpoints), the audit log gains exactly one entry of the matching
`View_Type` per successful `HL_Admin` view (two for the same file viewed twice,
one per record listed by the review queue, one carrying the `CV_Version`
identifier per original-file grant) and none for rejected requests, Candidate
self-views, audit-log reads or timeline views; entries contain only the admin
identifier, record identifier, view type, version identifier and time; and
viewing never appends a timeline entry.

**Validates: Requirements 8.6, 9.1, 9.2, 9.3, 9.4, 9.5, 9.6, 9.10, 9.11, 10.4**

### Property 20: If the audit entry cannot be written, no data is returned

*For any* audited read endpoint and any fault injected into the audit append or
its commit, the response is `audit_unavailable` (503) and contains no
`Candidate_Record` data.

**Validates: Requirements 9.7**

### Property 21: The audit log pages are complete, ordered and bounded

*For any* audit log with any number of entries (including equal timestamps) and
any page size, following cursors to the end returns every entry exactly once in
newest-first order with a stable tie-break by append order, no page exceeds 100
entries, an empty log returns an empty set, and each entry exposes the viewing
admin, the view type and the time.

**Validates: Requirements 10.1, 10.2, 10.3, 10.8**

### Property 22: The configured page size always resolves into 1 to 100

*For any* raw `AUDIT_LOG_PAGE_SIZE` text, and any requested `limit`, the resolved
page size is an integer from 1 to 100.

**Validates: Requirements 10.2**

### Property 23: Deletion requests follow the status table, one timeline entry per change

*For any* sequence of candidate and admin actions (request, cancel, fulfil, retry)
from any lifecycle state, a request is created in `Requested` exactly when no open
request exists and leaves the lifecycle state unchanged; a second request while one
is open is a conflict and creates no second row; cancel is accepted only from
`Requested`; fulfil only from `Requested`; every rejected action names the current
status and changes nothing; every accepted status change appends exactly one
timeline entry with the new status, the actor and the time and no erased personal
data, atomically with the change; and no other role can request, cancel or list.

**Validates: Requirements 8.3, 12.1, 12.2, 12.3, 12.4, 12.5, 12.6, 12.10, 12.11, 13.2, 13.12**

### Property 24: The admin deletion list is the filtered set

*For any* set of deletion requests and any status filter, the admin list equals
the requests with that status, or all of them when no filter is supplied, each with
status, record identifier and timestamps.

**Validates: Requirements 12.8**

### Property 25: Erasure removes all personal data and makes the record invisible everywhere

*For any* candidate file seeded with unique markers in every personal field (profile,
decline message, CV file bytes and names, confirmed facts, notes of both tiers,
timeline detail, candidate-authored actor identifiers), once the request is
`Completed` no marker appears in any candidate-service table, in the object store,
or in the response of any endpoint (admin, Candidate, internal), the file and
timeline requests for the record are not-found, the AI-notes contract returns an
empty set, and the account is treated as having no record without anything being
restored.

**Validates: Requirements 1.6, 13.4, 13.11, 13.16, 14.5**

### Property 26: Erasure is atomic locally, idempotent and resumable under faults

*For any* schedule of faults (storage delete failing, a database fault inside the
local transaction, ai-matching-service failing or timing out) followed by retries,
the final state equals that of a fault-free run; a fault inside the local
transaction leaves all local data intact; a storage failure leaves status `Erasing`
with every reference retained and an error result; an ai-matching-service failure
leaves `Completed_Pending_Downstream` with local erasure not reverted and the ids
retained; a retry from that status issues only the ai-matching-service request;
repeating any step, fulfil or retry produces the same final state with no error for
data already erased; and the erasure request carries the identifiers of every
`CV_Version` the record had.

**Validates: Requirements 13.1, 13.5, 13.6, 13.7, 13.8, 13.9, 13.10, 13.15**

### Property 27: What survives erasure is minimal and hidden from Candidates

*For any* erased record, the tombstone has exactly the record identifier, the
completion time, the fulfilling admin and the request identifier; for a record that
was `Declined` exactly the `Account_Identifier` and decline time are retained until
the cooling period elapses and are deleted afterwards, and for any other state
nothing of the account is retained; audit entries survive with only the viewing
admin, record identifier, view type and time; an admin reading the tombstone and
audit log gets no erased personal data; a Candidate can read neither.

**Validates: Requirements 14.1, 14.2, 14.4, 14.6, 14.7**

### Property 28: The cooling period still applies after erasure

*For any* erased record that was `Declined`, a registration by its
`Account_Identifier` at any time before the decline time plus the cooling period is
rejected with the earliest permitted time and creates nothing, and at or after it
registration proceeds; for an erased record in any other state, registration
proceeds immediately.

**Validates: Requirements 14.3**

### Property 29: The completion notice is best effort and leaves no address behind

*For any* outcome of the notifier (success, failure, exception), the request ends
`Completed`, the notice, when sent, goes to the contact email captured before
erasure, and no `deletion_request` row retains an email address once `Completed`
has been committed.

**Validates: Requirements 13.13, 13.14**

### Property 30: Identity failures expose no data

*For any* endpoint in this feature, if identity-service times out, errors or is
unreachable, the response is `dependency_unavailable` (503), no `Candidate_Record`
data is returned and no state changes.

**Validates: Requirements 11.6**

## Error Handling

All errors use the existing envelope
`{ "error": { "code", "message", "field?", ... } }`. `ErrorBody` gains an optional
`deletion_status`. 401 means not authenticated, 403 authenticated but not permitted
(the router check runs first, so an unauthenticated request is never a 403).

| Situation | Detection | Response | Requirement |
|-----------|-----------|----------|-------------|
| File requested for missing or erased record | lookup with `erased_at IS NULL` | 404 `not_found`, nothing audited | 1.3, 1.6 |
| Non-admin on an admin endpoint | `require_role` + service `_require_admin` | 403 `forbidden`, no section, no change | 1.4, 5.12, 10.5, 12.9, 13.3 |
| No session | `get_current_session` | 401 `unauthenticated` | 1.5, 3.6, 5.13 |
| Candidate on an id-addressed endpoint, any id | router role check | 403 before any lookup | 3.5, 4.9 |
| Candidate with no record on self-view | account lookup | 404 `not_found` | 3.3 |
| Non-Candidate on self endpoints | `require_role(Candidate)` | 403 | 3.4, 12.6 |
| Referrer or unknown role anywhere | role check | 403 | 11.3, 11.4 |
| Note tier missing or not one of the two | request model | 422 `validation_error`, `field: tier` | 5.2, 5.3 |
| Note body empty or over 5000 after trim | service validation | 422 `validation_error`, `field: body` | 5.4 |
| Edit tries to change the tier | service | 422 `validation_error`, `field: tier`, note unchanged | 5.8 |
| Edit or delete by a non-author | author check | 403, note unchanged | 5.10 |
| Note or record not found, or note not on that record | lookup | 404 | 5.5 |
| Timeline append fails on a note or deletion change | same transaction | action rejected, nothing persisted | 8.5 |
| Audit entry cannot be persisted | `FileViewAuditService` | 503 `audit_unavailable`, data withheld | 9.7 |
| Modify or remove an audit entry | no route (405), ORM listener | rejected, entries unchanged | 9.9 |
| Audit log for an unknown record (no record, no tombstone) | existence check | 404 | 10.6 |
| identity-service down, slow or erroring | `IdentityClient` | 503 `dependency_unavailable`, no data | 11.6 |
| Deletion request while one is open | partial unique index / lookup | 409 `deletion_already_open`, no second row | 12.2 |
| Cancel when not `Requested` | status check | 409 `deletion_not_cancellable`, `deletion_status` set | 12.5 |
| Fulfil when not `Requested` | status check | 409 `deletion_not_fulfillable`, `deletion_status` set | 13.2 |
| Retry from `Requested` or `Cancelled` | status check | 409 `deletion_not_retryable`, `deletion_status` set | D2 |
| Original file cannot be deleted | `ObjectStore.delete` | 502 `erasure_storage_failed`, status `Erasing`, refs kept | 13.10 |
| ai-matching-service fails during erasure | `AiMatchingUnavailableError` | 200 with status `Completed_Pending_Downstream`, local erasure kept | 13.7 |
| Completion notice fails | caught | status stays `Completed`, failure logged without the address | 13.14 |
| Internal contract: valid credential absent, bearer present | `require_internal_caller` | 403 | 7.4 |
| Internal contract: nothing presented or token unset | `require_internal_caller` | 401 | 7.5 |
| Human-only note requested through the contract by id | AI-usable table lookup only | 404, same as unknown | 6.6 |
| Registration of an erased `Declined` account inside cooling | retention lookup | 409 `cooling_period_active`, earliest time | 14.3 |

Failure modes worth stating plainly:

- **Crash between erasure steps.** Every step is idempotent and the request row
  records how far it got through its status, so `retry` resumes. A crash after
  TX3 but before the notice loses only the notice (D7).
- **Late parse after erasure.** ai-matching-service's tombstone makes the parse
  worker drop the job and refuse writes for an erased version, so erased
  artifacts cannot reappear.
- **Concurrent cancel and fulfil.** Both lock the `deletion_request` row, so one
  sees the other's result and answers 409.
- **Scrub exceptions.** The two sanctioned mutations of append-only data
  (`TimelineService.scrub_for_erasure`, `FileViewAuditService.scrub_cv_references`)
  are callable only from the erasure transaction. A structural test checks they
  have no other caller.

The frontend maps 401 to sign-in, 403 to the not-authorized view, 503 to a
retryable message, and each code above to an i18n key.

## Frontend Design

All new strings use i18n keys in `en.json`, `ar.json` and `he.json`; the existing
`locales.test.ts` key-parity check covers them. Layout uses Tailwind logical
properties (`ms-*`, `me-*`, `ps-*`, `pe-*`, `text-start`, `border-s`) and no
`left` or `right` utilities, so Arabic and Hebrew render correctly under
`dir="rtl"` (16.9, 17.7).

| Route | Page | Guard |
|-------|------|-------|
| `/admin/candidates/:recordId/file` | `AdminCandidateFilePage` | `HL_Admin` |
| `/admin/deletion-requests` | `AdminDeletionRequestsPage` | `HL_Admin` |
| `/candidate/file` | `CandidateFilePage` | `Candidate` |

`AdminCandidateRecordPage` (spec 2) gains a link to the file page. Route guards
are a UI convenience only; the server enforces everything (16.10, 17.8).

**Components** (`frontend/src/components/candidateFile/`, one per file):

- `FileSections` for profile, lifecycle and decline message.
- `FileCvSection` for versions, `Parse_Status` (reusing `CvStatusBadge`),
  confirmed facts, and an original-file link that calls the existing admin file
  endpoint; a version with `file_available: false` shows a localized
  "unavailable" label.
- `NotesPanel`, `NoteForm`, `NoteTierBadge`. `NoteForm` uses React Hook Form and
  Zod with `tier` as a required radio group that has **no default selected**; the
  Save button stays disabled until a tier and a trimmed body of 1 to 5000
  characters are present (16.2). `NoteTierBadge` prints localized text such as
  "AI may use this note" or "Human only, never used by AI" (16.3). Edit and delete
  controls appear only on notes whose `author_identifier` equals the session's
  account identifier.
- `FileTimeline` and `AuditLogTable` (cursor-based "load more", fetched only when
  the audit tab opens, so opening the file does not read the log).
- `DeletionRequestsTable` with filter by status and Fulfil and Retry actions.
- `DeletionRequestCard` and `ConfirmDeletionPanel` for the Candidate: an inline
  region that states, in localized text, that the request asks HasoubLabs to erase
  the Candidate's data, with a checkbox and an explicit confirm button; shows the
  status and a Cancel action while `Requested` (17.3, 17.4).

**Bidirectional text.** Note bodies, profile text and decline messages render in an
element with `dir="auto"`, and inline user text inside localized sentences is
wrapped in `<bdi>`, so mixed English, Arabic and Hebrew display with correct
direction (16.7).

**Types and hooks** (`frontend/src/lib/candidateFile/`): `candidateFileApi.ts`
declares `CandidateFileAdmin` and `CandidateFileSelf` as unrelated interfaces, so
the Candidate pages cannot reference note or audit fields at compile time;
`useCandidateFile.ts`, `useNotes.ts`, `useAuditLog.ts` and `useDeletion.ts` wrap
TanStack Query. Error codes map to `file.errors.<code>`, `notes.errors.<code>` and
`deletion.errors.<code>` keys (16.6, 17.5). A Candidate never renders a notes
panel, audit log or admin control (17.2).

## Testing Strategy

Per-service commands, from each affected service directory
(`backend/services/candidate-service/`, `backend/services/ai-matching-service/`):
`uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy .`,
`uv run pytest`. Frontend, from `frontend/`:
`npm run lint && npm run format:check && npm run typecheck && npm run test && npm run build`.

**Property-based tests.** Library: **Hypothesis** (MPL-2.0, already a dev
dependency). It is not reimplemented. Each Correctness Property is implemented by
exactly one property test using `@settings(max_examples=100)` or more. Every test
carries the tag
`# Feature: candidate-file-and-admin-notes, Property {n}: {property text}`.
Properties 8, 10, 11 (validation half), 18 and 22 are pure and run without a
database. All others run as `integration`-marked tests against the transactional
test database using the existing `requires_db` pattern and are skipped when
`DATABASE_URL` is unset. Shared strategies live in `tests/strategies.py`: note
bodies drawn from English, Arabic, Hebrew and mixed-direction alphabets plus
whitespace padding; event types including strings outside the enum; fault
schedules for storage, ai-matching-service and the database; request sequences
for the audit model; clocks around the cooling boundary.

**Fakes** (`tests/fakes/`, extending the existing set): a recording
`AiMatchingClient`; a recording `ObjectStore` with injectable `delete` and
`exists` failures; a recording `Notifier`; a stub `IdentityClient`; a fixed clock;
an `httpx.MockTransport` wrapper that captures every outbound request for
Properties 15 and 16.

**Isolation tests (Requirements 6.8, 6.9) are the heart of this suite:**

- *Import wall.* An AST test fails if any module under `app/clients/`,
  `app/services/ai_notes.py`, `app/api/internal_ai_notes.py` or
  `app/schemas/ai_notes.py` imports `human_only_note` or `admin_notes`, directly
  or transitively through `app`-local imports.
- *SQL capture.* A SQLAlchemy `before_cursor_execute` listener records statements
  while the contract is served and asserts none names `admin_note_human_only`.
- *Route and client enumeration.* The test enumerates every route whose path
  starts with `/internal` from `app.routes`, and every class in `app/clients/`,
  then runs the scenarios with a unique marker body and asserts Properties 15 and
  16 across all of them.

**Unit and example tests (no database).**
`DELETION_TRANSITIONS` membership; page-size resolution; cursor encode and decode;
`CANDIDATE_VISIBLE_EVENT_TYPES` membership including the two Candidate-visible
deletion events; `require_internal_caller` branches; shell overwrite function;
`LocalObjectStore.delete` and `exists`; the 405 on `PUT`, `PATCH` and `DELETE` of
the audit log (9.9); the self endpoints have no record-identifier parameter
(3.2, 12.7); the original-file route audits `cv_original_file` (2.6).

**Contract tests (AGENTS.md cross-service rule).** The peer is stubbed.
- candidate-service `AiMatchingClient.erase_artifacts`: request body shape, 200
  body, repeat idempotence against the stub, timeout at most 30 s honored, error
  status and connection failure raise `AiMatchingUnavailableError`, and the
  internal base URL never reaches a response (15.8).
- ai-matching-service `POST /erasure-requests`: erases `extracted_field`,
  `structured_extraction`, `raw_extraction` and `parse_job` for the ids, is
  idempotent, records `erased_cv_version`, refuses a later `POST /parse-jobs` for a
  recorded id with 409, and the worker drops a job and writes nothing when the id
  is recorded.
- candidate-service `AI_Notes_Contract`: schema, status codes and header handling,
  checked against the published OpenAPI document so spec 10 can consume it.

**Integration tests (marked `integration`).**
- Admin file end to end with the snapshot isolation check (1.8): a concurrent
  writer commits mid-read and the response still reflects one consistent state.
- Full erasure flow against the ASGI app: request, fulfil, AI success, notice;
  AI down then retry; storage failure then retry; registration of an erased
  declined account inside and after cooling.
- RBAC matrix: 401, 403 and 404 for every route in this feature across all roles,
  including auth-before-authz ordering and the identity-down path.
- Migration test: upgrade and downgrade of `0006` on an empty database and on a
  database with spec 2 and spec 4 data; the new enum values exist.

**Structural and smoke tests.** No new service directory exists (15.1);
candidate-service imports nothing from ai-matching-service and uses `httpx` only
under `app/clients/` (15.2, 15.3); new models reuse `candidate_record` and
`cv_version` by foreign key without copying their columns (15.4); every new
`Settings` field has an `.env.example` entry with a non-secret placeholder and no
secret is committed (15.7); the only migration touched in candidate-service is its
own and the ai-matching change is in its own history (15.9); the two scrub
functions have no caller outside the erasure service; the suite runs with no AWS
credentials, no S3 bucket, no SQS queue and no Terraform (15.5, 15.6).

**Frontend (Vitest and Testing Library).** Example-based component tests: the
notes panel with no default tier and disabled Save (16.2); tier labels in all
three locales (16.3); the audit log pagination control; the deletion list with
Fulfil and Retry and localized errors (16.5, 16.6); the Candidate page shows no
notes, audit log or admin control (17.2); the confirmation step must be completed
before the request is sent and Cancel shows while `Requested` (17.3, 17.4);
mixed-direction note text renders inside `dir="auto"` / `<bdi>` (16.7); every
string through `t()` with keys present in all three locale files (16.8, 17.6);
layouts asserted under `dir="rtl"` for Arabic and Hebrew (16.9, 17.7). Snapshot
tests are used for static layout only.

**No AWS present.** All unit, property, contract, integration and frontend tests
run with the local object store, the stub identity client and the stub
ai-matching-service. No AWS resource is created or contacted.

## Requirements Traceability

| Requirement | Design element(s) |
|-------------|-------------------|
| 1.1, 1.2 | `CandidateFileService.get_admin_file`, `CandidateFileAdmin`; Property 1 |
| 1.3 | loaders return 404; Error Handling; integration RBAC |
| 1.4, 1.5 | `require_role(HL_ADMIN)` + `_require_admin`; Property 5 |
| 1.6 | `erased_at` filter, erased shell; Property 25 |
| 1.7 | `TimelineService.list_for_record` order; Property 2 |
| 1.8 | `REPEATABLE READ` snapshot in `get_admin_file`; integration test |
| 2.1 | `CandidateFileCvAdmin` versions and current flag; Property 1 |
| 2.2, 2.3, 2.4 | `CvService.view_for_record`, `current_confirmed_facts`; Property 3 |
| 2.5 | file composition has no `AiMatchingClient` dependency; Property 3 |
| 2.6 | existing admin file route + audit wrapper; example test |
| 2.7 | `ObjectStore.exists`, `file_available`; Property 4 |
| 2.8 | no `storage_ref` in schemas; Property 4; contract test |
| 3.1 | `get_self_file`, `CandidateFileSelf`; Property 6 |
| 3.2 | self endpoints take no record id; smoke test |
| 3.3, 3.4, 3.5, 3.6 | `require_role(CANDIDATE)`; admin routes 403; Property 6 |
| 3.7, 3.8 | `CandidateRecordSelf.decline_message`, `DeletionRequestSelf`; Property 7 |
| 4.1, 4.3 | separate schemas, `ADMIN_INTERNAL_FIELD_NAMES`; Property 8 |
| 4.2, 4.7, 4.8, 4.9 | no note field on any Candidate schema, router 403 before lookup; Property 9 |
| 4.4, 4.5, 4.6 | `CANDIDATE_VISIBLE_EVENT_TYPES`, `TimelineEntrySelf`; Property 10 |
| 4.10 | all rules in services and routers; smoke |
| 5.1 to 5.5 | `AdminNoteService.create`, `NoteCreateIn`; Property 11 |
| 5.6 | shared `admin_note_seq`, merged listing; Property 2 |
| 5.7, 5.8, 5.9, 5.10 | `AdminNoteService.edit`, tier is the table; Property 12 |
| 5.11 | `AdminNoteService.delete`, no copies; Property 13 |
| 5.12, 5.13, 5.14 | router dependency + `_require_admin`; Property 5 |
| 6.1, 6.2, 6.7, 6.8, 6.9 | import wall, no outbound call from notes, recording clients; Property 15 |
| 6.3 | two tables, `AiNotesService` imports AI table only; Property 17; SQL capture test |
| 6.4 | body never logged or stored outside its table; Property 16 |
| 6.5 | no search route over bodies; smoke test |
| 6.6 | `AiNotesService.get` NotFound; Property 17 |
| 7.1, 7.2, 7.6 | `AiNotesService`, `AiNote` schema; Property 17 |
| 7.3 | `app/schemas/ai_notes.py` separate from the admin file; smoke test |
| 7.4, 7.5 | `require_internal_caller`; Property 18 |
| 7.7 | row deletion; Property 13 |
| 7.8 | erased or unknown record returns empty; Properties 17, 25 |
| 7.9 | on-request only, no push; Property 15 |
| 8.1, 8.2, 8.5 | note mutation and timeline append in one transaction; Property 14 |
| 8.3 | `DELETION_TRANSITIONS`, one entry per change; Property 23 |
| 8.4 | reuse of `TimelineService.append` and ORM guard; smoke test |
| 8.6 | views write audit entries only; Property 19 |
| 9.1, 9.2, 9.3, 9.4, 9.5, 9.6, 9.10 | `FileViewAuditService.record` on the success path; Property 19 |
| 9.7 | audit failure converted to `AuditUnavailable`; Property 20 |
| 9.8, 9.9 | append-only model, no mutating route; example test |
| 9.11 | audited wrappers on existing endpoints; Property 19 |
| 10.1, 10.2, 10.3, 10.8 | `FileViewAuditService.page`; Property 21 |
| 10.2 | `AUDIT_LOG_PAGE_SIZE` resolution; Property 22 |
| 10.4 | audit-log read not audited; Property 19 |
| 10.5 | role checks; Property 5 |
| 10.6 | existence = record or tombstone; Error Handling; integration |
| 10.7 | no audit field on Candidate schemas; Property 8 |
| 11.1, 11.3, 11.4 | two-layer authorization; Property 5 |
| 11.2 | row-level rule from the session; Property 6 |
| 11.5 | existing `IdentityClient`; contract test |
| 11.6 | `DependencyUnavailable`; Property 30 |
| 11.7 | server-side enforcement; smoke |
| 12.1, 12.2, 12.3, 12.4, 12.5, 12.10, 12.11 | `DeletionService`, open-request index; Property 23 |
| 12.6 | `require_role(CANDIDATE)`; Properties 5, 23 |
| 12.7 | self endpoints derive the record from the session; smoke test |
| 12.8 | `DeletionService.list`; Property 24 |
| 12.9 | admin role checks; Property 5 |
| 13.1, 13.2 | `ErasureService.fulfil` start step; Properties 23, 26 |
| 13.3 | role checks; Property 5 |
| 13.4, 13.11, 13.16 | local erasure transaction, erased shell; Property 25 |
| 13.5, 13.6, 13.7, 13.8 | `AiMatchingClient.erase_artifacts`, retry; Property 26 |
| 13.9, 13.10, 13.15 | idempotent steps, files-first order, one local transaction; Property 26 |
| 13.12 | status entries without personal data; Property 23 |
| 13.13, 13.14 | `Notifier.notify_erasure_completed`, cleared email; Property 29 |
| 14.1, 14.2, 14.4, 14.6, 14.7 | `ErasureTombstone`, `DeclinedErasureRetention`, audit retention; Property 27 |
| 14.3 | `CandidateService.register` consults retention; Property 28 |
| 14.5 | local erasure; Property 25 |
| 15.1 to 15.4, 15.6, 15.9 | structural tests; ownership table |
| 15.5 | local object store and stub clients; No AWS present |
| 15.7 | `.env.example` smoke test |
| 15.8 | no internal address in schemas; contract test, Property 4 |
| 16.1 to 16.10 | Frontend Design, admin components; frontend tests |
| 17.1 to 17.8 | Frontend Design, Candidate components; frontend tests |
