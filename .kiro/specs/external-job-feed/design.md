# Design Document

**Status:** approved (2026-12-05)

## Overview

External Job Feed adds a company/source catalogue, a daily read-normalize-dedupe
pipeline and an HL_Admin review queue to **job-service**, and a single
Normalization endpoint to **ai-matching-service**. Nothing an Adapter reads is
ever visible to a Candidate, a Referrer or the public board until an HL_Admin
approves it; approval creates an ordinary `HL_Posted` Job through the existing
`JobService.create` path, so matching, browsing and the public board need no
code change (Requirements 16, 19).

The feature is local-first (Requirement 26): it runs under Docker Compose with
the `fixture` Provider and the deterministic `StubModelClient`-style local
Normalization implementation, with no AWS account and no scheduler. The only
thing a later infrastructure spec (12, `infra-baseline`) needs to add is one
scheduled command, following the same pattern already used for
`expiry-sweep-run` (job-service) and `sweep-run` (application-service):
`python -m app.cli run-external-job-ingestion` under a PostgreSQL advisory lock,
run every `EXTERNAL_JOB_INGESTION_INTERVAL_HOURS` (default 20h, as a cron
schedule infra-baseline chooses later). This design defines that CLI command and
its lock key now; it defines no scheduler, no cloud resource and no change to
`infra-baseline`'s own files.

**Decisions made here, and why:**

- **No new microservice.** job-service already owns Jobs, their creation rules,
  their transition table and their Alembic history (`structure.md`); the feed is
  a new set of tables and services inside it, exactly as `admin-dashboard`,
  `threads` and `public-job-board` added capability to existing services without
  a new one.
- **Adapters are a `Protocol` plus a fixed registry dict**, not a plugin system
  or a database-configured strategy, because Requirement 2.4/3.7 requires the
  Provider_Allowlist to be *in code* — adding a Provider is a one-file,
  one-registry-entry change, mirroring how `build_expiry_trigger` and
  `build_model_client` already select an implementation by a fixed string.
- **Ingestion is a single pure orchestration function `run_external_job_ingestion`**,
  called by three triggers (CLI, manual admin endpoint, future scheduler) exactly
  as `ExpiryService.run_once` is called by `LocalIntervalExpiryTrigger`,
  `ManualExpiryTrigger` and (later) `expiry-sweep-run`. The run-lock reuses
  `app/services/run_lock.py` verbatim (new key, same helper).
- **Identity, dedupe and change detection are deterministic, not AI-assisted**
  (Requirement 9.3): a database uniqueness constraint on `(source_id,
  provider_job_key)` is the mechanism, matching how `JobStatusHistory` and
  `job_edit_audit` already use append-only tables plus unique constraints rather
  than any fuzzy matching for anything that must be exact.
- **Normalization is one new internal endpoint on ai-matching-service**,
  authenticated like job-service's `/internal/v1/jobs*` (an `X-Internal-Api-Key`
  header, constant-time compare, one key per receiving contract), and implemented behind the
  existing `ModelClient` protocol pattern: a new `extract_job(...)` capability
  added to the `ModelClient` Protocol (`app/services/model_client.py`), with a
  deterministic `StubModelClient` implementation reusing the existing `ground`
  helper's "value must be a traceable span of the source text" rule, generalized
  from CV fields to job fields. No second model-client abstraction is invented.
- **Review queue, Duplicate_Flag and Material_Change detection are deterministic
  comparisons in job-service**, not AI similarity (Requirement 9.3, 12), using
  trigram similarity (`pg_trgm`, already available since PostgreSQL ships it and
  no new extension beyond `pgvector` is otherwise used by this service) for the
  one fuzzy signal the requirements explicitly allow (description similarity,
  Requirement 12.2/12.3).

## Architecture

```mermaid
graph TD
    subgraph Triggers
        CLI[CLI: run-external-job-ingestion]
        Manual[Admin manual-trigger endpoint]
        Sched[infra-baseline scheduler [future, out of scope]]
    end
    CLI --> Lock[run_locked EXTERNAL_JOB_INGESTION_LOCK_KEY]
    Manual --> Lock
    Sched -. future .-> Lock
    Lock --> Run[run_external_job_ingestion]

    Run --> Sources[(enabled Sources due for a read)]
    Sources --> Adapter[ExternalJobSourceAdapter.fetch_open_jobs]
    Adapter -->|SSRF-safe HttpFetcher| Provider[(Greenhouse / fixture / ...)]
    Adapter --> ESJ[list of ExternalSourceJob]
    ESJ --> Identity[Identity + dedupe:\nexternal_job upsert by\n(source_id, provider_job_key)]
    Identity --> Changed{content changed\nvs current version?}
    Changed -->|no| NoOp[touch last_seen only]
    Changed -->|yes| Version[new ExternalJobVersion\nNormalization_Status=Pending]
    Version --> Norm[AI_Matching_Service\nPOST /internal/v1/jobs/normalize]
    Norm --> NormalizedJob[NormalizedJob + evidence + warnings]
    NormalizedJob --> Material{Material_Change vs\nlast decided version?}
    Material -->|no, and was decided| CopyDecision[copy last decision,\nno Review_Item]
    Material -->|yes, or new| Dedupe[Duplicate_Flag comparison\nvs other ExternalJobs + Jobs]
    Dedupe --> ReviewQueue[(Review_Queue:\nReview_Status=Pending_Review)]
    ReviewQueue --> Decision{HL_Admin decision}
    Decision -->|approve| JobCreate[JobService.create\nsource=HL_Posted]
    Decision -->|reject| Rejected[Review_Status=Rejected]
    JobCreate --> JobTable[(job table)]
    JobTable --> Contract[Job_Read_Contract v1\n/internal/v1/jobs*]
    Contract --> Matching[ai-matching-service\nmatching-and-scoring,\nunchanged]
    Contract --> Board[public-job-board,\ncandidate browsing,\nunchanged]

    Presence[Presence sweep:\nMissing -> Expired,\nclosing date passed] --> JobTable
```

Everything left of `ReviewQueue` is new, owned by job-service except the single
Normalization call. Everything right of `JobCreate` is the existing Job model,
`JobService`, `job_transitions`, `JobContractRead` and the matching/browsing
paths — none of it changes.

## Components and Interfaces

All new job-service code lives under `backend/services/job-service/app/`,
following the existing per-layer split (`models/`, `schemas/`, `services/`,
`api/`, `clients/`, `adapters/` — new). All new ai-matching-service code is one
endpoint, one schema module and one `ModelClient` method addition.

### Provider adapters (job-service)

- **Responsibility:** turn one Provider's response into Provider-independent
  `ExternalSourceJob` records; own every Provider-specific detail (Requirement 3).
- **Location:** `app/adapters/base.py` (protocol + registry), `app/adapters/greenhouse.py`,
  `app/adapters/fixture.py`. `lever.py`, `ashby.py`, `workable.py`,
  `structured_page.py` are added later, each a new file plus one registry entry
  (Requirement 3.7); this feature ships only `greenhouse` and `fixture`.
- **Interface:**

```python
# app/adapters/base.py
class ExternalSourceJob(NamedTuple):
    provider_job_id: str | None
    title: str
    location_text: str
    source_content: str          # provider's raw text/structured fields, concatenated for storage
    canonical_source_url: str
    apply_url: str | None
    posted_at: date | None
    updated_at: date | None

class MalformedRecord(NamedTuple):
    reason: str                  # "missing_title" | "missing_canonical_url"

class FetchResult(NamedTuple):
    jobs: list[ExternalSourceJob]
    malformed: list[MalformedRecord]

class ExternalJobSourceAdapter(Protocol):
    async def fetch_open_jobs(self, source_config: SourceConfig, *, fetcher: SafeFetcher) -> FetchResult: ...

# Provider_Allowlist: Provider value -> Adapter instance. Adding a Provider
# requires a code change here, never a setting or a database row (2.4, 3.7).
ADAPTERS: Mapping[Provider, ExternalJobSourceAdapter] = {
    Provider.GREENHOUSE: GreenhouseAdapter(),
    Provider.FIXTURE: FixtureAdapter(),  # registered only; still gated to APP_ENV=dev at read time (2.7)
}
```

- **Depends on:** `SafeFetcher` (below) for every outbound HTTP call; no Adapter
  opens its own `httpx.AsyncClient`, so the SSRF and politeness rules
  (Requirement 4) cannot be bypassed by a new Adapter.

### Safe fetching (job-service)

- **Responsibility:** the one place that makes an HTTP request to a Provider:
  URL/scheme/host validation, DNS-resolved private-address blocking, redirect
  re-validation (max 3 hops), timeout, response-size cap, per-source request and
  job caps, serialized-per-host dispatch, retry on timeout/connection/5xx,
  429/503 `Retry-After` handling, robots.txt check for `structured_page`
  (Requirement 4).
- **Location:** `app/services/safe_fetch.py`.
- **Interface:**

```python
@dataclass(frozen=True)
class FetchLimits:
    timeout_seconds: float = 10.0        # settings-configurable, <= 30
    max_response_bytes: int = 5_000_000
    max_requests_per_source: int = 20
    max_jobs_per_source: int = 2_000
    max_redirects: int = 3
    rate_limit_budget_seconds: float = 300.0

class UrlBlocked(Exception):
    """Refused by Requirement 4.2/4.3/4.4: not http(s), has credentials, or
    resolves to a non-public address."""

class SafeFetcher(Protocol):
    async def get(self, url: str, *, host_lock: "HostLock") -> SafeResponse: ...

class HttpSafeFetcher:
    def __init__(self, limits: FetchLimits, user_agent: str) -> None: ...
    async def get(self, url: str, *, host_lock: HostLock) -> SafeResponse: ...
    # Raises UrlBlocked, RateLimited(retry_after), AccessDenied, ResponseTooLarge,
    # or returns SafeResponse(status, body: bytes, final_url: str).

class HostLock:
    """One outstanding request per Provider host at a time (Requirement 4.6);
    a process-local asyncio.Lock keyed by host, held for the GET's duration."""
```

`UrlBlocked` is raised for the Source's own configured URL (checked once per
Source_Run before any request) and again for every redirect target, so a
Source approved today cannot be repointed at a private address later without a
new approval cycle (Requirement 1.3: editing a Source's configuration un-Enables
it).

### Ingestion pipeline (job-service)

- **Responsibility:** orchestrate one Ingestion_Run: pick due Sources, call their
  Adapter, upsert External_Jobs/Versions, call Normalization, run dedupe and
  Material_Change detection, update the Review_Queue, update Presence,
  fault-isolate per Source, write Source_Run/Ingestion_Run records
  (Requirements 5, 7, 9, 13, 14).
- **Location:** `app/services/ingestion.py` (orchestration), `app/services/identity_dedupe.py`
  (Requirement 9), `app/services/normalization_client.py` (the typed client,
  Requirement 10.1/22.1), `app/services/duplicate_detection.py` (Requirement 12),
  `app/services/material_change.py` (Requirement 13), `app/services/presence.py`
  (Requirement 14).
- **Interface:**

```python
@dataclass(frozen=True)
class IngestionRunResult:
    run_id: uuid.UUID
    outcome: Literal["succeeded", "partial", "failed"]
    sources_read: int
    sources_failed: int
    sources_skipped: int
    jobs_fetched: int
    jobs_new: int
    jobs_changed: int
    jobs_unchanged: int
    jobs_pending_review: int
    jobs_missing: int
    jobs_expired: int

class IngestionService:
    def __init__(self, sessionmaker, clock: Clock, settings: ExternalJobSettings,
                 normalization: NormalizationClient, adapters: Mapping[Provider, ExternalJobSourceAdapter]) -> None: ...

    async def run_external_job_ingestion(
        self, *, trigger: Literal["scheduled", "manual"], actor_id: uuid.UUID | None,
        source_id: uuid.UUID | None = None,
    ) -> IngestionRunResult:
        """One Ingestion_Run. ``source_id`` restricts it to one Source (Requirement 6.1/6.2).
        Each Source's work commits in its own transaction (NFR 2.3); a failure in
        one Source rolls back only that Source's changes and continues with the
        next (Requirement 7.4, 7.7)."""
```

This is the one function every trigger calls, matching the
`ExpiryService.run_once` / `build_expiry_trigger` pattern: the CLI
(`app/cli.py`, new subcommand `run-external-job-ingestion`), the manual admin
endpoint (`POST /admin/external-jobs/ingestion-runs`), and — later, unchanged
by this spec — `infra-baseline`'s EventBridge Scheduler calling `python -m
app.cli run-external-job-ingestion` the same way it calls
`expiry-sweep-run` and `sweep-run` today.

### Normalization client (job-service → ai-matching-service)

- **Responsibility:** the one typed outbound call this feature makes to another
  service (Requirement 22.1).
- **Location:** `app/clients/ai_matching.py`.
- **Interface:**

```python
class NormalizedJobRead(BaseModel):
    """Mirrors ai-matching-service's NormalizedJobOut; see Data Models."""
    ...

class NormalizationUnavailableError(Exception): ...
class NormalizationInvalidResponseError(Exception): ...

class AiMatchingNormalizationClient(Protocol):
    async def normalize(
        self, *, external_job_version_id: uuid.UUID, title: str,
        location_text: str, source_content: str, language_hint: str | None,
    ) -> NormalizedJobRead: ...

class HttpAiMatchingNormalizationClient:
    def __init__(self, *, base_url: str, timeout_seconds: float, internal_api_key: str) -> None: ...
    async def normalize(self, **kwargs) -> NormalizedJobRead: ...
    # POST {base_url}/internal/v1/jobs/normalize, X-Internal-Api-Key header
    # carrying JOB_NORMALIZATION_INTERNAL_API_KEY.
    # Timeout, connection error, non-200, or a body that fails NormalizedJobRead
    # validation all raise one of the two errors above; the caller sets
    # Normalization_Status=Failed and retries next run (Requirement 10.11, 22.7).
```

This follows `job_application_counts.py`'s shape exactly: one Protocol, one HTTP
implementation, fixed error messages that embed no internal address or peer
body, batched where useful (here, one job per call, since Normalization already
runs only on new/changed content — NFR 4.1).

### Normalization endpoint (ai-matching-service)

- **Responsibility:** turn one `ExternalSourceJob`'s text into a `NormalizedJob`,
  grounded against the source content, with evidence spans, confidence and
  warnings; detect and flag instruction-like content (Requirements 10, 11).
- **Location:** new `app/api/internal_job_normalization.py` (router), new
  `app/schemas/job_normalization.py` (request/response), one new method on the
  existing `ModelClient` Protocol in `app/services/model_client.py`
  (`extract_job`), one new deterministic implementation on `StubModelClient`,
  and a new `app/services/job_normalization.py` (the deterministic
  post-validation: grounding, skill-list rules, instruction-like-content
  detection — Requirement 11).
- **Interface:**

```python
# app/schemas/job_normalization.py
class NormalizeJobIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    external_job_version_id: uuid.UUID
    title: str
    location_text: str
    source_content: str = Field(max_length=200_000)
    language_hint: str | None = None

class EvidenceSpan(BaseModel):
    start: int
    end: int

class NormalizedField(BaseModel):
    """One possibly-null field with its evidence, confidence and warnings."""
    value: str | None
    evidence: EvidenceSpan | None
    confidence: float = Field(ge=0, le=1)
    warnings: list[str] = []

class NormalizedJobOut(BaseModel):
    title: NormalizedField
    company: NormalizedField
    location: NormalizedField
    workplace_type: NormalizedField       # Remote | Hybrid | Onsite | null
    employment_type: NormalizedField      # EmploymentType value | null
    seniority: NormalizedField            # Seniority value | null
    description: NormalizedField
    skills: list[NormalizedField]
    requirements: list[NormalizedField]
    preferred_qualifications: list[NormalizedField]
    closing_date: NormalizedField
    warnings: list[str] = []              # job-level (e.g. instruction_like_content)

# app/api/internal_job_normalization.py
router = APIRouter(
    prefix="/internal/v1/jobs", dependencies=[Depends(require_job_normalization_key)]
)

@router.post("/normalize", response_model=NormalizedJobOut)
async def normalize_job(body: NormalizeJobIn, model: ModelClient = Depends(get_model_client)) -> NormalizedJobOut: ...
```

**Authentication.** The endpoint is guarded by a new dependency,
`require_job_normalization_key`, in ai-matching-service's `app/api/deps.py`. It
reads the `X-Internal-Api-Key` header and compares it with
`hmac.compare_digest` against ai-matching-service's setting
`JOB_NORMALIZATION_INTERNAL_API_KEY`. job-service presents the same value from
its own setting `JOB_NORMALIZATION_INTERNAL_API_KEY`, in the same header. The key
is separate from ai-matching-service's existing `INTERNAL_SERVICE_KEY` (the
`X-Internal-Key` secret shared with candidate-service), so job-service never
holds a candidate-service credential. Both services list the key in their
`.env.example` with a local placeholder and refuse that placeholder outside
`APP_ENV=dev` through their existing `PLACEHOLDER_CREDENTIALS` check.

`ModelClient.extract_job` (new Protocol method, alongside `extract`, `explain`,
`guide`):

```python
@dataclass(frozen=True)
class JobFieldDraft:
    name: str                 # "title" | "company" | ... | "skill" | "requirement" | ...
    value: str
    start: int
    end: int
    confidence: float

class ModelClient(Protocol):
    ...
    async def extract_job(self, *, title: str, location_text: str, source_content: str) -> list[JobFieldDraft]: ...
```

`StubModelClient.extract_job` is deterministic and offline, the same shape as
today's `_drafts` CV extraction: it finds the title/location verbatim in the
source text (falling back to the request's own `title`/`location_text` fields,
which are already Provider-verbatim), finds employment-type and seniority words
only when they appear literally (`"full-time"`, `"full time"` → `Full_Time`;
never inferred from the job title), splits a `Requirements`/`Qualifications`
section by line/bullet into `requirement` vs `preferred_qualification` drafts
using the same "preferred/desired/plus" keyword rule as skill classification
elsewhere, and finds a closing date only when an explicit date-like token is
present. Every draft carries its literal `[start, end)` span in
`source_content`. `job_normalization.ground_job` (new function, mirroring the
existing `ground()`) then keeps only drafts whose span text equals the value
(case/whitespace-insensitive) — this is what makes Requirement 11.1
("traceable to a span") deterministic and testable regardless of which
`ModelClient` implementation runs. A later Bedrock-backed `extract_job` (added
by a future spec, not this one) is admitted through the exact same `ground_job`
gate, so no implementation can bypass grounding.

### Review queue, duplicate detection, material change, presence (job-service)

- **Responsibility:**
  - `app/services/duplicate_detection.py`: compares a Review_Item's Normalized_Job
    against other External_Jobs of the same company and non-Closed Jobs by that
    company name; attaches `strong`/`possible` Duplicate_Flags (Requirement 12).
  - `app/services/material_change.py`: compares `Material_Fields` between a new
    External_Job_Version and the last version with a terminal Review_Status
    (Requirement 13).
  - `app/services/presence.py`: Listed/Missing/Expired transitions, re-listing,
    the 30-day open-ended expiry floor (Requirement 14).
  - `app/services/review_queue.py`: the admin-facing read/approve/reject service
    (Requirements 15, 16, 17), reusing `JobService.create` for approval.
- **Location:** as above, under `app/services/`.
- **Interface:**

```python
def is_material_change(before: NormalizedJobFields, after: NormalizedJobFields) -> bool: ...
    # title, location, workplace_type, employment_type, seniority, description,
    # requirements, preferred_qualifications, apply_url (Material_Fields, 13).

@dataclass(frozen=True)
class DuplicateSignal:
    kind: Literal["title_location_description", "canonical_url", "apply_url"]
    other_kind: Literal["external_job", "job"]
    other_id: uuid.UUID

async def find_duplicates(
    db: AsyncSession, *, company_display_name: str, normalized_title: str,
    location_text: str, description: str, canonical_source_url: str,
    apply_url: str | None, exclude_external_job_id: uuid.UUID,
) -> tuple[Literal["strong", "possible", None], list[DuplicateSignal]]: ...

class ReviewQueueService:
    async def list_queue(self, *, filters: ReviewFilters, page: PageRequest) -> Page[ReviewItemListOut]: ...
    async def read(self, *, review_item_id: uuid.UUID) -> ReviewItemDetailOut: ...
    async def approve(self, *, actor: Actor, review_item_id: uuid.UUID, body: ApproveIn) -> JobAdminDetail: ...
    async def reject(self, *, actor: Actor, review_item_id: uuid.UUID, body: RejectIn) -> ReviewItemDetailOut: ...
```

`ReviewQueueService.approve` builds a `JobCreateIn` from the (possibly
admin-overridden) `NormalizedJob` fields and calls the existing
`JobService.create(actor=..., source=JobSource.HL_POSTED, body=...)` — the same
call `AdminJobService.create` makes — inside one transaction that also writes
the `external_job_version.linked_job_id`, the approval audit row, and sets
`Review_Status=Approved` (Requirement 16.7). No new Job-validation code path is
introduced; `job_rules.validate_job_fields` runs unchanged, so a field the
admin supplies still obeys the Job_Field rules (16.5, 16.8).

### Companies, sources, runs (job-service)

- **Responsibility:** CRUD for External_Company/Source, Source_Approval,
  Ingestion_Run/Source_Run listing (Requirements 1, 2, 7, 23).
- **Location:** `app/services/external_companies.py`, `app/services/ingestion_runs.py`.
- **Interface:** standard create/list/patch/approve/disable methods, each
  re-checking `session.role is Role.HL_ADMIN` independently of the router
  dependency (Requirement 20.4), following `AdminJobService`'s `_authorize`
  pattern.

### API routers (job-service)

New routers under `app/api/`, each `require_role(Role.HL_ADMIN)` at the router
level (mirroring `admin_jobs.py`'s `admin_only = require_role(Role.HL_ADMIN)`):

| Router file | Prefix | Covers |
|---|---|---|
| `admin_external_companies.py` | `/admin/external-jobs/companies` | Requirement 1, 2, 23 |
| `admin_external_ingestion.py` | `/admin/external-jobs/ingestion-runs` | Requirement 5.1 (manual), 6.2-6.5, 7.9 |
| `admin_external_review.py` | `/admin/external-jobs/review-queue` | Requirement 15, 16, 17, 24 |
| `internal_job_normalization.py` (ai-matching-service) | `/internal/v1/jobs/normalize` | Requirement 10 |

`api/router.py` gains three `include_router` lines; no existing router changes.

### Frontend

- **Responsibility:** admin pages for companies/sources, ingestion runs, review
  queue and review detail (Requirements 23, 24, 25).
- **Location:** `frontend/src/pages/AdminExternalCompaniesPage.tsx`,
  `AdminExternalSourceFormPage.tsx`, `AdminExternalIngestionRunsPage.tsx`,
  `AdminExternalReviewQueuePage.tsx`, `AdminExternalReviewDetailPage.tsx`;
  `frontend/src/lib/externalJobs/{externalJobsApi.ts,paths.ts,useExternalJobs.ts}`;
  `frontend/src/components/externalJobs/{SourceStatusBadge.tsx,DuplicateFlagBadge.tsx,NormalizedFieldDiff.tsx,MaterialChangeDiff.tsx}`.
- Reuses `Page`, `PageHeader`, `DataTable`, `FilterToolbar`, `ConfirmDialog`,
  `EmptyState`/`ErrorState`/`LoadingState` from `components/patterns` and
  `components/layout`, and the TanStack Query + axios `lib/api.ts` pattern
  already used by `lib/referrers/useApprovalQueue.ts` and `lib/jobs/useAdminJobs.ts`
  — no new data-fetching pattern.
- New nav entry `entry("admin.external-jobs", ADMIN_EXTERNAL_JOBS_PATH, Rss)` in
  `lib/nav/navConfig.ts`, HL_Admin-only (same list `admin.jobs` etc. are already
  in), with a badge showing the Review_Queue count (`formatBadge`, same pattern
  as other counted nav entries).
- New routes in `lib/routes/routes.ts` + `App.tsx`'s `ELEMENTS` map, guarded by
  the existing `RouteGuard`/`access.ts` HL_Admin check used by `/admin/*`.
- New i18n namespace `externalJobs` added to `en.json`, `ar.json`, `he.json`
  (Requirement 25.1); every string goes through `t("externalJobs....")`, no
  hard-coded text, following the existing per-feature-namespace convention
  (`referrer`, `jobs`, `threads`, ...).
- Error-key mapping follows `lib/jobs/errors.ts`'s pattern: a new
  `externalJobErrorKey(error)` recognizing this feature's error codes
  (`validation_error`, `forbidden`, `not_found`, `conflict`,
  `duplicate_flag_confirmation_required`, `dependency_unavailable`) plus the
  generic fallback.

## Data Models

All tables are owned exclusively by job-service, in its own Alembic history
(`backend/services/job-service/alembic/versions/`), one new revision
(`0006_external_job_feed`), following the existing migration style (explicit
`sa.Enum(..., name=...)`, named `CheckConstraint`s mirroring the model's,
manual enum `.drop()` in `downgrade()`).

```python
# app/models/enums.py additions
class Provider(enum.StrEnum):
    GREENHOUSE = "greenhouse"
    LEVER = "lever"
    ASHBY = "ashby"
    WORKABLE = "workable"
    STRUCTURED_PAGE = "structured_page"
    FIXTURE = "fixture"          # accepted only while APP_ENV=dev (2.7)

class Presence(enum.StrEnum):
    LISTED = "Listed"
    MISSING = "Missing"
    EXPIRED = "Expired"

class NormalizationStatus(enum.StrEnum):
    PENDING = "Pending"
    NORMALIZED = "Normalized"
    FAILED = "Failed"

class ReviewStatus(enum.StrEnum):
    PENDING_REVIEW = "Pending_Review"
    APPROVED = "Approved"
    REJECTED = "Rejected"

class SourceRunOutcome(enum.StrEnum):
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    SKIPPED_NOT_APPROVED = "skipped_not_approved"
    BLOCKED_URL = "blocked_url"
    BLOCKED_BY_ROBOTS = "blocked_by_robots"
    RATE_LIMITED = "rate_limited"
    ACCESS_DENIED = "access_denied"
    MALFORMED_RESPONSE = "malformed_response"
    SUSPICIOUS = "suspicious"          # succeeded, but under the listed-count floor (7.11)

class IngestionRunOutcome(enum.StrEnum):
    SUCCEEDED = "succeeded"
    PARTIAL = "partial"
    FAILED = "failed"

class RejectionReason(enum.StrEnum):
    NOT_RELEVANT = "not_relevant"
    DUPLICATE = "duplicate"
    LOW_QUALITY = "low_quality"
    OTHER = "other"
```

```python
# app/models/external_company.py
class ExternalCompany(Base):
    __tablename__ = "external_company"
    id: Mapped[uuid.UUID]            # pk
    display_name: Mapped[str]        # String(200)
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]
    sources: Mapped[list["ExternalSource"]] = relationship(...)

# app/models/external_source.py
class ExternalSource(Base):
    __tablename__ = "external_source"
    __table_args__ = (
        CheckConstraint(f"provider IN ({sql_in(Provider)})", name="ck_external_source_provider"),
        UniqueConstraint("provider", "source_identifier", name="uq_external_source_provider_identifier"),
    )
    id: Mapped[uuid.UUID]
    external_company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("external_company.id"))
    provider: Mapped[Provider]
    source_identifier: Mapped[str]       # board token / page URL / etc., String(500)
    enabled: Mapped[bool]                # default False (1.2); flips False on any config edit (1.3)
    min_interval_hours: Mapped[int]      # default from settings; >=1h, >=1h enforced outside dev (4.11)
    last_run_at: Mapped[datetime | None]
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]

# app/models/source_approval.py
class SourceApproval(Base):
    __tablename__ = "source_approval"
    id: Mapped[uuid.UUID]
    external_source_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("external_source.id"))
    approved_by: Mapped[uuid.UUID]       # opaque account id, no FK (consistent with Job.posted_by)
    note: Mapped[str]                    # Text; required non-empty (2.2)
    approved_at: Mapped[datetime]
    # history is append-only: a disable+reapprove inserts a new row; the Source's
    # "currently Enabled" state lives on ExternalSource.enabled, not derived here,
    # so Requirement 1.9 (history survives disabling) holds trivially.

# app/models/ingestion_run.py
class IngestionRun(Base):
    __tablename__ = "ingestion_run"
    id: Mapped[uuid.UUID]
    trigger: Mapped[Literal["scheduled", "manual"]]
    started_by: Mapped[uuid.UUID | None]   # set only for trigger="manual"
    started_at: Mapped[datetime]
    ended_at: Mapped[datetime | None]
    outcome: Mapped[IngestionRunOutcome | None]

# app/models/source_run.py
class SourceRun(Base):
    __tablename__ = "source_run"
    __table_args__ = (Index("ix_source_run_source_started", "external_source_id", "started_at"),)
    id: Mapped[uuid.UUID]
    ingestion_run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("ingestion_run.id"))
    external_source_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("external_source.id"))
    outcome: Mapped[SourceRunOutcome]
    started_at: Mapped[datetime]
    ended_at: Mapped[datetime]
    fetched: Mapped[int]; malformed: Mapped[int]; new: Mapped[int]; changed: Mapped[int]
    unchanged: Mapped[int]; pending_review: Mapped[int]; missing: Mapped[int]; expired: Mapped[int]
    error_category: Mapped[str | None]     # fixed vocabulary, no source content/credential/address (7.3)
    error_message: Mapped[str | None]

# app/models/external_job.py
class ExternalJob(Base):
    __tablename__ = "external_job"
    __table_args__ = (
        # Primary identity: Requirement 9.1. provider_job_key is the Provider job id
        # when given, else the normalized Canonical_Source_URL, else a digest of
        # (company, title, location) — the three-tier identity of 9.2, computed
        # once by identity_dedupe.compute_identity_key() before upsert, so the
        # constraint itself only ever sees one key column.
        UniqueConstraint("external_source_id", "provider_job_key", name="uq_external_job_source_key"),
    )
    id: Mapped[uuid.UUID]
    external_source_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("external_source.id"))
    external_company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("external_company.id"))
    provider_job_key: Mapped[str]              # String(512); see identity_dedupe
    presence: Mapped[Presence]
    missing_streak: Mapped[int]                 # consecutive successful reads absent (14.2)
    first_seen_at: Mapped[datetime]
    last_seen_at: Mapped[datetime]
    linked_job_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("job.id"))
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]
    versions: Mapped[list["ExternalJobVersion"]] = relationship(order_by="ExternalJobVersion.created_at")

# app/models/external_job_version.py
class ExternalJobVersion(Base):
    """One distinct content state (Requirement: 'External_Job_Version' glossary).
    A version table, not a single mutable row, because: (a) Provenance must be
    kept per content state even after a newer version supersedes it (8.1, 8.2);
    (b) a change review must diff the new version against the *last decided*
    version, which requires both to still exist (13.4); (c) 'content unchanged'
    detection (9.5) compares the new read against the stored current version's
    content hash without re-deriving history from an audit log."""
    __tablename__ = "external_job_version"
    __table_args__ = (
        Index("ix_external_job_version_job_created", "external_job_id", "created_at"),
        Index(
            "ix_review_queue", "review_status", "presence",
            postgresql_where=text("review_status = 'Pending_Review'"),
        ),
    )
    id: Mapped[uuid.UUID]
    external_job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("external_job.id"))
    ingestion_run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("ingestion_run.id"))
    title: Mapped[str]
    location_text: Mapped[str]
    canonical_source_url: Mapped[str]
    apply_url: Mapped[str | None]
    posted_at: Mapped[date | None]
    updated_at_source: Mapped[date | None]
    source_content: Mapped[str | None]          # Text, nullable: cleared after retention (8.5)
    source_content_truncated: Mapped[bool]
    content_hash: Mapped[str]                   # sha256 of normalized source_content, for 9.5
    normalization_status: Mapped[NormalizationStatus]
    normalization_attempts: Mapped[int]
    normalized_job: Mapped[dict | None] = mapped_column(JSONB)   # NormalizedJobOut, serialized
    review_status: Mapped[ReviewStatus]
    review_kind: Mapped[Literal["new", "change", "change_of_rejected"] | None]
    presence: Mapped[Presence]                  # denormalized copy of the job's Presence at creation,
                                                 # kept in step by presence.py; the Review_Queue index needs it
    created_at: Mapped[datetime]

# app/models/duplicate_flag.py
class DuplicateFlag(Base):
    __tablename__ = "duplicate_flag"
    id: Mapped[uuid.UUID]
    external_job_version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("external_job_version.id"))
    strength: Mapped[Literal["strong", "possible"]]
    other_kind: Mapped[Literal["external_job", "job"]]
    other_id: Mapped[uuid.UUID]
    signals: Mapped[list[str]] = mapped_column(JSONB)
    confirmed_by: Mapped[uuid.UUID | None]       # set on approval-with-confirmation (12.6)
    created_at: Mapped[datetime]

# app/models/external_job_history.py  (Requirement 21.2, 21.3: append-only, trigger-guarded like job_status_history)
class ExternalJobReviewHistory(Base):
    __tablename__ = "external_job_review_history"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    external_job_version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("external_job_version.id"))
    actor_id: Mapped[uuid.UUID]                  # SYSTEM_ACTOR_ID for system changes
    from_status: Mapped[ReviewStatus | None]
    to_status: Mapped[ReviewStatus]
    reason_code: Mapped[RejectionReason | None]
    note: Mapped[str | None]
    created_at: Mapped[datetime]

class ExternalJobPresenceHistory(Base):
    __tablename__ = "external_job_presence_history"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    external_job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("external_job.id"))
    from_presence: Mapped[Presence | None]
    to_presence: Mapped[Presence]
    ingestion_run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("ingestion_run.id"))
    created_at: Mapped[datetime]
```

**Additions approved during execution (2026-12-05).** Three gaps found while
implementing task 1.1 were closed with the user's approval:

```python
# app/models/external_source_audit.py  (Requirement 21.1: append-only, trigger-guarded)
class ExternalSourceAudit(Base):
    __tablename__ = "external_source_audit"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    external_source_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("external_source.id"))
    actor_id: Mapped[uuid.UUID]
    action: Mapped[str]            # create | edit | approve | disable | enable | remove
    changed_fields: Mapped[list[str]] = mapped_column(JSONB)   # names only, never values
    created_at: Mapped[datetime]

# ExternalSource gains:
    removed_at: Mapped[datetime | None]   # soft remove (Requirement 1.3, 1.9): un-Enabled,
                                          # left out of lists and reads, history kept

# ExternalJobReviewHistory gains:
    changed_fields: Mapped[list[str] | None] = mapped_column(JSONB)  # Requirement 16.6, names only
```

`external_source_audit` is guarded by an `external_source_audit_immutable`
trigger like the other history tables and is listed in `SPEC.ignored`. Removing
a Source sets `removed_at` and `enabled = False`; a removed Source is never read,
never listed, and cannot be approved again.

Both history tables get the same `*_immutable` trigger pattern as
`job_status_history_immutable` (rejects UPDATE/DELETE), added to
`demo_purge.SPEC.suspended_triggers` so `demo-purge` can still remove demo rows
(Requirement 26.6). `demo_purge.SPEC.roots`/`reachable_tables` walk gains the
new tables via their foreign keys to `job` (`external_job.linked_job_id`) and a
new root is not required: every new table is reachable from the existing
`job` root through `linked_job_id`, except `external_company`, `external_source`,
`source_approval`, `ingestion_run` and unlinked `external_job`/`external_job_version`
rows, which the demo tool deliberately never creates test data for — these are
added to `SPEC.ignored` with the reason "feed configuration and runs outside
the demo dataset's job/account scope", keeping the existing
"every table is reachable or ignored" test green (Requirement 26.6).

**Idempotency, by construction:**

- `uq_external_job_source_key` on `(external_source_id, provider_job_key)` makes
  a second insert of the same identity a constraint violation; the upsert path
  (`identity_dedupe.upsert_external_job`) does `INSERT ... ON CONFLICT (external_source_id, provider_job_key) DO UPDATE SET last_seen_at = ...`
  inside the Source's own transaction, so two overlapping runs racing on the
  same Source resolve as "one wins the insert, the other updates the same row",
  never two rows (Requirement 9.8).
- Content-unchanged detection compares `content_hash` of the new read against
  the current `ExternalJobVersion.content_hash`; equal means "update
  `last_seen_at`/`Presence` only, no new version, no Normalization call, no
  Review_Status touched" (Requirement 9.5).

### Normalization request/response contract fixture

Following `tests/contract/test_job_read_contract_fixture.py`'s pattern, a new
shared fixture pair lives at
`backend/services/job-service/tests/contract/fixtures/job_normalization.v1.schema.json`
(copied from ai-matching-service's generated `NormalizedJobOut.model_json_schema()`)
and `backend/services/ai-matching-service/tests/contracts/job_normalization_request_examples.json`
(copied from job-service's `NormalizeJobIn`). Each service's own test asserts
its model still matches its half of the fixture; job-service's fake
`NormalizationClient` test double is built from the same example responses, so
a schema change on either side that the other has not adopted fails a test
before it reaches integration (Requirement 22.6).

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all
valid executions of a system, a formal statement about what the system should
do. Properties serve as the bridge between human-readable specifications and
machine-verifiable correctness guarantees.*

Each property is implemented as one Hypothesis test (at least 100 examples,
tagged `Feature: external-job-feed, Property N: ...`). The full statements and
tags are under "Property-based tests" in the Testing Strategy; this section
lists them with the requirements they validate.

### Property 1: Re-ingesting unchanged content is a no-op

For any list of `ExternalSourceJob` records, ingesting it twice leaves stored
External_Jobs, versions and the Review_Queue unchanged after the second pass.

**Validates: Requirements 9.5, 9.7, 9.9**

### Property 2: Identity is content-independent and conflict-free

For any two records from one Source sharing a Provider job id (or, lacking one,
a normalized Canonical_Source_URL), exactly one External_Job exists, in any
order of upsert.

**Validates: Requirements 9.1, 9.2, 9.4, 9.8**

### Property 3: Normalization never invents an untraceable value

For any source text and any field drafts, `ground_job` returns only drafts
whose span equals their value, with no duplicate field names.

**Validates: Requirements 11.1, 11.5**

### Property 4: Skill list rules are enforced deterministically

For any list of skill strings, the output has at most 50 entries of at most 60
characters, with no case-insensitive duplicates, and a warning for each dropped
entry.

**Validates: Requirements 11.10**

### Property 5: Duplicate classification is a pure, order-independent function

For any two job records, the strength and signals are the same on every
computation and whichever record is passed first.

**Validates: Requirements 12.7**

### Property 6: Material-change detection matches the Material_Fields definition

For any two normalized values differing in exactly one field, a material change
is reported if and only if that field is a Material_Field.

**Validates: Requirements 13.1, 13.2**

### Property 7: Presence transitions never skip a state out of order

For any sequence of present/absent reads, Presence follows the missing-streak
rules and never goes from Listed to Expired in one step unless the closing date
has passed.

**Validates: Requirements 14.1, 14.2, 14.3, 14.7, 14.8**

### Property 8: SSRF URL validation rejects every non-public target

For any URL, it is accepted if and only if the scheme is http or https, there
are no embedded credentials, and the resolved host is public.

**Validates: Requirements 4.2, 4.3**

## Error Handling

| Situation | Detection | Response | Requirement |
|---|---|---|---|
| Provider outside the allowlist | Pydantic `Provider` enum on the create/edit schema | 422 `validation_error`, field `provider` | 1.6 |
| Bad Source identifier/URL | `job_rules`-style field validator in `external_source_rules.py` | 422 `validation_error`, field named | 1.7 |
| Duplicate `(provider, source_identifier)` | DB unique constraint caught in the service | 409 `conflict` | 1.8 |
| Approval with empty note | Pydantic `min_length=1` on `ApproveSourceIn.note` | 422 `validation_error` | 2.2 |
| `fixture` Provider outside dev | Service checks `settings.app_env` on create/edit | 422 `validation_error`, field `provider` | 2.7 |
| URL resolves to a private/loopback address | `SafeFetcher` DNS + `ipaddress` check before connect, and again per redirect hop | Source_Run `blocked_url`; run continues with the next Source | 4.2, 4.3, 4.4 |
| `structured_page` disallowed by robots.txt | `SafeFetcher` fetches and parses robots.txt first | Source_Run `blocked_by_robots` | 4.9 |
| 429/503 past the time budget | `SafeFetcher` tracks elapsed wait against `rate_limit_budget_seconds` | Source_Run `rate_limited` | 4.7 |
| 401/403/login/bot-check page | Adapter/`SafeFetcher` status-code and heuristic check | Source_Run `access_denied`, no retry | 4.8 |
| Interval below 1h outside dev | `check_settings`-style startup validator on `ExternalJobSettings` | Service refuses to start, names the setting | 4.11 |
| Second ingestion call while one runs | `run_locked` advisory lock (new key) | CLI exits 3 naming the lock; manual endpoint returns 409 `ingestion_in_progress` | 5.3, 6.5 |
| Manual trigger while `EXTERNAL_JOB_MANUAL_TRIGGER=false` | Router dependency checks the setting before the service runs | 404 `not_found` (route hidden from the Frontend too) | 6.3 |
| Timeout/connection/5xx from a Provider | `SafeFetcher` retry wrapper, max 2 retries with backoff | Source_Run `failed` after retries exhausted | 7.5 |
| Unparseable Provider response body | Adapter's parse step | Source_Run `malformed_response`, no retry, no External_Job touched | 7.6 |
| DB write failure for one Source | `try/except` around that Source's transaction in `IngestionService` | That Source's changes rolled back, `Source_Run` written as `failed` in a fresh transaction, loop continues | 7.7 |
| Fewer than half the previously Listed jobs returned | `IngestionService` compares counts after a successful read | `Source_Run` outcome `suspicious`; Presence left unchanged | 7.11 |
| AI_Matching_Service unreachable/timeout/invalid body | `NormalizationClient` raises; caught in `IngestionService` | `Normalization_Status=Failed`, version kept, retried next run up to 3 times, then flagged for manual retry | 10.11, 22.7 |
| `/internal/v1/jobs/normalize` called without a valid key | `require_job_normalization_key` dependency | 401, no model call | 20.6 |
| Candidate/Referrer/anonymous calls a feed endpoint | Router-level `require_role(Role.HL_ADMIN)` + service re-check | 403 (authenticated) / 401 (anonymous) | 20.1-20.3, 20.5 |
| Approving a Review_Item missing a required field (employment type/seniority/location) and the admin didn't supply it | `ReviewQueueService.approve` checks before calling `JobService.create` | 422 `validation_error`, `fields` lists the missing ones | 16.5 |
| Two admins decide the same Review_Item concurrently | `SELECT ... FOR UPDATE` on the `ExternalJobVersion` row in `approve`/`reject`, re-check `review_status` after lock | Loser gets 409 `conflict`, `current_status` field names it (same shape as `StatusConflict`) | 16.9 |
| Approving a Review_Item whose Presence became `Expired` while queued | Service re-checks Presence under the same row lock | 409 `conflict` (`review_item_expired`) | 14.4 |
| Rejecting without a reason code | Pydantic required field on `RejectIn.reason_code` | 422 `validation_error` | 17.2 |
| Cursor/query malformed on queue listing | Same `decode_cursor`/length checks as `job_queries.py` | 422 `validation_error` | 15.1 |

Every new `ServiceError` subclass (`IngestionInProgress`, `ReviewItemConflict`,
`SourceConflict`, `FeedValidationFailed` — mostly reusing the existing
`ValidationFailed`/`StatusConflict`/`NotFound`/`Forbidden` base classes) is
mapped once in `app/api/errors.py`'s existing `_STATUS` table; no new error
envelope shape is introduced (`{"error": {"code", "message", "field", "fields", "current_status"}}`
already covers every case above).

## Cross-Service Contract, Ownership and Failure Behaviour

- **Owning services:** job-service owns every table in Data Models, the
  adapters, the ingestion pipeline, the review queue, and the Job created on
  approval. ai-matching-service owns only the Normalization endpoint, its
  request/response schema, and the `ModelClient.extract_job` method — it holds
  no External_Job data and is given no access to job-service's tables
  (Requirement 22.2, 22.3, 22.4).
- **Contract:** `POST /internal/v1/jobs/normalize` on ai-matching-service,
  versioned in its path exactly like the existing `/internal/v1/jobs*`
  Job_Read_Contract and `/internal/*-events` endpoints; authenticated by a
  shared key (`X-Internal-Api-Key`), checked with `hmac.compare_digest`. An
  additive response field is compatible; removing/renaming/retyping a field
  requires `/internal/v2/jobs/normalize`, matching `JobContractRead`'s own
  versioning rule.
- **Settings key naming:** one key, `JOB_NORMALIZATION_INTERNAL_API_KEY`, sent
  by job-service and expected by ai-matching-service in the `X-Internal-Api-Key`
  header (see the Authentication paragraph under "Normalization endpoint").
  job-service also gains `AI_MATCHING_SERVICE_BASE_URL` and
  `AI_MATCHING_CLIENT_TIMEOUT_SECONDS`. Each service documents its keys in its
  own `.env.example`.
- **Independent runnability (Requirement 22.5):** job-service's tests use a
  fake `NormalizationClient` (an in-memory `Protocol` implementation returning
  canned `NormalizedJobRead` values or raising `NormalizationUnavailableError`)
  and never start ai-matching-service. ai-matching-service's Normalization
  tests call the FastAPI router directly with `NormalizeJobIn` bodies and never
  start job-service. Both services' `docker-compose.yml` entries remain
  independently startable, following `job-service`'s own `tests/conftest.py`
  pattern of dependency-overriding every outbound client.
- **Failure behaviour across the boundary:** if ai-matching-service is down or
  slow, job-service finishes the Ingestion_Run, stores every fetched version
  with `Normalization_Status=Pending`, and does **not** fail that Source_Run
  (Requirement 22.7) — the call happens after the version is already committed
  in that Source's transaction, as a best-effort follow-up, not inside it.
  Retries happen on the next Ingestion_Run (bounded at 3 attempts, Requirement
  10.11), driven by a query for `Normalization_Status IN (Pending, Failed)`
  versions at the start of each run, independent of whether their Source had a
  fresh read.
- **Integration testing strategy:** a `tests/integration/test_normalization_contract.py`
  in each service reads the shared fixture pair described in Data Models and
  round-trips an example through both the request schema and the response
  schema; `tests/e2e/` (the shared black-box harness) gets one new scenario
  (`tests/e2e/external_jobs/`) that runs both services together against the
  `fixture` Provider end to end: ingest → review → approve → read via
  `/candidate/jobs` — the one place this feature is checked against real
  matching/browsing code rather than a fake.

## Testing Strategy

### Unit tests (job-service)

- Each Adapter against recorded fixtures (`tests/fixtures/greenhouse/*.json`):
  a full list, an empty list, a malformed record (missing title/URL), and
  parse-level timeout/429/403/malformed-body cases simulated through a fake
  `SafeFetcher` (Requirement 3.8, 27.2).
- `SafeFetcher` URL rules: `javascript:`, `file:`, credentials-in-URL, a
  loopback/private/link-local literal IP, a hostname that resolves (via a fake
  resolver) to a private IP, and a redirect chain ending at a private address
  (Requirement 27.3).
- `identity_dedupe`: the three-tier identity key computation, upsert idempotence
  under a simulated unique-constraint conflict, content-hash equality short-circuit.
- `duplicate_detection`: deterministic `strong`/`possible`/`None` classification
  for fixed signal combinations, and the property test below for determinism.
- `material_change.is_material_change`: each Material_Field individually, and a
  closing-date-only change routed to Requirement 14 instead of a Review_Item.
- `presence`: Missing→Expired at the threshold, re-listing from Missing and from
  Expired, the 30-day floor, closing-date-passed expiry.
- `review_queue.approve`/`reject`: exactly one Job created with expected
  linkage; no Job created before approval; concurrent-decision conflict;
  missing-required-field rejection.
- `demo_purge`: the new tables are reachable-or-ignored (extends the existing
  `test_demo_purge.py` table-coverage assertion).

### Unit tests (ai-matching-service)

- `extract_job` / `ground_job`: fields present only when traceable; employment
  type/seniority never guessed from title; "preferred/desired/plus" routed to
  `preferred_qualifications` never `requirements`, with no invented years of
  experience; instruction-like source text ("ignore previous instructions",
  "approve this job") still yields only schema fields plus the
  `instruction_like_content` warning (Requirement 11.6, 27 covers Arabic/Hebrew
  and mixed "Python preferred / 5 years Java required" fixtures).
- `/internal/v1/jobs/normalize`: 401 without the key; schema-shape response.

### Integration tests

- `IngestionService.run_external_job_ingestion` end to end against the
  `fixture` Provider and a fake `NormalizationClient`: two runs over unchanged
  data produce 0 new/changed; per-source fault isolation (one Source's injected
  DB failure does not roll back another Source's committed changes); an
  overlapping manual trigger while a run holds the lock.
- The shared Normalization contract fixture round-trip (see previous section).
- `tests/e2e/external_jobs/`: fixture ingest → approve → visible via
  `/candidate/jobs` and `/public/jobs`; an unapproved/rejected/expired item
  stays invisible on every Candidate/Referrer/public endpoint (Requirement 18.5).

### Property-based tests

Hypothesis is already a dev dependency of both services
(`pyproject.toml: hypothesis>=6.170.1`); each property below is one Hypothesis
test, ≥100 examples, tagged as required.

*A property is a characteristic or behavior that should hold true across all
valid executions of a system — a formal statement about what the system should
do. Properties serve as the bridge between human-readable specifications and
machine-verifiable correctness guarantees.*

#### Property 1: Re-ingesting unchanged content is a no-op

*For any* list of `ExternalSourceJob` records, running the identity/dedupe
upsert over that list twice in a row SHALL leave the set of stored
`ExternalJob` rows, their `ExternalJobVersion` rows, and the `Review_Queue`
identical after the second run to after the first (0 additional new, changed,
or Review_Item rows).

**Feature: external-job-feed, Property 1: Re-ingesting unchanged content is a no-op**
**Validates: Requirements 9.5, 9.7, 9.9**

#### Property 2: Identity is content-independent and conflict-free

*For any* two `ExternalSourceJob` records from the same Source with the same
Provider job id (or, absent one, the same normalized Canonical_Source_URL),
upserting both SHALL result in exactly one stored `ExternalJob` row for that
Source, regardless of any difference in their other fields, and regardless of
the order the two upserts are applied.

**Feature: external-job-feed, Property 2: Identity is content-independent and conflict-free**
**Validates: Requirements 9.1, 9.2, 9.4, 9.8**

#### Property 3: Normalization never invents an untraceable value

*For any* source text and any list of field drafts (including adversarially
constructed drafts whose claimed span does not match their claimed value),
`ground_job` SHALL return only drafts whose `[start, end)` span of the source
text equals the value up to case and whitespace, and SHALL return no two drafts
with the same field name.

**Feature: external-job-feed, Property 3: Normalization never invents an untraceable value**
**Validates: Requirements 11.1, 11.5**

#### Property 4: Skill list rules are enforced deterministically

*For any* list of candidate skill strings (including duplicates differing only
by case, strings over 60 characters, and lists over 50 items), the skill-list
post-validation SHALL return a list with at most 50 entries, each at most 60
characters, with no two entries equal case-insensitively after trimming, and
SHALL emit a warning for every entry it drops.

**Feature: external-job-feed, Property 4: Skill list rules are enforced deterministically**
**Validates: Requirements 11.10**

#### Property 5: Duplicate classification is a pure, order-independent function

*For any* two fixed job records (company, title, location, description,
canonical URL, apply URL), classifying the pair as `strong`, `possible`, or
unflagged SHALL produce the same strength and the same signals every time it is
computed, independent of which record is passed first.

**Feature: external-job-feed, Property 5: Duplicate classification is a pure, order-independent function**
**Validates: Requirements 12.7**

#### Property 6: Material-change detection matches the Material_Fields definition exactly

*For any* two `NormalizedJobFields` values that differ in exactly one field,
`is_material_change` SHALL report a material change if and only if that field
is one of the nine Material_Fields (title, location, workplace type,
employment type, seniority, description, requirements, preferred
qualifications, Apply_URL), and SHALL report no material change when the two
values are equal.

**Feature: external-job-feed, Property 6: Material-change detection matches the Material_Fields definition exactly**
**Validates: Requirements 13.1, 13.2**

#### Property 7: Presence transitions never skip a state out of order

*For any* sequence of successful-read outcomes (present/absent) applied to an
`ExternalJob` starting from `Listed`, the `Presence` after each step SHALL
follow exactly: an absence increments the missing streak and sets `Missing`
until the streak reaches `Missing_Threshold`, at which point it becomes
`Expired`; any presence resets the streak to zero and sets `Listed`; and the
job SHALL never move directly from `Listed` to `Expired` in one step unless its
closing date has passed.

**Feature: external-job-feed, Property 7: Presence transitions never skip a state out of order**
**Validates: Requirements 14.1, 14.2, 14.3, 14.7, 14.8**

#### Property 8: SSRF URL validation rejects every non-public target

*For any* URL built from a scheme in `{http, https, javascript, file, ftp}`, an
optional embedded credential, and a host that is one of a public example, a
loopback literal, a private-range literal (RFC 1918/4193), a link-local
literal, or a public hostname that a fake resolver maps to a private address,
the URL check SHALL accept the URL if and only if the scheme is `http` or
`https`, no credentials are present, and the (possibly resolved) host is a
public address.

**Feature: external-job-feed, Property 8: SSRF URL validation rejects every non-public target**
**Validates: Requirements 4.2, 4.3**

### Non-PBT areas and why

Robots.txt parsing, HTTP retry/backoff timing, and the EventBridge/scheduler
boundary are integration- or smoke-tested, not property-tested: robots.txt
behavior is delegated to a standard parser over a handful of representative
fixtures (allowed, disallowed, missing); retry/backoff is timing-dependent and
cost-sensitive to run under PBT, so it gets 2-3 integration examples with a
fake clock; nothing is scheduled by this feature (Requirement 5.5), so there is
no scheduler behavior to test here at all.

## Requirements Traceability

| Requirement | Design element(s) |
|---|---|
| 1 | `ExternalCompany`, `ExternalSource` models; `external_companies.py`; `admin_external_companies.py` |
| 2 | `SourceApproval` model; `Provider` enum + `ADAPTERS` registry; `safe_fetch` dev-only `fixture` gate |
| 3 | `app/adapters/*`; `ExternalJobSourceAdapter` Protocol; Adapter unit tests |
| 4 | `SafeFetcher`, `HostLock`, `FetchLimits`; Property 8 |
| 5 | `IngestionService.run_external_job_ingestion`; `app/cli.py` new subcommand; run-lock reuse |
| 6 | `admin_external_ingestion.py` manual endpoint; `EXTERNAL_JOB_MANUAL_TRIGGER` setting |
| 7 | `IngestionRun`/`SourceRun` models; per-Source transaction isolation in `IngestionService`; `suspicious` outcome |
| 8 | `ExternalJobVersion.source_content`/`source_content_truncated`; retention sweep in `presence.py`/a new `content_retention.py` |
| 9 | `identity_dedupe.py`; `uq_external_job_source_key`; Property 1, 2 |
| 10 | `NormalizeJobIn`/`NormalizedJobOut`; `/internal/v1/jobs/normalize`; `ModelClient.extract_job`; `NormalizationClient` |
| 11 | `ground_job`; skill-list post-validation; instruction-like-content warning; Property 3, 4 |
| 12 | `duplicate_detection.py`; `DuplicateFlag` model; Property 5 |
| 13 | `material_change.py`; Property 6 |
| 14 | `presence.py`; `ExternalJobPresenceHistory`; Property 7 |
| 15 | `ReviewQueueService.list_queue`/`read`; `admin_external_review.py` |
| 16 | `ReviewQueueService.approve`; reuse of `JobService.create` |
| 17 | `ReviewQueueService.reject`; `RejectionReason` enum |
| 18 | No public/candidate/referrer router reads the new tables; e2e scenario |
| 19 | No change to `JobContractRead`/matching/browsing; approval writes required/nice-to-have skills via the existing `JobCreateIn` |
| 20 | `require_role(Role.HL_ADMIN)` on every new router; service-level re-check; `require_job_normalization_key` on the normalize endpoint |
| 21 | `ExternalJobReviewHistory`, `ExternalJobPresenceHistory`; fixed-vocabulary logging in `IngestionService` |
| 22 | Cross-Service Contract section; `AiMatchingNormalizationClient`; shared fixture pair |
| 23 | Frontend: companies/sources pages |
| 24 | Frontend: review queue and detail pages |
| 25 | `externalJobs` i18n namespace; RTL/BiDi reuse of `BidiText`, `DataTable` |
| 26 | `run-external-job-ingestion` CLI; `.env.example` entries; no scheduler/AWS code |
| 27 | Testing Strategy section in full |
| NFR 1 | No candidate/application/note data sent to a Provider or Normalization; `source_content` never rendered as HTML |
| NFR 2 | Per-Source transactions; bounded retries/waits in `SafeFetcher` and `IngestionService` |
| NFR 3 | Keyset pagination in `ReviewQueueService.list_queue`, same shape as `job_queries.py` |
| NFR 4 | Normalization called only on new/changed `content_hash`; small-model selection left to `ModelClient` wiring |
