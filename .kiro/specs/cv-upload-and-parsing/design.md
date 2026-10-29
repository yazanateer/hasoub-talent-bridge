# Design Document

**Status:** approved (2026-10-25)

## Overview

This design implements candidate CV upload, parsing, review and confirmation for
Hasoub Talent Bridge. It spans **two services** with a strict ownership split and
introduces the **first domain models, the first service/worker and the first
Alembic history in `ai-matching-service`**.

- **`candidate-service`** is the source of truth for CV *metadata* and canonical
  CV-derived facts: the `CV_Document`, its `CV_Version`s (the `Original_File`
  reference, upload metadata, the observable `Parse_Status`, the current-version
  marker, the confirmation state) and the `Confirmed_CV_Facts`. It owns the
  authoritative `Parse_Status` state machine and the user-facing contract, and it
  reuses the existing append-only `Candidate_Timeline` from spec 2.
- **`ai-matching-service`** owns the parsing *workflow* and the AI-derived
  parsing *artifacts*: the `Parse_Job`, the `Raw_Extraction` (extracted text,
  including `OCR_Fallback` output) and the `Structured_Extraction` whose
  `Extracted_Field`s each carry a `Field_Confidence` and a `Field_Provenance`. It
  never promotes any artifact to canonical candidate data.

The two services communicate **only** through approved contracts: typed REST
clients in the caller's `app/clients/` consuming the target's published contract,
plus an approved asynchronous background workflow through the
`Background_Queue_Interface`. Neither service reads or writes the other's
database or schema, and **no cross-service foreign key exists**; records link
across the boundary only by opaque identifiers (`Account_Identifier` as in
spec 2, and an opaque `CV_Version` id carried on the parse contract).

Three AWS-dependent concerns are reached through **narrow, config-selected
interfaces**, each with a local implementation for development now and a
documented cloud implementation wired in later by `infra-baseline` (spec 12) as a
configuration change only:

- **`Object_Storage_Interface`** (owned by `candidate-service`) stores and serves
  the `Original_File`: local filesystem store with presigned-*style* time-limited
  URLs for dev; S3 presigned URLs as the future cloud implementation.
- **`Background_Queue_Interface`** (owned by `ai-matching-service`) carries a
  `Parse_Job` to the worker: a local in-process/container queue for dev; SQS plus
  a worker task later.
- **`Model_Client_Interface`** (owned by `ai-matching-service`) produces a
  `Structured_Extraction`: a local stub / recorded fixtures for dev; Bedrock
  Claude with structured JSON output later.

**This feature provisions no AWS resource.** Object storage, the queue and model
access are expressed only as observable, configurable behavior and run entirely
locally (`docker compose up` plus the local frontend), with no AWS account.

Key decisions made between alternatives (justified in the sections below):

- **Authoritative status lives in `candidate-service`, as a data-driven
  transition table** (mirroring spec 2's `LifecycleStateMachine`), so the
  permitted-set, the "`Confirmed` is the only status with facts" rule, and the
  "one timeline entry per applied transition, none on a rejected transition" rule
  are a single source of truth (Requirement 6).
- **Status is reported back by `ai-matching-service` calling a
  `candidate-service` status-callback endpoint through its own typed client**
  (not polling). This keeps `candidate-service` authoritative, lets the worker
  report a terminal outcome the moment it has one, and is made retry-safe by an
  idempotent callback keyed on `(CV_Version, Parse_Status)`. See
  [Cross-service contract](#cross-service-contract).
- **`ai-matching-service` fetches the `Original_File` bytes through a
  time-limited presigned-style URL that `candidate-service` includes in the parse
  request**, rather than by any database access. `candidate-service` remains the
  only owner of the object store; the URL is a capability, not an internal
  address, and it expires. This preserves "no cross-service DB access" and keeps
  the store private to its owner.
- **Idempotency keyed by `(CV_Version, attempt)`.** A retry is a new attempt for
  the same `CV_Version`; processing is deduplicated so no duplicate
  `Raw_Extraction`, `Structured_Extraction` or `Confirmed_CV_Facts` is ever
  produced (Requirements 5.4, 8.4).
- **Parse-status transitions are recorded on the existing `Candidate_Timeline`
  without corrupting its lifecycle columns.** The spec-2 timeline entry types
  `from_state`/`to_state` as `LifecycleState`; CV events must not be forced into
  those columns. This design adds two **nullable** parse-status columns
  (`from_parse_status`, `to_parse_status`) plus a nullable `detail` JSON column
  for upload/re-upload/confirmation context, and new `TimelineEventType` values.
  A lifecycle event leaves the parse columns null and vice-versa. One additive
  Alembic revision in `candidate-service`.
- **Role-restricted response shapes are separate Pydantic schemas**
  (`CvVersionSelf`/`CvDocumentSelf` vs `CvVersionAdmin`/`CvDocumentAdmin`), never
  one schema with fields blanked out, matching spec 2 and `structure.md`.

New dependencies (permissive licences only; **no AGPL — explicitly no PyMuPDF**):

| Service | Dependency | Licence | Role |
|---------|-----------|---------|------|
| `candidate-service` | **httpx** | BSD-3-Clause | runtime; the typed `ai-matching-service` client (already present from spec 2, reused) |
| `ai-matching-service` | **httpx** | BSD-3-Clause | runtime; the typed status-callback client back to `candidate-service` |
| `ai-matching-service` | **pypdfium2** | BSD-3-Clause / Apache-2.0 | runtime; PDF text extraction |
| `ai-matching-service` | **python-docx** | MIT | runtime; DOCX text extraction |
| `ai-matching-service` | **pytesseract** | Apache-2.0 | runtime; OCR fallback binding (requires the system `tesseract` binary with `heb` + `ara` language packs) |
| both | **Hypothesis** | MPL-2.0 (permissive) | test/dev; property-based tests |

Any library added later must be permissively licensed. The concrete parsing
tooling (pypdfium2 / python-docx / Tesseract) is named only here as the local
implementation of the `Model_Client_Interface`'s upstream text extraction and the
future Bedrock cloud implementation; the acceptance-criteria-level behavior in
the Correctness Properties stays technology-free.

## Architecture

Both services keep the standard layered layout
(`app/api` → `app/services` → `app/models`/`app/db`), with outbound calls
isolated in `app/clients` and the background worker in
`ai-matching-service/app/worker/`. Routers stay thin and carry RBAC dependencies;
all business rules live in the service layer with no FastAPI imports. The three
AWS-dependent concerns sit behind interfaces resolved from configuration.

```mermaid
graph TD
    FE[Frontend SPA<br/>single public API origin<br/>Session: Account_Identifier + Role] -->|HTTP| CAPI

    subgraph candidate-service
        CAPI[app/api routers<br/>thin + RBAC deps]
        CDEP[app/api/deps.py<br/>get_current_session / require_role]
        CVSVC[app/services/cv.py<br/>CvService]
        PSM[app/services/parse_status.py<br/>ParseStatusMachine<br/>transition table as data]
        CURR[current-version + current-facts rules]
        TSVC[app/services/timeline.py<br/>TimelineService append-only - REUSED spec 2]
        OSTORE{{Object_Storage_Interface}}
        AIC[app/clients/ai_matching.py<br/>AiMatchingClient typed]
        CAPI --> CDEP
        CDEP --> IDC[app/clients/identity.py<br/>IdentityClient - spec 2]
        CAPI --> CVSVC
        CVSVC --> PSM
        CVSVC --> CURR
        CVSVC --> TSVC
        CVSVC --> OSTORE
        CVSVC --> AIC
        CVSVC --> CMODELS[app/models<br/>CvDocument, CvVersion, ConfirmedCvFacts]
        CMODELS --> CDB[(candidate DB<br/>own schema + Alembic)]
        OSTORE -.local filesystem + presigned-style URL now.-> LFS[LocalObjectStore]
        OSTORE -.future, spec 12.-> S3[S3 presigned URLs]
    end

    AIC -->|POST parse request<br/>opaque CV_Version id + presigned-style file URL<br/>timeout <= 30s| AAPI
    MCB -->|POST status callback<br/>idempotent CV_Version + Parse_Status| CCB[candidate-service<br/>status-callback endpoint]
    CCB --> CVSVC

    subgraph ai-matching-service
        AAPI[app/api routers<br/>parse contract]
        PSVC[app/services/parsing.py<br/>ParseJobService]
        QUEUE{{Background_Queue_Interface}}
        WRK[app/worker/parse_worker.py<br/>owns the parsing workflow]
        EXTRACT[text extraction + OCR_Fallback<br/>pypdfium2 / python-docx / Tesseract]
        MCLIENT{{Model_Client_Interface}}
        MCB[app/clients/candidate.py<br/>StatusCallbackClient typed]
        AAPI --> PSVC
        PSVC --> QUEUE
        QUEUE --> WRK
        WRK --> EXTRACT
        WRK --> MCLIENT
        WRK --> MCB
        PSVC --> AMODELS[app/models<br/>ParseJob, RawExtraction,<br/>StructuredExtraction, ExtractedField]
        WRK --> AMODELS
        AMODELS --> ADB[(ai-matching DB<br/>own schema + Alembic - NEW)]
        QUEUE -.local in-process/container queue now.-> LQ[LocalQueue]
        QUEUE -.future, spec 12.-> SQS[SQS + worker task]
        MCLIENT -.local stub / fixtures now.-> STUB[StubModelClient]
        MCLIENT -.future, spec 12.-> BEDROCK[Bedrock Claude structured JSON]
    end

    OSTORE -.presigned-style URL read by ai-matching.-> WRK

    style S3 stroke-dasharray: 5 5
    style SQS stroke-dasharray: 5 5
    style BEDROCK stroke-dasharray: 5 5
```

### Owning service per concern (AGENTS.md multi-service rule)

| Concern | Owning service | Notes |
|---------|----------------|-------|
| CV upload, validation, `Original_File` storage/serving | `candidate-service` | via `Object_Storage_Interface` |
| `CV_Document`, `CV_Version`, current-version marker | `candidate-service` | own schema + Alembic |
| Authoritative `Parse_Status` + state machine | `candidate-service` | data-driven table |
| `Confirmed_CV_Facts` (canonical) | `candidate-service` | only via explicit confirmation |
| Candidate review/correction/confirmation surface | `candidate-service` | |
| `Candidate_Timeline` entries for CV events | `candidate-service` | reuses spec-2 `TimelineService` |
| `Parse_Job` dispatch + idempotent processing | `ai-matching-service` | new worker in `app/worker/` |
| `Raw_Extraction`, OCR fallback, multilingual text | `ai-matching-service` | new models + pipeline |
| `Structured_Extraction` + `Extracted_Field`s (value/confidence/provenance) | `ai-matching-service` | via `Model_Client_Interface` |
| Reporting resulting `Parse_Status` back | `ai-matching-service` | typed status-callback client |
| Background queue | `ai-matching-service` | `Background_Queue_Interface` |
| Model inference | `ai-matching-service` | `Model_Client_Interface` |

No sixth microservice is introduced: the parsing worker belongs to
`ai-matching-service`, the service that owns the parsing workflow.

### Data ownership and the no-cross-service rules

`candidate-service` owns CV metadata and `Confirmed_CV_Facts` in its own
database/schema with its own Alembic history. `ai-matching-service` owns
`Parse_Job`, `Raw_Extraction`, `Structured_Extraction` and `Extracted_Field` in
its own database/schema with its **new** Alembic history. Each service's models
reference the `CV_Version` **only by an opaque string id** passed on the
contract; there is **no foreign key across the boundary** and **no service reads
or writes the other's schema** (Requirements 3.1, 3.5, 11 and `structure.md`).
`candidate-service` persists no parsing artifact as canonical data; it fetches
the `Structured_Extraction` through the typed client for review and persists only
`Confirmed_CV_Facts` after confirmation.

### Cross-service contract

This is a multi-service design, so the contracts, data ownership, failure
behavior and the integration/contract testing strategy are documented explicitly.

**1. Parse request (`candidate-service` → `ai-matching-service`, synchronous).**
When a `CV_Version` is created with `Parse_Status` `Uploaded` (or retried from
`Failed`), `CvService` calls `AiMatchingClient.request_parse(...)`, posting:

```jsonc
// POST {ai_matching_base_url}/parse-jobs
{
  "cv_version_id": "opaque-string",      // links the two services; NOT a DB FK
  "attempt": 2,                           // idempotency component (retry-safe)
  "file_url": "https://.../presigned...", // time-limited presigned-STYLE URL to the Original_File
  "file_type": "application/pdf",         // PDF or DOCX
  "callback_url": "https://.../internal/cv-versions/{id}/parse-status"
}
// 202 Accepted -> { "cv_version_id": "...", "parse_status": "Parsing" }
```

The request carries a presigned-style URL (minted by the
`Object_Storage_Interface`) so **`ai-matching-service` reads the file bytes
through that capability** and never touches `candidate-service`'s store or
database. The client has a configured timeout **≤ 30 s**
(`ai_matching_client_timeout_seconds`), mirrors the `HttpIdentityClient` pattern,
raises `AiMatchingUnavailableError` on timeout/transport error/non-success, and
**never embeds the internal address in error strings** (httpx errors are replaced
with fixed messages, exactly as spec 2's client does). On
`AiMatchingUnavailableError`, `CvService` sets the `CV_Version`'s `Parse_Status`
to `Failed`, preserving the `Original_File` and upload metadata
(Requirements 5.1, 5.6, 5.8).

**2. Dispatch to the worker (inside `ai-matching-service`, asynchronous).**
`ParseJobService` records/looks up the `Parse_Job` idempotently and dispatches it
onto the `Background_Queue_Interface`; its own worker processes it
(Requirements 5.2, 5.3, 5.7).

**3. Status callback (`ai-matching-service` → `candidate-service`, asynchronous,
idempotent).** On a terminal outcome the worker calls
`StatusCallbackClient.report_status(cv_version_id, attempt, parse_status)` against
`candidate-service`'s internal status-callback endpoint. `candidate-service`
applies the reported status through the `ParseStatusMachine`. The callback is
**idempotent**: a repeated callback for a `(CV_Version, Parse_Status)` already
applied is a no-op success, so retries never double-apply or duplicate-promote
(Requirements 5.5, 5.4, 8.4). *Why callback, not polling:* it keeps
`candidate-service` authoritative while letting the worker report the moment it
finishes, avoids a polling loop, and is made safe by the idempotency key.

**4. Fetch the structured extraction for review (`candidate-service` →
`ai-matching-service`, synchronous).** When the owning Candidate opens a `Parsed`
version, `CvService` calls `AiMatchingClient.get_structured_extraction(
cv_version_id)` and returns it through a Candidate-facing schema
(Requirements 3.5, 7.1). Confirmation then persists `Confirmed_CV_Facts` in
`candidate-service` only (Requirement 7.3).

**Failure/error summary.** A parse-request timeout/error/unavailability →
`Failed`, `Original_File` + metadata preserved (5.6, 8.2). A corrupt/unreadable
file → the worker reports a failed outcome → `Failed` (8.1). A failed status
callback is retried by the worker; `candidate-service`'s idempotent handling
tolerates the retry (5.4). No internal `ai-matching-service` or object-store
address appears in any frontend response (3.6, 5.8).

## Components and Interfaces

### candidate-service — thin routers (candidate CV surface)

- **Responsibility:** Upload a CV to the caller's own record, read the current
  `Parse_Status`, read the `Structured_Extraction` for review while `Parsed`,
  submit corrections, confirm, retry a `Failed` version, and obtain a
  time-limited URL to the `Original_File`. Routers validate request shape,
  resolve the `Session` + role dependency, and delegate to `CvService`. They
  return Candidate-facing schemas.
- **Location:** `app/api/cv.py`, included in `app/api/router.py`.
- **Interface (sketch):**

```python
@router.post("/candidates/me/cv", status_code=201)                 # upload / re-upload (role Candidate, own record)
async def upload_cv(file: UploadFile, session=Depends(require_role(Role.CANDIDATE))) -> CvVersionSelf: ...

@router.get("/candidates/me/cv")                                    # current document + versions + status
async def read_cv(session=Depends(get_current_session)) -> CvDocumentSelf: ...

@router.get("/candidates/me/cv/versions/{version_id}/extraction")   # review while Parsed
async def read_extraction(version_id: UUID, session=Depends(get_current_session)) -> StructuredExtractionSelf: ...

@router.post("/candidates/me/cv/versions/{version_id}/confirm")     # explicit confirm
async def confirm(version_id: UUID, body: ConfirmIn, session=Depends(get_current_session)) -> CvVersionSelf: ...

@router.post("/candidates/me/cv/versions/{version_id}/retry")       # retry a Failed version
async def retry(version_id: UUID, session=Depends(get_current_session)) -> CvVersionSelf: ...

@router.get("/candidates/me/cv/versions/{version_id}/file")         # time-limited presigned-style URL
async def file_url(version_id: UUID, session=Depends(get_current_session)) -> FileAccessSelf: ...
```

### candidate-service — thin routers (admin + internal)

- **Responsibility:** HL_Admin read of any candidate's CV document/versions
  (admin schemas, regardless of owner), and the **internal** status-callback
  endpoint consumed by `ai-matching-service`. The callback endpoint is not a
  public frontend route; it is addressed by the `callback_url` passed on the
  parse request and authorized as an internal service call.
- **Location:** `app/api/admin_cv.py` and `app/api/internal_parse.py`.
- **Interface (sketch):**

```python
dep = Depends(require_role(Role.HL_ADMIN))

@router.get("/admin/candidates/{record_id}/cv")                     async def admin_cv(record_id: UUID, session=dep) -> CvDocumentAdmin: ...
@router.get("/admin/candidates/{record_id}/cv/versions/{version_id}/file")  async def admin_file(record_id: UUID, version_id: UUID, session=dep) -> FileAccessAdmin: ...

# internal (service-to-service), idempotent
@router.post("/internal/cv-versions/{version_id}/parse-status")     async def report_status(version_id: UUID, body: ParseStatusCallbackIn) -> None: ...
```

### candidate-service — CvService

- **Responsibility:** All CV business rules: file-type/size/zero-byte validation;
  storing the `Original_File` through the `Object_Storage_Interface`; creating a
  `CV_Document` on first upload and a new current `CV_Version` on re-upload while
  preserving prior versions; persisting upload metadata; atomically persisting
  the `CV_Version`/facts with exactly one timeline entry; requesting a parse;
  applying reported status through the `ParseStatusMachine`; fetching the
  `Structured_Extraction` for review; retaining corrections; confirming; resolving
  the record's *current* CV-derived facts; retrying from `Failed`; minting
  time-limited file URLs only after the access check; and applying the
  service-layer row-level ownership rule.
- **Location:** `app/services/cv.py` (no FastAPI imports).
- **Interface (selected):**

```python
async def upload(self, *, session: Session, file: UploadedFile) -> CvVersion: ...
async def read_document(self, *, session: Session) -> CvDocument: ...
async def read_extraction(self, *, session: Session, version_id: UUID) -> StructuredExtraction: ...
async def submit_corrections(self, *, session: Session, version_id: UUID, corrections: Mapping[str, str]) -> None: ...
async def confirm(self, *, session: Session, version_id: UUID, corrections: Mapping[str, str]) -> CvVersion: ...
async def retry(self, *, session: Session, version_id: UUID) -> CvVersion: ...
async def apply_reported_status(self, *, version_id: UUID, attempt: int, status: ParseStatus) -> None: ...  # idempotent
async def file_access(self, *, session: Session, record_id: UUID | None, version_id: UUID) -> FileAccess: ...
def current_confirmed_facts(self, *, document: CvDocument) -> ConfirmedCvFacts | None: ...   # current-facts rule
async def visible_cv(self, *, session: Session, query): ...                                  # row-level ownership rule
```

- **Depends on:** `ParseStatusMachine`, `TimelineService` (reused),
  `Object_Storage_Interface`, `AiMatchingClient`, models, settings, the async DB
  session.

### candidate-service — ParseStatusMachine

- **Responsibility:** The single source of truth for permitted `Parse_Status`
  transitions. Holds the permitted `(from, to)` set as data, validates every
  requested transition, and raises `ParseTransitionNotPermitted` otherwise. A
  rejected transition mutates nothing and writes no timeline entry.
- **Location:** `app/services/parse_status.py` (pure; no FastAPI, no DB).
- **Interface:**

```python
PERMITTED: frozenset[tuple[ParseStatus, ParseStatus]] = frozenset({
    (ParseStatus.UPLOADED,  ParseStatus.PARSING),
    (ParseStatus.PARSING,   ParseStatus.PARSED),
    (ParseStatus.PARSING,   ParseStatus.FAILED),
    (ParseStatus.PARSED,    ParseStatus.CONFIRMED),
    (ParseStatus.FAILED,    ParseStatus.PARSING),
    (ParseStatus.PARSED,    ParseStatus.PARSING),
})
def can_transition(self, frm: ParseStatus, to: ParseStatus) -> bool: ...
def transition(self, frm: ParseStatus, to: ParseStatus) -> ParseStatus: ...  # raises ParseTransitionNotPermitted
```

- **Depends on:** the `ParseStatus` enum only.

### candidate-service — Object_Storage_Interface

- **Responsibility:** Store the exact `Original_File` bytes for a `CV_Version` and
  mint **time-limited presigned-style** read URLs. Serving a file is possible only
  *after* `CvService` has passed the row-level ownership / HL_Admin check — the
  interface mints a URL on demand, it is not a persistent public link, and it
  expires after a configured TTL. It never exposes an internal object-store
  address in a frontend response.
- **Location:** `app/services/object_storage.py` (`ObjectStore` Protocol +
  `LocalObjectStore`).
- **Interface:**

```python
class ObjectStore(Protocol):
    async def put(self, *, key: str, data: bytes, content_type: str) -> str: ...        # returns opaque storage ref
    async def presigned_url(self, *, ref: str, ttl_seconds: int) -> str: ...            # time-limited capability
    async def open(self, *, ref: str) -> bytes: ...                                     # used internally only
```

- **Local now:** filesystem store under a configured root; `presigned_url`
  returns a signed, expiring local URL. **Cloud later (spec 12):** S3 presigned
  URLs. Selection is config only; business logic is unchanged.

### ai-matching-service — parse router

- **Responsibility:** Expose the published parse contract consumed by
  `candidate-service`: accept a parse request, record/look-up the `Parse_Job`
  idempotently, enqueue it, return `202 Accepted` with the initial status; and
  serve the `Structured_Extraction` for a `CV_Version`. Thin; delegates to
  `ParseJobService`.
- **Location:** `app/api/parse.py`, included in a new `app/api/router.py`
  inclusion.
- **Interface (sketch):**

```python
@router.post("/parse-jobs", status_code=202)
async def create_parse_job(body: ParseRequestIn) -> ParseAcceptedOut: ...

@router.get("/cv-versions/{cv_version_id}/extraction")
async def get_extraction(cv_version_id: str) -> StructuredExtractionOut: ...
```

### ai-matching-service — ParseJobService

- **Responsibility:** Create or look up a `Parse_Job` keyed idempotently by
  `(cv_version_id, attempt)`; enqueue it through the `Background_Queue_Interface`;
  and expose the completed `Structured_Extraction`. It never writes canonical
  candidate data and has no path to `Confirmed_CV_Facts`.
- **Location:** `app/services/parsing.py` (no FastAPI imports).

### ai-matching-service — parse worker

- **Responsibility:** Own the parsing workflow. Dequeue a `Parse_Job`; fetch the
  `Original_File` via the presigned-style URL; produce a `Raw_Extraction` by
  extracting text (pypdfium2 for PDF, python-docx for DOCX) and applying
  `OCR_Fallback` (Tesseract with `heb`+`ara` packs) when direct extraction is
  below the configured sufficiency threshold; preserve multilingual (EN/AR/HE)
  text; obtain a `Structured_Extraction` through the `Model_Client_Interface` with
  every `Extracted_Field` grounded in the `Raw_Extraction` via provenance (no
  fabricated values); persist artifacts idempotently; and report the terminal
  `Parse_Status` back through `StatusCallbackClient`.
- **Location:** `app/worker/parse_worker.py` (+ `app/worker/__init__.py`). No new
  microservice.

### ai-matching-service — Model_Client_Interface

- **Responsibility:** Turn a `Raw_Extraction` into a `Structured_Extraction` of
  `Extracted_Field`s with value, `Field_Confidence` and `Field_Provenance`. The
  interface contract **requires grounding**: the worker admits only fields whose
  provenance references text actually present in the `Raw_Extraction`, so no field
  is fabricated regardless of implementation (Requirement 4.5).
- **Location:** `app/services/model_client.py` (`ModelClient` Protocol +
  `StubModelClient`).
- **Interface:**

```python
class ModelClient(Protocol):
    async def extract(self, *, raw_text: str) -> list[ExtractedFieldDraft]: ...  # each draft carries a provenance span
```

- **Local now:** deterministic stub / recorded fixtures. **Cloud later
  (spec 12):** Bedrock Claude structured JSON output. Config only.

### ai-matching-service — Background_Queue_Interface

- **Responsibility:** Carry a `Parse_Job` to the worker asynchronously. **Local
  now:** in-process/container queue. **Cloud later (spec 12):** SQS + worker task.
  Config only.
- **Location:** `app/services/queue.py` (`JobQueue` Protocol + `LocalQueue`).

### ai-matching-service — StatusCallbackClient (typed outbound client)

- **Responsibility:** The only place `candidate-service`'s callback address is
  known. Reports the resulting `Parse_Status` for a `(cv_version_id, attempt)` to
  `candidate-service`'s internal callback. Mirrors the spec-2 `HttpIdentityClient`
  pattern: configured base URL + timeout, fixed error strings that never leak the
  internal address, retried on transient failure.
- **Location:** `app/clients/candidate.py`.

### candidate-service — AiMatchingClient (typed outbound client)

- **Responsibility:** The only place `ai-matching-service`'s address and contract
  are known. Requests a `Parse_Job` and fetches the `Structured_Extraction`.
  Enforces a configured timeout **≤ 30 s**; on timeout/transport error/non-success
  raises `AiMatchingUnavailableError`; **never** exposes the internal address in
  any value returned toward the frontend. Mirrors `HttpIdentityClient` exactly.
- **Location:** `app/clients/ai_matching.py`.
- **Interface:**

```python
class AiMatchingClient(Protocol):
    async def request_parse(self, req: ParseRequest) -> ParseAccepted: ...               # raises AiMatchingUnavailableError
    async def get_structured_extraction(self, cv_version_id: str) -> StructuredExtraction: ...
```

### Role-restricted schemas

- **Responsibility:** Enforce privacy by type. Candidate-facing and HL_Admin-facing
  CV representations are distinct Pydantic models, never one shape with fields
  blanked out.
- **Location:** `app/schemas/cv.py`.
- **Shapes:** `CvVersionSelf` / `CvVersionAdmin`, `CvDocumentSelf` /
  `CvDocumentAdmin`, `StructuredExtractionSelf` (fields + confidence + provenance
  for review), `FileAccessSelf` / `FileAccessAdmin` (a time-limited URL, never an
  internal address), `ConfirmIn` (confirmed values + optional corrections),
  `ParseStatusCallbackIn` (internal callback body). `ai-matching-service` owns
  `ParseRequestIn`, `ParseAcceptedOut`, `StructuredExtractionOut`.

## Data Models

### candidate-service (own schema; one additive Alembic revision)

```python
# app/models/enums.py  (ADDED to the existing module)
class ParseStatus(str, enum.StrEnum):          # Requirement 6.1 — exactly these five
    UPLOADED = "Uploaded"
    PARSING = "Parsing"
    PARSED = "Parsed"
    CONFIRMED = "Confirmed"
    FAILED = "Failed"

# ADDED TimelineEventType members (reuse the spec-2 enum/table)
#   CV_UPLOADED, CV_REUPLOADED, CV_PARSING, CV_PARSED, CV_PARSE_FAILED, CV_CONFIRMED

# app/models/cv_document.py
class CvDocument(Base):
    id: Mapped[UUID]                           # PK
    record_id: Mapped[UUID]                    # FK -> candidate_record.id (same-service FK, allowed)
    current_version_id: Mapped[UUID | None]    # the one current CV_Version (R3.2, R9.1)
    created_at: Mapped[datetime]
    # Invariant: exactly one current version once >= 1 version exists.

class CvVersion(Base):
    id: Mapped[UUID]                           # PK; its value is the opaque cv_version_id on the contract
    document_id: Mapped[UUID]                  # FK -> cv_document.id (same-service)
    # --- Original_File reference + upload metadata (R1.6) ---
    storage_ref: Mapped[str]                   # opaque Object_Storage_Interface ref; NOT an internal address
    original_file_name: Mapped[str]
    detected_file_type: Mapped[str]            # PDF or DOCX
    file_size_bytes: Mapped[int]
    uploaded_at: Mapped[datetime]
    # --- status + confirmation ---
    parse_status: Mapped[ParseStatus]          # authoritative observable status (R6)
    attempt: Mapped[int]                        # idempotency component with id (R5.4, R8.4)
    corrections: Mapped[dict | None]            # retained pre-confirm corrections (R7.2), JSONB
    created_at: Mapped[datetime]

# app/models/confirmed_cv_facts.py
class ConfirmedCvFacts(Base):
    id: Mapped[UUID]                           # PK
    version_id: Mapped[UUID]                   # FK -> cv_version.id; exists ONLY when that version is Confirmed (R6.7)
    facts: Mapped[dict]                        # confirmed values incl. corrections (R7.3), JSONB
    confirmed_at: Mapped[datetime]
    # Canonical candidate data; the ONLY CV-derived data eligible for later search/matching.
```

**Timeline reuse (additive migration).** The existing
`candidate_timeline_entry` table (spec 2) is extended with nullable columns so CV
parse-status transitions do not corrupt the lifecycle columns:

```python
# ADDED nullable columns on CandidateTimelineEntry
from_parse_status: Mapped[ParseStatus | None]   # null for lifecycle events
to_parse_status: Mapped[ParseStatus | None]      # null for lifecycle events
detail: Mapped[dict | None]                      # upload/re-upload/current-version-change context, JSONB
# from_state / to_state (LifecycleState) remain null for CV events.
```

The append-only guarantee, per-record `seq` tie-break and the "called inside the
mutation's transaction" contract of `TimelineService.append` are reused unchanged;
only new `TimelineEventType` values and the new nullable columns are added. One
autogenerated-then-reviewed Alembic revision in `candidate-service/alembic/`.

### ai-matching-service (NEW schema; first Alembic history)

```python
# app/models/parse_job.py
class ParseJob(Base):
    id: Mapped[UUID]                           # PK
    cv_version_id: Mapped[str]                 # opaque link to candidate-service; NO cross-service FK
    attempt: Mapped[int]
    status: Mapped[str]                        # queued / processing / parsed / failed (internal)
    created_at: Mapped[datetime]
    __table_args__ = (UniqueConstraint("cv_version_id", "attempt"),)   # idempotency key (R5.4, R8.4)

# app/models/raw_extraction.py
class RawExtraction(Base):
    id: Mapped[UUID]
    cv_version_id: Mapped[str]                 # opaque link; unique -> one per version (R5.4)
    text: Mapped[str]                          # extracted (incl. OCR) multilingual text (R4.1, R4.3)
    used_ocr: Mapped[bool]                     # OCR_Fallback was applied (R4.2)
    created_at: Mapped[datetime]
    __table_args__ = (UniqueConstraint("cv_version_id"),)

# app/models/structured_extraction.py
class StructuredExtraction(Base):
    id: Mapped[UUID]
    cv_version_id: Mapped[str]                 # opaque link; unique -> one per version (R5.4)
    created_at: Mapped[datetime]
    __table_args__ = (UniqueConstraint("cv_version_id"),)

class ExtractedField(Base):
    id: Mapped[UUID]
    extraction_id: Mapped[UUID]                # FK -> structured_extraction.id (same-service)
    name: Mapped[str]
    value: Mapped[str]
    confidence: Mapped[float]                  # Field_Confidence (R4.4)
    provenance_start: Mapped[int]              # offset into RawExtraction.text
    provenance_end: Mapped[int]                # Field_Provenance span (R4.4, R4.5)
    # Admitted ONLY if [start,end) is a valid span of the Raw_Extraction — no fabricated value.
```

These are **parsing artifacts**, never canonical candidate data (Requirements 3.3,
4.7). They reference the `CV_Version` only by `cv_version_id`.

### New configuration keys

Following `candidate-service`'s `config.py` conventions (`BaseSettings`, a local
default for every key, `get_settings()` `lru_cache`, raw-text-with-safe-fallback
for values that must not fail startup). Each key is documented in its owning
service's `.env.example`.

**`candidate-service`:**

| Key | Purpose | Local default |
|-----|---------|---------------|
| `AI_MATCHING_SERVICE_BASE_URL` | base URL of the ai-matching contract | `http://localhost:8005` |
| `AI_MATCHING_CLIENT_TIMEOUT_SECONDS` | parse-request timeout, **≤ 30** (capped like spec-2's identity cap) | `15` |
| `OBJECT_STORE_KIND` | interface implementation selector (`local` / `s3`) | `local` |
| `OBJECT_STORE_LOCATION` | local filesystem root (or bucket later) | `./.var/cv-store` |
| `PRESIGNED_URL_TTL_SECONDS` | time-limited file-URL lifetime | `300` |
| `MAX_CV_FILE_SIZE_BYTES` | raw text; invalid/absent → documented default (R2.2) | `10485760` (10 MiB) |

**`ai-matching-service`:**

| Key | Purpose | Local default |
|-----|---------|---------------|
| `CANDIDATE_SERVICE_BASE_URL` | base URL for the status callback | `http://localhost:8002` |
| `CANDIDATE_CLIENT_TIMEOUT_SECONDS` | callback timeout | `15` |
| `QUEUE_KIND` | `Background_Queue_Interface` selector (`local` / `sqs`) | `local` |
| `MODEL_CLIENT_KIND` | `Model_Client_Interface` selector (`stub` / `bedrock`) | `stub` |
| `OCR_SUFFICIENCY_THRESHOLD` | raw text; min chars before OCR fallback (R4.2); invalid/absent → safe default | `40` |

The `MAX_CV_FILE_SIZE_BYTES` and `OCR_SUFFICIENCY_THRESHOLD` values are resolved
through a safe-fallback helper (same shape as `resolve_cooling_period`): an
absent, non-numeric or non-positive value falls back to the documented default
rather than failing startup. No key's absence blocks local development and no AWS
key exists.

## Sequence / Data Flow

### Upload → parse request → background processing → status callback

```mermaid
sequenceDiagram
    participant FE as Frontend (Candidate)
    participant CAPI as candidate-service router (+require_role Candidate)
    participant CVS as CvService
    participant OS as Object_Storage_Interface
    participant AIC as AiMatchingClient
    participant AM as ai-matching-service (parse router + worker)
    participant CDB as candidate DB

    FE->>CAPI: POST /candidates/me/cv {file}
    CAPI->>CVS: upload(session, file)
    CVS->>CVS: validate type/size/non-empty (R2); own-record check (R1,R10)
    alt invalid or not owner / wrong role / no session
        CVS-->>CAPI: 422 / 403 / 401 (nothing stored, existing CV unchanged)
    else valid owning Candidate
        CVS->>OS: put(Original_File)
        CVS->>CDB: INSERT CvVersion(Uploaded) [+ CvDocument if first] + 1 timeline entry (atomic)
        CVS->>OS: presigned_url(ref, ttl)
        CVS->>AIC: request_parse(cv_version_id, attempt, file_url, callback_url)  (timeout <= 30s)
        alt ai-matching unavailable / timeout
            AIC-->>CVS: AiMatchingUnavailableError
            CVS->>CDB: Parse_Status -> Failed (Original_File + metadata preserved) + 1 timeline entry
            CVS-->>CAPI: 201 (version Failed)
        else accepted
            AM-->>AIC: 202 { Parsing }
            CVS->>CDB: Uploaded -> Parsing + 1 timeline entry
            CVS-->>CAPI: 201 (version Parsing)
        end
    end

    Note over AM: worker dequeues job, fetches file via presigned URL,<br/>Raw_Extraction (OCR fallback if below threshold),<br/>Structured_Extraction via Model_Client_Interface (grounded),<br/>idempotent by (cv_version_id, attempt)
    AM->>CAPI: POST /internal/cv-versions/{id}/parse-status { Parsed | Failed }  (idempotent)
    CAPI->>CVS: apply_reported_status(version_id, attempt, status)
    CVS->>CDB: Parsing -> Parsed (or Failed) + 1 timeline entry  (no-op if already applied)
```

### Review, correct and confirm (promotion to Confirmed_CV_Facts)

```mermaid
sequenceDiagram
    participant FE as Frontend (Candidate)
    participant CAPI as candidate-service router
    participant CVS as CvService
    participant AIC as AiMatchingClient
    participant AM as ai-matching-service
    participant CDB as candidate DB

    FE->>CAPI: GET /candidates/me/cv/versions/{id}/extraction   (status must be Parsed)
    CAPI->>CVS: read_extraction(session, id)   (own-record check)
    CVS->>AIC: get_structured_extraction(cv_version_id)
    AIC->>AM: GET extraction
    AM-->>CVS: fields + confidence + provenance
    CVS-->>FE: StructuredExtractionSelf

    FE->>CAPI: POST /candidates/me/cv/versions/{id}/confirm {values, corrections}
    CAPI->>CVS: confirm(session, id, corrections)   (own-record check)
    alt status != Parsed
        CVS-->>FE: 409 conflict (names current status; status + facts unchanged)
    else not owner
        CVS-->>FE: 403 forbidden (status + facts unchanged)
    else Parsed + owner
        CVS->>CDB: Parsed -> Confirmed: INSERT ConfirmedCvFacts + 1 timeline entry (atomic; both or neither)
        CVS-->>FE: 200 (version Confirmed)
        Note over CVS,CDB: Confirmed facts become the record's current CV-derived facts,<br/>superseding any prior Confirmed version (R9.4, R9.5)
    end
```

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all
valid executions of a system — essentially, a formal statement about what the
system should do. Properties serve as the bridge between human-readable
specifications and machine-verifiable correctness guarantees.*

The properties below were derived from the acceptance-criteria prework and
consolidated to remove redundancy. They target the parts with meaningful input
variation: validation, the parse-status state machine, the current-version and
current-facts rules, the eligibility invariant, grounding/extraction, idempotency,
failure behavior, atomic timeline writes, access control and file-serve gating.
Architecture rules ("no cross-service DB access", "no sixth microservice", "no AWS
provisioned"), the config-selected seams, the enum shape, auth-before-authz
ordering, "no internal address exposed", and all frontend behavior are covered by
smoke, integration, contract and component tests in the Testing Strategy, since
they do not express a useful "for all inputs" statement.

### Property 1: Upload by the owning Candidate creates one current version with an atomic timeline entry

*For any* Candidate session whose `Account_Identifier` is linked to the target
`Candidate_Record` and *any* valid CV file, upload stores the `Original_File`
through the `Object_Storage_Interface`, creates exactly one new `CV_Version` with
`Parse_Status` `Uploaded`, records upload metadata equal to the file's name, type,
size and an upload timestamp, sets it as the current version (creating the
`CV_Document` on first upload), and appends exactly one upload timeline entry —
such that the version and its entry are both persisted or neither is.

**Validates: Requirements 1.1, 1.2, 1.6, 1.7, 9.1**

### Property 2: File validation accepts only PDF/DOCX within the size bound and otherwise mutates nothing

*For any* uploaded file, it is accepted iff its detected type is PDF or DOCX, its
size is greater than zero and not greater than the `Maximum_File_Size`; otherwise
it is rejected with a validation error naming the violated rule (and, for the size
rule, the applicable `Maximum_File_Size`), no `Original_File` is stored, no
`CV_Version` is created, and every existing `CV_Document`, `CV_Version` and
`Confirmed_CV_Facts` is left unchanged.

**Validates: Requirements 2.1, 2.3, 2.4, 2.5, 2.6**

### Property 3: Maximum file size resolves to a positive bound with a safe default

*For any* configured `MAX_CV_FILE_SIZE_BYTES` value, the resolved
`Maximum_File_Size` equals that value when it is a positive number and equals the
documented positive default when the value is absent, non-numeric or non-positive.

**Validates: Requirements 2.2**

### Property 4: Exactly one current version per document across all histories

*For any* sequence of uploads and re-uploads on a `Candidate_Record`, the
`CV_Document` records exactly one current `CV_Version` at every point once it has
at least one version, and the current version is the most recently uploaded one.

**Validates: Requirements 3.2, 9.1**

### Property 5: Only the permitted parse-status transitions are applied; rejections change nothing

*For any* `(from, to)` `Parse_Status` pair, the transition is applied iff the pair
is one of the six permitted transitions (`Uploaded→Parsing`, `Parsing→Parsed`,
`Parsing→Failed`, `Parsed→Confirmed`, `Failed→Parsing`, `Parsed→Parsing`); every
other requested transition is rejected, leaves the `Parse_Status` unchanged, and
appends no timeline entry.

**Validates: Requirements 6.1, 6.2, 6.3**

### Property 6: Every applied parse-status transition appends exactly one timeline entry

*For any* applied `Parse_Status` transition — including a transition to `Failed`
and the re-upload current-version change — exactly one `Candidate_Timeline` entry
is appended capturing the originating status, the resulting status (in the nullable
parse-status columns), the acting actor identifier and the timestamp.

**Validates: Requirements 6.4, 8.6, 9.6**

### Property 7: Confirmed is the only status under which a version has (and makes eligible) its facts

*For any* `CV_Version`, it has `Confirmed_CV_Facts` and is eligible for later search
and matching iff its `Parse_Status` is `Confirmed`; while its status is `Uploaded`,
`Parsing` or `Failed` it has no `Confirmed_CV_Facts` and nothing it produced is
eligible, and a newly created current version has no facts until it reaches
`Confirmed`.

**Validates: Requirements 6.6, 6.7, 7.8, 8.5, 9.3**

### Property 8: Reviewing a Parsed version returns every field with value, confidence and provenance

*For any* `CV_Version` whose `Parse_Status` is `Parsed` and whose
`Candidate_Record` is linked to the requesting session, the review payload returns
every `Extracted_Field` together with its value, its `Field_Confidence` and its
`Field_Provenance`.

**Validates: Requirements 7.1**

### Property 9: Confirmation persists confirmed facts (with corrections) atomically and only from Parsed by the owner

*For any* `CV_Version` whose `Parse_Status` is `Parsed`, an explicit confirmation
by a session linked to that version's `Candidate_Record` persists the confirmed
values including any retained corrections as the `Confirmed_CV_Facts`, sets the
status to `Confirmed`, and appends exactly one confirmation timeline entry — both
or neither; a confirmation whose status is not `Parsed` is rejected with a conflict
naming the current status, and a confirmation or correction by a session not linked
to the record is rejected with a forbidden result — each leaving the `Parse_Status`
and `Confirmed_CV_Facts` unchanged.

**Validates: Requirements 7.1, 7.2, 7.3, 7.5, 7.6, 7.7**

### Property 10: Confirmed facts are never created or altered without an explicit confirmation

*For any* sequence of operations that contains no explicit Candidate confirmation,
no `Confirmed_CV_Facts` is ever created or altered for any `CV_Version`.

**Validates: Requirements 3.4, 7.4**

### Property 11: The record's current CV-derived facts follow the most recent Confirmed version

*For any* history of `CV_Version`s on a `Candidate_Record`, the record's current
CV-derived facts are the `Confirmed_CV_Facts` of the most recent previously
`Confirmed` version while a newer current version has not yet reached `Confirmed`,
and become the newer version's facts (superseding the prior) the moment that
current version reaches `Confirmed`; every prior version, its `Original_File`,
metadata and any `Confirmed_CV_Facts` remain unchanged throughout.

**Validates: Requirements 9.2, 9.4, 9.5**

### Property 12: Extraction is grounded — every structured field is traceable to the raw text

*For any* `Raw_Extraction` and the `Structured_Extraction` produced from it, every
`Extracted_Field` carries a value, a `Field_Confidence` and a `Field_Provenance`
whose span is a valid, present span of the `Raw_Extraction`; a draft field without
a valid provenance span is excluded, so no field value is fabricated.

**Validates: Requirements 4.4, 4.5**

### Property 13: Raw extraction is produced, preserves multilingual text, and uses OCR fallback below threshold

*For any* supported `Original_File`, processing a `Parse_Job` produces a
`Raw_Extraction` that preserves the document's English, Arabic or Hebrew text; and
*for any* document whose direct text extraction is below the configured sufficiency
threshold, `OCR_Fallback` is applied to produce the `Raw_Extraction`.

**Validates: Requirements 4.1, 4.2, 4.3**

### Property 14: Parse processing is idempotent per CV version

*For any* `Parse_Job` for a `CV_Version` processed one or more times (including
retries), exactly one `Raw_Extraction` and one `Structured_Extraction` exist for
that `CV_Version` and no duplicate `Confirmed_CV_Facts` is produced.

**Validates: Requirements 5.4, 8.4**

### Property 15: A new Uploaded version triggers exactly one accepted, enqueued parse request, and status flows back

*For any* `CV_Version` created with `Parse_Status` `Uploaded` (or retried from
`Failed`), `candidate-service` issues exactly one parse request through the typed
client; when accepted, `ai-matching-service` enqueues exactly one `Parse_Job` and
returns an accepted status; and the terminal `Parse_Status` reported back through
the idempotent callback becomes the version's observable status, with a repeated
callback for an already-applied `(CV_Version, Parse_Status)` a no-op.

**Validates: Requirements 5.1, 5.2, 5.5, 8.3**

### Property 16: Parse unavailability or a corrupt file yields Failed while preserving the original file

*For any* parse request that times out, errors or is otherwise unavailable, and
*for any* `Original_File` the worker cannot read, the `CV_Version`'s `Parse_Status`
becomes `Failed`, its `Original_File` and upload metadata are preserved unchanged,
the version has no `Confirmed_CV_Facts`, and the owning Candidate may retry,
transitioning `Failed→Parsing` and dispatching a new `Parse_Job` for the same
`CV_Version`.

**Validates: Requirements 5.6, 8.1, 8.2, 8.3, 8.5**

### Property 17: Access to any CV data is owner-only for Candidates and unrestricted for HL_Admin, server-side

*For any* two distinct `Account_Identifier`s, a `Candidate` session reached at the
service layer — independently of any router check — may read the `CV_Document`,
`CV_Version`, `Parse_Status`, `Structured_Extraction` view and `Confirmed_CV_Facts`
of the record linked to its own `Account_Identifier` and is rejected with a
forbidden result when requesting or acting on data belonging to a different record
(that data left unchanged and unreturned), while an `HL_Admin` session is returned
that data regardless of the owning `Account_Identifier`.

**Validates: Requirements 1.3, 1.4, 6.5, 7.6, 10.1, 10.2, 10.3, 10.4, 10.8**

### Property 18: The Original_File is served only through a time-limited URL granted after the access check

*For any* request to access an `Original_File`, a presigned-style URL is produced
iff the row-level ownership rule (Candidate) or the HL_Admin rule passes, the URL
is time-limited to the configured TTL, and no internal object-store address is
returned; otherwise access is refused and no URL is produced.

**Validates: Requirements 10.5**

## Error Handling

All API errors share the spec-2 envelope so the frontend can branch consistently:

```json
{ "error": { "code": "string", "message": "i18n-safe string", "field": "optional" } }
```

- **401 vs 403.** 401 means "not authenticated" (no session, or the identity
  dependency could not establish one); 403 means "authenticated but not
  permitted" (wrong role, or not the record owner). `require_role` depends on
  `get_current_session`, so an unauthenticated request can never surface as 403
  (auth-before-authz, Requirements 1.5, 10.7).
- **Dependency unavailable.** A parse-request timeout (≤ 30 s), transport error or
  non-success from `ai-matching-service` raises `AiMatchingUnavailableError`;
  `CvService` sets the version to `Failed`, preserving the `Original_File` and
  metadata (Requirements 5.6, 8.2). No internal address appears in any frontend
  response (3.6, 5.8).
- **Privacy.** Candidate-facing responses use the self schemas; the HL_Admin
  schemas are separate shapes, never one shape with fields blanked out (10.6).

| Situation | Detection | Response | Requirement |
|-----------|-----------|----------|-------------|
| Upload wrong type / oversize / zero bytes | service validation | 422 naming the violated rule (size carries the max); nothing stored; existing CV unchanged | 2.1, 2.3, 2.4, 2.5, 2.6 |
| Upload by non-owner account | service row-level rule | 403 forbidden; nothing stored | 1.3 |
| Upload by non-Candidate role | require_role + service check | 403 forbidden; nothing stored | 1.4 |
| Upload / CV request with no session | get_current_session | 401; nothing stored/returned | 1.5, 10.7 |
| Parse-status transition not permitted | `ParseStatusMachine.transition` | 409 not-permitted; status unchanged; no timeline entry | 6.3 |
| Parse request times out / errors / unreachable | `AiMatchingClient` → `AiMatchingUnavailableError` | version → `Failed`; `Original_File` + metadata preserved | 5.6, 8.2 |
| Corrupt / unreadable `Original_File` | worker failed outcome → callback | version → `Failed`; `Original_File` preserved | 8.1, 8.2 |
| Duplicate parse processing / repeated callback | idempotency key `(cv_version, attempt)` / `(cv_version, status)` | no-op; no duplicate artifact/facts | 5.4, 8.4 |
| Review requested when status != `Parsed` | status guard | 409 conflict naming the current status | 7.1, 7.5 |
| Confirm when status != `Parsed` | status guard | 409 conflict naming current status; status + facts unchanged | 7.5 |
| Confirm / correct by non-owner | service row-level rule | 403 forbidden; status + facts unchanged | 7.6 |
| Candidate requests another's CV data | service row-level rule | 403 forbidden; not returned | 10.3 |
| File access before ownership/admin check passes | `CvService.file_access` gate | refused; no URL produced | 10.5 |
| Internal AI / object-store address in a response | fixed error strings; schema boundary | address never embedded | 3.6, 5.8 |

The frontend maps 401 → clear session + sign-in, 403 → not-authorized view, 409 →
a state-conflict message, and the `Failed` status → a retry affordance.

## Testing Strategy

Per-service commands, run from each affected service's directory
(`backend/services/candidate-service/` and
`backend/services/ai-matching-service/`): `uv run ruff check .`,
`uv run ruff format --check .`, `uv run mypy .`, `uv run pytest`. Frontend (from
`frontend/`): `npm run lint && npm run format:check && npm run typecheck &&
npm run test && npm run build`. A cross-service change also runs the contract and
integration tests below.

**Unit tests (no database).**
- `ParseStatusMachine`: permitted-set membership, rejection returns unchanged,
  `Confirmed` reachable only from `Parsed`.
- File validation: type/size/zero-byte branches, offending-rule reporting, the
  size error carrying the applicable maximum.
- `Maximum_File_Size` and `OCR_SUFFICIENCY_THRESHOLD` safe-fallback resolution for
  absent/non-numeric/non-positive config.
- Grounding check: `Extracted_Field`s with out-of-range provenance spans are
  excluded.
- Current-facts resolution rule over synthetic version histories.
- Row-level ownership rule and HL_Admin branch with a fake session and in-memory
  records.

**Property-based tests.** The library is **Hypothesis** (MPL-2.0). Each Correctness
Property is implemented by a **single** property-based test configured to run **at
least 100 iterations** (`@settings(max_examples=100)`), using an injected clock,
fake `Object_Storage_Interface`, fake `Background_Queue_Interface`, stub
`Model_Client_Interface`, and stubbed `AiMatchingClient` / `StatusCallbackClient`.
Each test carries a comment tag of the form
`# Feature: cv-upload-and-parsing, Property {n}: {property text}`. Pure properties
(2, 3, 5, 12, 13) run without a database; persistence-spanning invariants (1, 4, 6,
7, 8, 9, 10, 11, 14, 15, 16, 17, 18) run as marked `integration` property tests
against a transactional test database and are skipped when `DATABASE_URL` is unset,
following the existing `requires_db` pattern in each service's `tests/conftest.py`.

**Integration tests (marked `integration`, skipped when `DATABASE_URL` unset).**
- End-to-end within `candidate-service` against the ASGI app via
  `httpx.AsyncClient` with the `AiMatchingClient` and `Object_Storage_Interface`
  stubbed/faked: upload → `Parsing` → status callback `Parsed` → review → confirm →
  `Confirmed`; upload → parse unavailable → `Failed` → retry → `Parsing`;
  re-upload preserving prior versions and current-facts resolution.
- Within `ai-matching-service`: parse-request accepted → enqueue → worker produces
  `Raw_Extraction` (direct and OCR-fallback paths) and a grounded
  `Structured_Extraction` → idempotent reprocessing produces no duplicates.
- RBAC matrix: 401 vs 403 vs 404 across self, admin and internal endpoints,
  including auth-before-authz ordering; the `file` endpoint refuses before the
  ownership/admin check passes.

**Contract tests (AGENTS.md cross-service rule).** Because this is a multi-service
design, each typed client is verified against the peer's **published REST/OpenAPI
contract** with the peer **stubbed** (a fixture responding per the contract plus
fault fixtures for timeout, error status and connection failure):
- `candidate-service`'s `AiMatchingClient`: confirms the parse request shape and
  the accepted response; the configured timeout ≤ 30 s is honored and a slow
  response raises `AiMatchingUnavailableError`; the `Structured_Extraction` fetch
  returns fields with confidence + provenance; the internal `ai-matching-service`
  address never appears in any value returned toward the frontend
  (Requirements 3.5, 5.1, 5.6, 5.8).
- `ai-matching-service`'s `StatusCallbackClient`: the callback body shape, and that
  a repeated callback for the same `(CV_Version, Parse_Status)` is tolerated
  idempotently by the `candidate-service` handler (Requirements 5.4, 5.5).

**Frontend (Vitest + Testing Library).** Component tests for the upload control
(submits to the single API origin), the localized type/size validation message,
the `Parse_Status` display across all five states, the review/correct/confirm view
(fields with confidence + provenance, explicit confirm), and the `Failed` state
(localized message + retry). All user-facing strings go through i18n keys present
in `en.json`, `ar.json` and `he.json`; layouts are verified under RTL
(`dir="rtl"`); the frontend performs no authoritative access gate
(Requirements 12.1–12.8).

**Smoke / structural tests.** The `ParseStatus` enum equals exactly the five
values (6.1); `candidate-service` imports no `ai-matching-service` model and
reaches artifacts only through `app/clients/ai_matching.py` (3.5); the parsing
worker lives in `ai-matching-service/app/worker/` and no sixth service exists
(5.3); object storage, the queue and the model are reached only through their
interfaces resolved from config (4.6, 5.7, 11.1); every interface-selecting key is
documented in the owning service's `.env.example` with a non-secret placeholder
and no secret is committed (11.5); `AI_MATCHING_CLIENT_TIMEOUT_SECONDS` is ≤ 30;
self vs admin CV schemas are distinct shapes (10.6); `ai-matching-service` has no
code path that writes `Confirmed_CV_Facts` (3.3, 4.7).

**No AWS present.** The entire CV suite — unit, property, integration, contract,
frontend and smoke — runs and passes with no AWS credentials or environment and
with both peers stubbed: the local `Object_Storage_Interface`,
`Background_Queue_Interface` and `Model_Client_Interface` implementations are used
throughout. No AWS resource, S3 bucket, SQS queue, Bedrock model or Terraform is
created or contacted (Requirements 11.2, 11.3, 11.4, 11.6).

## Requirements Traceability

| Requirement | Design element(s) |
|-------------|-------------------|
| 1.1 | CvService.upload; CvVersion(Uploaded); Property 1 |
| 1.2 | CvService.upload creates CvDocument + current marker; Property 1 |
| 1.3 | service row-level ownership rule; Property 17 |
| 1.4 | require_role(Candidate) + service check; Property 17 |
| 1.5 | get_current_session 401; auth-before-authz; Error Handling; integration RBAC |
| 1.6 | CvVersion upload-metadata columns; Property 1 |
| 1.7 | atomic CvVersion + one timeline entry via TimelineService; Property 1 |
| 1.8 | OBJECT_STORE_* config; no internal address in responses; smoke/integration |
| 2.1 | file-type validation; Property 2 |
| 2.2 | MAX_CV_FILE_SIZE_BYTES safe-fallback resolution; Property 3 |
| 2.3 | file-type rejection; Property 2 |
| 2.4 | file-size rejection naming the max; Property 2 |
| 2.5 | zero-byte rejection; Property 2 |
| 2.6 | rejection mutates nothing; Property 2 |
| 3.1 | candidate-service CV models own ref/metadata/status/confirmation/facts; smoke |
| 3.2 | CvDocument.current_version_id invariant; Property 4 |
| 3.3 | artifacts fetched via client, never canonical; smoke/integration |
| 3.4 | ConfirmedCvFacts only on confirm; Property 10 |
| 3.5 | AiMatchingClient; no direct AI DB access; contract + smoke tests |
| 3.6 | fixed error strings + schema boundary; Error Handling; integration |
| 4.1 | worker Raw_Extraction via pypdfium2/python-docx; Property 13 |
| 4.2 | OCR_Fallback below OCR_SUFFICIENCY_THRESHOLD (Tesseract); Property 13 |
| 4.3 | multilingual EN/AR/HE text preserved; Property 13 |
| 4.4 | ExtractedField value/confidence/provenance; Property 12 |
| 4.5 | grounding (valid provenance span required); Property 12 |
| 4.6 | Model_Client_Interface resolved from config; smoke |
| 4.7 | artifacts never promoted; no canonical-write path in ai-matching; smoke/integration |
| 5.1 | CvService requests parse via AiMatchingClient; Property 15 |
| 5.2 | ParseJobService enqueue + 202; Property 15 |
| 5.3 | worker in ai-matching-service/app/worker; no sixth service; smoke |
| 5.4 | (cv_version, attempt) idempotency; idempotent callback; Property 14 |
| 5.5 | StatusCallbackClient reports terminal status; Property 15; contract test |
| 5.6 | AiMatchingClient timeout ≤ 30s → Failed, file preserved; Property 16 |
| 5.7 | Background_Queue_Interface from config; smoke |
| 5.8 | AI base URL from config, never exposed; contract + smoke |
| 6.1 | ParseStatus enum (five values); Property 5; structural test |
| 6.2 | ParseStatusMachine.PERMITTED; Property 5 |
| 6.3 | rejected transition leaves status + no timeline; Property 5 |
| 6.4 | timeline entry on applied transition (parse-status columns); Property 6 |
| 6.5 | owner reads current status; Property 17 |
| 6.6 | no facts while Uploaded/Parsing/Failed; Property 7 |
| 6.7 | Confirmed is the only status with facts/eligibility; Property 7 |
| 7.1 | read_extraction returns fields+confidence+provenance; Properties 8, 9 |
| 7.2 | corrections retained on CvVersion; Property 9 |
| 7.3 | confirm persists ConfirmedCvFacts incl. corrections + sets Confirmed; Property 9 |
| 7.4 | no facts without explicit confirm; Property 10 |
| 7.5 | confirm state guard (conflict naming status); Property 9 |
| 7.6 | confirm/correct ownership check; Properties 9, 17 |
| 7.7 | atomic facts + one timeline entry; Property 9 |
| 7.8 | Confirmed facts eligible for later work; Property 7 |
| 8.1 | corrupt/unreadable → Failed; Property 16 |
| 8.2 | Original_File + metadata preserved on Failed; Property 16 |
| 8.3 | retry Failed→Parsing + new Parse_Job; Properties 15, 16 |
| 8.4 | idempotent retry, no duplicates; Property 14 |
| 8.5 | Failed version has no facts/eligibility; Properties 7, 16 |
| 8.6 | timeline entry on transition to Failed; Property 6 |
| 9.1 | re-upload creates new current version; Properties 1, 4 |
| 9.2 | prior versions/files/facts preserved; Property 11 |
| 9.3 | new version needs confirmation before facts; Property 7 |
| 9.4 | current-facts = most recent Confirmed until newer Confirmed; Property 11 |
| 9.5 | current version Confirmed supersedes prior; Property 11 |
| 9.6 | re-upload timeline entry; Property 6 |
| 10.1 | router role dep + service row rule; Property 17 |
| 10.2 | candidate row rule returns own only; Property 17 |
| 10.3 | candidate on another's data forbidden; Property 17 |
| 10.4 | HL_Admin returns regardless of owner; Property 17 |
| 10.5 | file_access gate + time-limited presigned-style URL; Property 18 |
| 10.6 | separate self vs admin CV schemas; smoke/structural |
| 10.7 | no session → 401 before role check; Error Handling; integration RBAC |
| 10.8 | server-side enforcement independent of frontend; Property 17 |
| 11.1 | three config-selected interfaces; smoke |
| 11.2 | local impls run without AWS; full suite with no AWS |
| 11.3 | no AWS resource provisioned; structural |
| 11.4 | cloud impl by config only; interface-level tests + phase-4 verification |
| 11.5 | keys documented in each .env.example; smoke |
| 11.6 | same observable behavior at the interface boundary; integration |
| 12.1 | frontend upload control → single API origin; component test |
| 12.2 | localized type/size rejection message; component test |
| 12.3 | Parse_Status display across five states; component test |
| 12.4 | review/correct/confirm UI (confidence + provenance); component test |
| 12.5 | Failed message + retry action; component test |
| 12.6 | i18n keys EN/AR/HE, no hard-coded strings; smoke/lint |
| 12.7 | RTL rendering for AR/HE; component test under dir=rtl |
| 12.8 | relies on server-side authz; covered by Property 17; frontend no authoritative gate |
