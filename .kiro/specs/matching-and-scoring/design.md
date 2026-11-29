# Design Document

**Status:** approved (2026-11-09)

> **Revision 2026-11-11 (after candidate-file-and-admin-notes landed on main).**
> Contract C2 no longer adds an endpoint in this spec. It is the AI_Notes_Contract
> that spec 6 already ships: `GET /internal/candidates/{record_id}/ai-notes`,
> authorized by `X-Internal-Credential` (`INTERNAL_AI_NOTES_TOKEN`), reading only
> the `admin_note_ai_usable` table. The notes fingerprint is computed by
> `ai-matching-service` from that response. `candidate-service` therefore exposes
> C1 and C6 only under `/internal/matching/*`, and C1 and C6 treat an erased
> record (`erased_at` set) as absent. The override-event migration is
> `0007_match_override_event`, chained after spec 6's `0006`. One new
> `ai-matching-service` key: `INTERNAL_AI_NOTES_TOKEN`. Requirements are
> unchanged; 6.1 is met more strongly, by table rather than by predicate.
>
> **Revision 2026-11-11 (task 3).** The matching revision is `0004_matching`,
> chained after spec 6's `0003_erased_cv_versions`. The vector columns have the
> fixed width 1024 (`EMBEDDING_COLUMN_DIMENSION`); `EMBEDDING_DIMENSION` must
> equal it. `MatchTaskKind` includes `timeline_retry`. **Open item, not yet
> designed:** erasure. Spec 6's erasure contract passes `record_id`, and this
> spec's record-keyed artifacts (`candidate_snapshot`, `match_result`,
> `cv_guidance`, `job_shortlist`) must be deleted for an erased record; the
> audit tables need an explicit decision. See tasks.md Notes.
>
> **Revision 2026-11-11 (contact details in facts).** "Contact fields are not in
> this contract" also covers `facts`: Confirmed_CV_Facts hold the contact details
> a CV carries (`email`, `phone`, `profile_url`), and C1 leaves out every fact
> whose name marks one. `SnapshotSync` applies the same rule again before it
> stores `facts`, `search_text` or an embedding input, so a provider that names
> such a field differently has two filters to pass.
>
> **Revision 2026-11-13 (tasks 7 and 8).** Scorer choices the design left open:
> a listed-only skill earns 0.75 of a skill's credit; years of experience are
> not an input; the education/project component is the share of Required_Skills
> shown in practice. `Strength` and `Uncertainty` carry `severity`.
> `parse_query` takes the open jobs' ids and titles as data. Grounding takes the
> explanation's lists from the scorer and lets the model only word the reason
> and order the items. `LoggedModelClient` (the design's `ModelInvocationLog`)
> returns grounded results and rejects notes that did not come as a `NotesRead`.
> Candidate-facing output must not cite note evidence (6.3); see tasks.md Notes.
>
> **Revision 2026-11-13 (task 9).** `SnapshotSync` deletes the snapshot, match
> results and guidance of a record the owner no longer returns, stores a job the
> source no longer has as Closed, and marks results Stale also when eligibility
> or job status changes. Facts are filtered for contact details by name and by
> value before they are stored. Erasure still has no trigger on this side; see
> tasks.md Notes.
>
> **Revision 2026-11-13 (task 10).** `MatchResult.explanation` stores
> `{reasons: {en, ar, he}, strengths, gaps, uncertainties, self: {same keys}}`.
> `self` is the Candidate's explanation, built as if no note existed, so no
> Candidate-facing output can cite a note (3.7, 6.3); the score and Band are
> shared. Reasons are worded per language at compute time so reads never call
> the model. `MatchService` gains `candidate_matches` (for
> `GET /admin/candidates/{record_id}/matches`) and `mark_failed`; `compute`
> returns None when there is nothing to score.
>
> **Revision 2026-11-13 (task 11).** `CvGuidance.items` stores
> `[{language, items}]` for en, ar and he. Guidance is built without notes. The
> general guidance names at most three most-requested missing skills. Section
> tips other than the summary are given only when the confirmed facts describe
> more than a name and skills. `GuidanceService.mark_general_stale()` is for
> the worker.
>
> **Revision 2026-11-13 (task 12).** `search_text` also carries the canonical
> skill and city tokens. The `available` Filter is read as lifecycle state
> Approved_Active, pending confirmation. A city in the question is a hard
> condition; skills in a `rank` question are soft. With a job named, a `rank`
> question returns only candidates with a result for it. Full-text search uses
> `websearch_to_tsquery` over quoted words after stopword removal.
>
> **Revision 2026-11-14 (task 13).** `recommend` is idempotent per pair: a
> repeat returns the existing entry. A failed C6 delivery keeps the override and
> schedules `timeline_retry`; a refused one is not retried.
> `ShortlistService.redeliver_override` serves the retry. `list_for_job` takes
> the session. `ShortlistEntryOut` carries `override`.
>
> **Revision 2026-11-14 (task 14, worker and reconciler).** `MatchWorker` also
> handles `timeline_retry` and takes its own `JobQueue` instance. A failed task
> is sent again after a delay (30 s times the attempt number), not at once; one
> failing pair does not stop the others of a task. `Reconciler` only schedules
> and does more than pull C1 and C4 with `since`: it re-sends waiting tasks
> (the in-memory queue does not survive a restart), compares notes fingerprints
> (AI-usable notes have no change event), and on a full pass (the first and
> every 12th) schedules what the owners no longer list and the Stale results
> nothing else will replace. Consequence to know: a candidate's first
> AI-usable note reaches the score within an hour at the default cadence unless
> an HL_Admin asks for a recompute. `ReconcileReport` is `full`, `requeued`,
> `jobs_scheduled`, `candidates_scheduled`, `pairs_scheduled`. No new settings.
>
> **Revision 2026-11-14 (task 15, routers and wiring).** The answer language of
> the Candidate and admin routes is `?lang=`, then `Accept-Language`, then
> English. `POST /admin/jobs/{id}/shortlist` answers 201 also on a repeat (the
> existing entry); recompute answers 202 `{accepted, marked}`. Search lives in
> `app/api/admin_matching.py`, not a separate `search.py`. A 422 on a matching
> route uses the error envelope with `field`; the parse and erasure routes keep
> FastAPI's default body. `app/wiring.py` builds the services for a session from
> `MatchingPeers`, for the routers and the worker alike; the match worker has its
> own queue. Candidate payloads pass `self_checked` before they leave.
>
> **Revision 2026-11-20 (C4 as job-service publishes it; found by the cross-service
> check after specs 7 to 9 landed).** Contract C4 was drafted before job-service
> existed and does not match the Job_Read_Contract v1 it published
> (`GET /internal/v1/jobs`, header `X-Internal-Api-Key`, fields `id`, `is_remote`,
> `revision`, `is_open`, no `updated_since`). The contract is job-service's, so
> `HttpJobClient` adapts (mapping table under C4), with one new setting
> `JOB_SERVICE_INTERNAL_API_KEY`. The reconciler no longer passes `since` to the job
> list: it compares every open job on every pass. Requirements and the rest of the
> design are unchanged; C5 stays optional (job-service does not send it yet).
>
> **Revision 2026-11-24 (work mode).** A job that is not remote is no longer labelled
> `onsite` (it may be hybrid; the contract does not say): its `remote` is unstated.
> The frontend shows `remote`, `hybrid` and `onsite` in the interface language and shows
> nothing for an unstated value. Nothing else changes.

## Overview

This design implements `matching-and-scoring` (requirements approved
2026-11-09): a Suitability_Score with Band and Match_Explanation for every
eligible Candidate–Job pair, CV_Guidance for the Candidate, an Admin_Search with
Filters and a Natural_Language_Query, the below-threshold override with its
Override_Log, recompute/caching rules, and a fully local development mode.

Everything new lives in `ai-matching-service`, the owning service for matching,
scoring, search and derived AI artifacts (`structure.md`). Two small, additive
contracts are added to `candidate-service` so that `ai-matching-service` can read
canonical data and write one kind of timeline entry. `job-service` and the admin
notes of spec 6 do not exist yet, so this design **consumes published contracts**
for both and ships a local fixture implementation of each behind a configuration
switch; when specs 6 and 7 land, their services implement those contracts and the
switch flips. No new microservice is created.

Key decisions, each with the alternative it replaced:

1. **Deterministic scoring core, model only for words.** The Suitability_Score is
   computed by a deterministic `MatchScorer` from normalised skills, education and
   project evidence plus one semantic-similarity term. The `Model_Client_Interface`
   is used only to phrase the Match_Explanation reason, CV_Guidance and to parse a
   Natural_Language_Query into a structured intent, each from a structured input
   and each filtered by a grounding step that drops any item not backed by a
   provided Evidence reference. *Alternative rejected:* letting the model produce
   the score. It would make 1.11 (same inputs, same score) and 2.2 (no invented
   facts) unprovable, and it would cost a large-model call per pair.
2. **Snapshots instead of cross-service reads at request time.**
   `ai-matching-service` keeps a `Candidate_Snapshot` and a `Job_Snapshot`
   (its own tables) synced from the owners' published contracts. Scores, search
   and rankings read snapshots and stored `Match_Result`s, so a page view never
   calls another service or the model (7.3, NFR 4). *Alternative rejected:*
   fan-out reads to `candidate-service` and `job-service` per request, which
   couples latency and availability and makes Admin_Search over the whole pool
   impossible within 7.8.
3. **Human-only notes excluded by data path, not by filtering.** The only notes
   `ai-matching-service` can ever receive arrive through a `candidate-service`
   internal endpoint (spec 6's AI_Notes_Contract) that reads only the AI-usable
   note table, a separate table from the human-only one;
   `ai-matching-service` has no code path, client method or schema that can carry
   a Human_Only_Note. An automated check asserts that a known human-only text is
   absent from every snapshot column, every stored embedding input and every model
   input (6.1, 6.5). *Alternative rejected:* fetching all notes and filtering in
   `ai-matching-service`, which is exactly "exclusion by prompt wording" the PRD
   forbids.
4. **Pull-based reconcile plus push events.** Recomputation is triggered by push
   events (`candidate-service` already calls `ai-matching-service`, so it posts a
   `profile-confirmed` event; `job-service` will post `job-changed`) and by a
   periodic reconcile that compares snapshot versions with the owners, so a missed
   event is healed and spec 7 is not blocked on knowing about matching. Work runs
   on the existing `Background_Queue_Interface` with a new `MatchWorker`.
   *Alternative rejected:* push only, which fails silently when a peer is down.
5. **Hybrid search, exhaustive for list questions.** Admin_Search combines
   Filters (SQL over snapshot columns), keyword search (Postgres full-text over the
   snapshot text, which carries exact tool names such as `n8n`), and semantic
   similarity (pgvector). A query of the form "everyone/all/which candidates with
   X" is answered exhaustively from the normalised skill and location columns, not
   top-K (5.3). *Alternative rejected:* vector-only search, which cannot list every
   match and misses rare exact terms.
6. **Recommendation_Action owned here as a per-Job shortlist** (answers Open
   Question 3). `Job_Shortlist` and `Override_Log` are match artifacts in
   `ai-matching-service`; the candidate timeline entry is written through a new
   internal `candidate-service` endpoint. *Alternative rejected:* waiting for
   spec 8, which would leave 4.4–4.6 and PRD A7 without an owner.
7. **Band thresholds are configuration with the PRD values as defaults**
   (answers Open Question 5): `BAND_RECOMMENDED_MIN=70`, `BAND_POSSIBLE_MIN=50`.
   Changing them is a deployment decision, not a code change.
8. **Seniority is not penalised** (answers Open Question 4): years of experience
   never subtract from the score; academic, project and volunteering evidence
   counts as evidence for a skill (1.8).

Open Questions 1, 2 and 6 are resolved as: consume contracts with fixtures now
(1, 2); Candidates see the full Match_Explanation including `required` Gaps (6),
because coaching value is the PRD's stated purpose of the score.

## Architecture

```mermaid
graph TD
    subgraph FE[frontend]
        CM[CandidateMatchesPage]
        AR[AdminJobRankingPage]
        AS[AdminSearchPage]
    end
    subgraph AIM[ai-matching-service :8005]
        API[match / guidance / search / admin routers]
        INT[internal routers: profile-events, job-events]
        MS[MatchService]
        SS[SearchService]
        GS[GuidanceService]
        SC[MatchScorer deterministic]
        GR[ground_explanation]
        MC[Model_Client_Interface: explain, guide, parse_query]
        EC[Embedding_Client_Interface]
        SYNC[SnapshotSync]
        MW[MatchWorker on Background_Queue_Interface]
        REC[Reconciler, periodic]
        DB[(ai_matching DB: candidate_snapshot, job_snapshot,<br/>match_result, cv_guidance, job_shortlist,<br/>override_log, match_task, model_invocation)]
        IDC[IdentityClient]
        CC[CandidateProfileClient]
        JC[JobClient: http or fixture]
        NC[NotesClient: http or none]
    end
    subgraph CS[candidate-service :8002]
        CI[internal: eligible profiles, timeline event; AI_Notes_Contract from spec 6]
        CV[CvService.confirm -> AiMatchingClient.notify_profile_confirmed]
    end
    subgraph JS[job-service :8003, spec 7]
        JR[GET /jobs, GET /jobs/id, POST job-events to ai-matching]
    end
    ID[identity-service :8001]

    CM --> API
    AR --> API
    AS --> API
    API --> MS
    API --> SS
    API --> GS
    API --> IDC --> ID
    MS --> SC
    MS --> MC
    GS --> MC
    SS --> MC
    MC --> GR
    MS --> EC
    SYNC --> CC --> CI
    SYNC --> JC --> JR
    SYNC --> NC --> CI
    CV --> INT
    JR -. job-changed .-> INT
    INT --> MW
    REC --> MW
    MW --> SYNC
    MW --> MS
    MS --> DB
    SS --> DB
    GS --> DB
    SYNC --> DB
```

### Owning service per concern (AGENTS.md multi-service rule)

| Concern | Owner | Notes |
|---|---|---|
| Candidate_Snapshot, Job_Snapshot, embeddings | `ai-matching-service` | derived copies; owners stay authoritative |
| Match_Result, Band, Match_Explanation, Stale | `ai-matching-service` | `app/services/matching.py`, `app/services/scorer.py` |
| CV_Guidance | `ai-matching-service` | `app/services/guidance.py` |
| Admin_Search, Search_Explanation | `ai-matching-service` | `app/services/search.py` |
| Job_Shortlist, Override_Log | `ai-matching-service` | `app/services/shortlist.py` |
| Timeline entry for an override | `candidate-service` | new internal endpoint; `TimelineService.append` reused |
| Eligible confirmed profiles (read contract) | `candidate-service` | new internal endpoint over existing `CvService.current_confirmed_facts` |
| AI_Usable_Notes (read contract) | `candidate-service` (spec 6 implements) | contract defined here; `none` fixture until then |
| Jobs (read contract + change events) | `job-service` (spec 7 implements) | contract defined here; `fixture` until then |
| Session resolution | `identity-service` | existing `GET /auth/me`; new `IdentityClient` in ai-matching |
| Background work | `ai-matching-service` | existing `JobQueue`; new `MatchWorker` |

### Data ownership and the no-cross-service rules

- `ai-matching-service` never reads another service's database. Snapshots are
  filled only through typed clients in `app/clients/` consuming published
  contracts.
- Snapshots carry the owners' identifiers (`record_id`, `account_identifier`,
  `facts_version_id`, `job_id`, `job_version`) as opaque strings; no cross-service
  foreign key.
- `ai-matching-service` never writes a Candidate_Record, Confirmed_CV_Facts or a
  Job (2.4). Its only outbound write is the override timeline event.
- Candidate-facing and HL_Admin-facing shapes are separate Pydantic schemas
  (`MatchSelf` vs `MatchAdmin`), never one schema blanked out (NFR 1.2).

### Cross-service contracts

**C1. Eligible profiles (`ai-matching-service` → `candidate-service`, sync,
internal).** New in `candidate-service`, served under `/internal/` with the
shared internal key header (see Security).

```jsonc
// GET {candidate_base}/internal/matching/profiles?since=2026-11-01T00:00:00Z&limit=200&cursor=...
// 200
{ "items": [ {
    "record_id": "uuid", "account_identifier": "acc-123",
    "lifecycle_state": "Approved_Active",
    "facts_version_id": "uuid",            // the Confirmed version whose facts are current; null when none
    "profile": { "full_name": "...", "location": "Haifa", "years_experience": 2,
                 "desired_title": "...", "key_skills": ["..."], "preferred_languages": ["ar","he","en"],
                 "summary": "..." },
    "facts": { "skill_1": "Kubernetes", "education": "...", "...": "..." },   // Confirmed_CV_Facts.facts
    "updated_at": "..." } ],
  "next_cursor": "opaque|null" }
// GET {candidate_base}/internal/matching/profiles/{record_id}   -> one item, 404 when none
```
Only records with `is_current = true` are returned. `facts_version_id`/`facts`
are null until a version is Confirmed, so a parsed-but-unconfirmed CV can never
reach matching (5.9, PRD A1). Contact fields (email, phone) are **not** in this
contract; the snapshot never holds them (NFR 1.3).

**C2. AI-usable notes (`ai-matching-service` → `candidate-service`, sync,
internal; the AI_Notes_Contract owned and implemented by spec 6,
candidate-file-and-admin-notes Requirement 7). This spec consumes it and adds
nothing to it.**

```jsonc
// GET {candidate_base}/internal/candidates/{record_id}/ai-notes
// header X-Internal-Credential: <INTERNAL_AI_NOTES_TOKEN>
// 200 { "record_id": "uuid", "notes": [ { "note_id": "uuid", "body": "...",
//        "created_at": "...", "updated_at": "..." } ] }
// an erased or unknown record answers 200 with an empty list
```
The owner reads only the `admin_note_ai_usable` table; human-only notes live in
a different table that the contract's code never imports, and there is no
parameter to request another tier (6.1). The fingerprint is not part of the
contract: `ai-matching-service` computes it as the sha256 of the sorted
`(note_id, updated_at)` pairs, and `"none"` for an empty list.
`NOTES_SOURCE_KIND=none` (the local default) skips the call and yields an empty
list with fingerprint `"none"`; `http` requires `INTERNAL_AI_NOTES_TOKEN`.

**C3. Profile-confirmed event (`candidate-service` → `ai-matching-service`,
async-safe, idempotent).** Added to the existing `AiMatchingClient` and called
from `CvService.confirm` after the commit; failure is logged, never raised to the
Candidate (the reconcile heals it).

```jsonc
// POST {ai_matching_base}/internal/profile-events
{ "record_id": "uuid", "facts_version_id": "uuid", "occurred_at": "..." }
// 202 { "accepted": true }
```

**C4. Jobs (`ai-matching-service` → `job-service`, sync).** Consumes the
Job_Read_Contract v1 that `referrers-and-jobs` (spec 7) published, as it is.
(Revision 2026-11-20: the first draft of this section invented a different shape
before spec 7 existed; job-service owns the contract and promises not to change
it within `/internal/v1`, so ai-matching adapts.)

```jsonc
// GET {job_base}/internal/v1/jobs?status=Open&is_open=true&limit=100&cursor=...
//   header X-Internal-Api-Key: JOB_SERVICE_INTERNAL_API_KEY (= job-service's JOB_INTERNAL_API_KEY)
// 200 { "items": [ { "id": "uuid", "title": "Backend Engineer", "company_name": "Acme",
//       "location": "Haifa", "is_remote": false, "employment_type": "Full_Time",
//       "seniority": "Junior", "description": "...", "required_skills": ["python"],
//       "nice_to_have_skills": ["kafka"], "status": "Open", "is_open": true,
//       "revision": 3, "updated_at": "...", ...other fields this service ignores } ],
//       "next_cursor": null }
// GET {job_base}/internal/v1/jobs/{id} -> one item; 404 unknown; 401 wrong key
```

There is no `updated_since` filter and the list is newest first. `revision` changes
whenever any field other than `updated_at` changes, so it is the Job input
identifier stored on each Match_Result (7.4). `HttpJobClient` maps the contract's
`JobContractRead` to the service's own `JobRead`:

| `JobRead` | from the contract |
|---|---|
| `job_id` | `id` |
| `version` | `revision` |
| `remote` | `"remote"` if `is_remote`, else unstated (`null`): the contract does not say whether a job that is not remote is on-site or hybrid (revision 2026-11-24) |
| `employment_type`, `seniority`, `location`, texts and skills | as given |
| `status` | `"Open"` only when `status = Open` **and** `is_open`; an `Open` job past its expiry date is `"Closed"` (it accepts no activity and awaits the sweep); `Paused` and `Closed` as given |
| `updated_at` | `updated_at` |

Because the list has no `updated_since`, `HttpJobClient` ignores that argument and
pages through every open job; the reconciler therefore compares the whole open set
on every pass (a few dozen jobs at most in V1), which also notices a job that was
paused, closed or expired without any event. A job id that is not a UUID cannot
exist, so job-service's 422 for it is read as "not found". `JOB_SOURCE_KIND=fixture`
serves `app/fixtures/jobs.json` (invented jobs, 8.8) in the service's own shape and
stays the local default.

**C5. Job-changed event (`job-service` → `ai-matching-service`; spec 7
implements the call).** `POST {ai_matching_base}/internal/job-events`
`{ "job_id", "version", "status", "occurred_at" }` → 202. Optional for
correctness (the reconcile covers it); it exists for immediacy.

**C6. Override timeline event (`ai-matching-service` → `candidate-service`,
sync, internal).**

```jsonc
// POST {candidate_base}/internal/matching/timeline-events
{ "record_id": "uuid", "event_type": "match_override_recommended",
  "actor_id": "acc-admin", "detail": { "job_id": "uuid", "job_title": "...", "score": 61, "band": "Possible_Fit" },
  "idempotency_key": "override_log.id" }
// 204; repeated key -> 204 no-op
```
`candidate-service` adds `TimelineEventType.MATCH_OVERRIDE_RECOMMENDED` and
reuses `TimelineService.append`. The entry is visible only through the existing
admin timeline endpoint, never through Candidate-facing responses (3.7).

**Failure behaviour.** Every client has a configured timeout, fixed error
strings that never embed an internal address (spec 2 pattern), and raises a
service-specific `...UnavailableError`. Snapshot sync failures leave the previous
snapshot in place and mark affected Match_Results Stale; they never surface to a
page as an error, only as the Stale label (7.5, 7.6). C3 and C5 failures are
logged by the caller and healed by the reconcile.

## Components and Interfaces

### ai-matching-service — IdentityClient and auth dependencies

- **Responsibility:** Resolve the caller's session from identity-service and
  enforce roles on the new user-facing routers, with the same 401-before-403
  ordering as `candidate-service`.
- **Location:** `app/clients/identity.py` (`IdentityClient` Protocol +
  `HttpIdentityClient`, a copy of the candidate-service client pattern: `GET
  /auth/me`, fixed error strings, timeout ≤ 10 s); `app/api/deps.py` gains
  `get_current_session`, `require_role`; `app/services/session.py` (`Role`,
  `Session(account_identifier, role)`).
- **Interface:**

```python
class IdentityClient(Protocol):
    async def resolve_session(self, credentials: str) -> Session: ...

def require_role(*allowed: Role) -> Callable[..., Awaitable[Session]]: ...
def require_internal_key(x_internal_key: str = Header(...)) -> None: ...   # internal routers
```

- **Depends on:** identity-service `GET /auth/me`; settings
  `IDENTITY_SERVICE_BASE_URL`, `IDENTITY_CLIENT_TIMEOUT_SECONDS`,
  `INTERNAL_SERVICE_KEY`.

### ai-matching-service — CandidateProfileClient, JobClient, NotesClient

- **Responsibility:** The only places the peers' addresses are known. Consume
  C1, C2, C4 as typed clients; `JobClient` and `NotesClient` have fixture/none
  implementations selected by configuration.
- **Location:** `app/clients/candidate_profiles.py`, `app/clients/jobs.py`
  (`HttpJobClient`, `FixtureJobClient`), `app/clients/notes.py`
  (`HttpNotesClient`, `NoNotesClient`). The existing
  `app/clients/candidate.py` gains `post_timeline_event` (C6).
- **Interface:**

```python
class CandidateProfileClient(Protocol):
    async def list_profiles(self, *, since: datetime | None, cursor: str | None) -> ProfilePage: ...
    async def get_profile(self, record_id: str) -> EligibleProfile | None: ...

class JobClient(Protocol):
    async def list_open_jobs(self, *, updated_since: datetime | None, cursor: str | None) -> JobPage: ...
    async def get_job(self, job_id: str) -> JobRead | None: ...

class NotesClient(Protocol):
    async def ai_usable_notes(self, record_id: str) -> NotesRead: ...   # note bodies + the fingerprint computed here; nothing else exists

class StatusCallbackClient(Protocol):          # existing, extended
    async def post_timeline_event(self, event: TimelineEventOut) -> None: ...
```

- **Depends on:** settings `CANDIDATE_SERVICE_BASE_URL` (existing),
  `JOB_SOURCE_KIND`, `JOB_SERVICE_BASE_URL`, `JOB_SERVICE_INTERNAL_API_KEY`,
  `JOB_FIXTURE_PATH`,
  `NOTES_SOURCE_KIND`, `INTERNAL_SERVICE_KEY` (C1, C6),
  `INTERNAL_AI_NOTES_TOKEN` (C2, sent as `X-Internal-Credential`).

### ai-matching-service — SnapshotSync

- **Responsibility:** Upsert `Candidate_Snapshot` rows from C1 + C2 and
  `Job_Snapshot` rows from C4; build the normalised skill list, the search text
  and the embedding for each; compute the notes fingerprint; mark dependent
  Match_Results Stale when an input identifier changes. Eligibility is applied
  here: a Candidate with `lifecycle_state` Declined or without
  `facts_version_id` is stored with `eligible = false` and excluded from every
  read path (4.3, 5.9).
- **Location:** `app/services/snapshot.py` (no FastAPI imports).
- **Interface:**

```python
class SnapshotSync:
    async def sync_candidate(self, record_id: str) -> CandidateSnapshot | None: ...
    async def sync_candidates(self, *, since: datetime | None) -> int: ...
    async def sync_job(self, job_id: str) -> JobSnapshot | None: ...
    async def sync_jobs(self, *, updated_since: datetime | None) -> int: ...
    async def mark_stale_for_candidate(self, record_id: str) -> int: ...
    async def mark_stale_for_job(self, job_id: str) -> int: ...
```

- **Depends on:** the three clients, `SkillNormalizer`, `EmbeddingClient`, DB.

### ai-matching-service — SkillNormalizer

- **Responsibility:** Map skill strings in English, Arabic and Hebrew, with
  aliases (`k8s`→`kubernetes`, `node`→`node.js`, `بايثون`→`python`,
  `פייתון`→`python`) to canonical tokens; detect skills as whole words in free
  text; report the Evidence location (which fact or field). Pure, deterministic
  (1.11, 2.6).
- **Location:** `app/services/skills.py`; vocabulary in `app/data/skills.json`
  (canonical → aliases per language). Extending the vocabulary is a data change.
- **Interface:**

```python
def normalize(term: str) -> str | None: ...
def find_skills(fields: Mapping[str, str], free_text: str) -> list[SkillEvidence]: ...
# SkillEvidence(skill: str, source_field: str | None, snippet: str, strength: Literal["listed","context","academic"])
```

### ai-matching-service — MatchScorer (deterministic core)

- **Responsibility:** Produce `ScoreBreakdown` for one `(Candidate_Snapshot,
  Job_Snapshot, notes)`: coverage of Required_Skills (weight 55), coverage of
  Nice_To_Have_Skills (15), semantic similarity of the profile embedding to the
  job embedding (15), education/project evidence relevant to the Job (15);
  clamp to 0–100; derive the Band; classify each requirement as Strength (listed
  with context or academic/project evidence), Uncertainty (listed only, no
  context) or Gap (`required` / `nice_to_have`). Years of experience are never
  subtractive (1.8). The same inputs always give the same output (1.11).
- **Location:** `app/services/scorer.py` (pure functions + dataclasses).
- **Interface:**

```python
def score(candidate: CandidateSnapshot, job: JobSnapshot, notes: NotesRead, bands: BandThresholds) -> ScoreBreakdown: ...
def band_for(score: int, bands: BandThresholds) -> Band: ...
# ScoreBreakdown(score: int, band: Band, strengths: list[Strength], gaps: list[Gap], uncertainties: list[Uncertainty], components: dict[str, float])
# Strength(requirement, evidence: EvidenceRef); Gap(requirement, severity); Uncertainty(requirement, evidence)
# EvidenceRef(kind: Literal["fact","profile","note"], key: str, snippet: str)
```

- **Depends on:** `SkillNormalizer`, stored embeddings (cosine via pgvector or
  in-process for the single pair).

### ai-matching-service — Model_Client_Interface (extended)

- **Responsibility:** Phrase, never decide. Three new capabilities, each taking
  structured input and returning structured output whose items cite
  `EvidenceRef` keys from the input. `ground_explanation()` drops any item whose
  cited key is not in the input, and any item that names a skill/employer/date not
  present in the input strings (2.2). The existing `extract()` is unchanged.
- **Location:** `app/services/model_client.py` (`ModelClient` Protocol,
  `StubModelClient` extended; `bedrock` remains a future switch);
  `app/services/grounding.py` for `ground_explanation` and `ground_guidance`.
- **Interface:**

```python
class ModelClient(Protocol):
    async def extract(self, *, raw_text: str) -> list[ExtractedFieldDraft]: ...                # existing
    async def explain(self, *, breakdown: ScoreBreakdown, language: Lang) -> ExplanationDraft: ...   # reason ≤ 3 sentences + items citing EvidenceRef.key
    async def guide(self, *, profile: ProfileFacts, gaps: list[Gap], language: Lang) -> list[GuidanceDraft]: ...
    async def parse_query(self, *, query: str) -> QueryIntent: ...                              # query passed as DATA, structured output only

class EmbeddingClient(Protocol):
    async def embed(self, texts: list[str]) -> list[list[float]]: ...   # fixed dimension EMBEDDING_DIMENSION

def ground_explanation(draft: ExplanationDraft, breakdown: ScoreBreakdown) -> Explanation: ...
def ground_guidance(drafts: list[GuidanceDraft], profile: ProfileFacts, gaps: list[Gap]) -> list[GuidanceItem]: ...
```

- **Local implementations:** `StubModelClient.explain/guide` are template-based
  (deterministic, three languages via the i18n-neutral templates in
  `app/data/templates/{en,ar,he}.json`); `StubModelClient.parse_query` is a
  rule-based parser (list-intent words in EN/AR/HE, skill and location detection
  through `SkillNormalizer`, Job mention by title match). `LocalEmbeddingClient`
  is a deterministic hashed character-n-gram embedding padded to
  `EMBEDDING_DIMENSION` (pure Python; no network, 8.2). *Cloud later (spec 12):*
  Bedrock Claude structured output and Cohere embed-multilingual-v3; config only
  (8.3).
- **Observability:** every call is wrapped by `ModelInvocationLog` recording
  purpose, input identifiers, duration and outcome, never personal data (8.4).

### ai-matching-service — MatchService

- **Responsibility:** Compute and store a `Match_Result` for one pair (scorer →
  model explain → ground → persist with input identifiers); mark Stale; serve
  stored results for Candidate (self shape) and HL_Admin (admin shape, ranking);
  never invoke the model on a read.
- **Location:** `app/services/matching.py`.
- **Interface:**

```python
class MatchService:
    async def compute(self, *, record_id: str, job_id: str) -> MatchResult: ...                 # idempotent per input identifiers (7.7)
    async def get_self(self, *, session: Session, job_id: str) -> MatchSelfView | NotConfirmed: ...
    async def list_self(self, *, session: Session) -> list[MatchSelfView]: ...                  # open jobs only
    async def ranking(self, *, job_id: str, band: Band | None) -> list[MatchAdminView]: ...      # eligible only, ordered
    async def request_recompute(self, *, record_id: str, job_id: str) -> None: ...             # enqueue; admin "recompute" (4.8)
```

- **Depends on:** `MatchScorer`, `ModelClient`, `EmbeddingClient`, `JobQueue`,
  DB, `BandThresholds` from settings.

### ai-matching-service — GuidanceService

- **Responsibility:** Build CV_Guidance: deterministic candidates (required Gaps
  for the target Job or the most frequent Required_Skills across open Jobs,
  missing profile sections, skills listed without context) → `model.guide` →
  `ground_guidance` → at most seven items, each with `why` (3.3, 3.4). A Job's
  guidance holds only what is particular to that Job (its Gaps and the
  listed-only skills it asks for); missing sections and the other listed-only
  skills stay in the general guidance, which the page shows above the Jobs, and
  no list holds the same tip twice (issue #82). Stored
  per `(record_id, job_id | null)` with input identifiers; recomputed on confirm
  and on job change through the worker.
- **Location:** `app/services/guidance.py`.
- **Interface:**

```python
class GuidanceService:
    async def compute(self, *, record_id: str, job_id: str | None) -> CvGuidance: ...
    async def get_self(self, *, session: Session, job_id: str | None) -> CvGuidanceSelf | NotConfirmed: ...
```

### ai-matching-service — SearchService

- **Responsibility:** Admin_Search: apply Filters as SQL predicates over
  `candidate_snapshot` (eligible only); for a Natural_Language_Query obtain a
  `QueryIntent` (`list`/`rank`, skills, locations, job reference, free text),
  answer `list` intents exhaustively from the normalised columns (5.3), rank the
  rest by reciprocal-rank fusion of full-text rank and vector similarity, rank by
  Match_Result when a Job is referenced (5.4); attach a `Search_Explanation`
  naming matched Filters and facts with Evidence (5.6); return "no match" rather
  than a nearest neighbour when no predicate, skill or lexical match holds (5.7).
  The query string is only ever data: it is passed to `parse_query` as a field of
  a structured input and never concatenated into instructions (5.8).
- **Location:** `app/services/search.py`.
- **Interface:**

```python
class SearchService:
    async def search(self, *, filters: SearchFilters, query: str | None, page: Page) -> SearchResultPage: ...
```

### ai-matching-service — ShortlistService

- **Responsibility:** The Recommendation_Action. Check the stored Band; below
  Recommended without `confirm_below_threshold` → raise
  `BelowThresholdConfirmation(score, band)` (mapped to 409 with the values, 4.4);
  with confirmation → insert `Job_Shortlist`, insert `Override_Log`, post C6
  (4.5); declined (no request) records nothing (4.6).
- **Location:** `app/services/shortlist.py`.
- **Interface:**

```python
class ShortlistService:
    async def recommend(self, *, session: Session, job_id: str, record_id: str, confirm_below_threshold: bool) -> ShortlistEntry: ...
    async def list_for_job(self, *, job_id: str) -> list[ShortlistEntry]: ...
```

### ai-matching-service — MatchWorker and Reconciler

- **Responsibility:** `MatchWorker.handle(task_id)` processes a `Match_Task`
  (`kind` ∈ `candidate_changed`, `job_changed`, `pair`): sync the snapshot(s),
  compute every affected pair and guidance, bounded by `MATCH_MAX_ATTEMPTS` with
  the last good result kept Stale on failure (7.1, 7.2, 7.6). `Reconciler` runs
  every `MATCH_RECONCILE_INTERVAL_SECONDS`: pulls C1 and C4 with `since`, enqueues
  tasks for changed identifiers. Both run in-process with `LocalQueue`, as
  `ParseWorker` does; SQS later.
- **Location:** `app/worker/match_worker.py`, `app/worker/reconciler.py`;
  registered in `app/main.py` lifespan next to `ParseWorker`.
- **Interface:**

```python
class MatchWorker:
    async def handle(self, task_id: UUID) -> None: ...
class Reconciler:
    async def run_once(self) -> ReconcileReport: ...
    async def start(self) -> None: ...
    async def stop(self) -> None: ...
```

### ai-matching-service — routers

- **Responsibility:** Thin routers; role dependency at the router plus the
  row-level rule in the service (`structure.md` pattern).
- **Location:** `app/api/matches.py`, `app/api/guidance.py`, `app/api/search.py`,
  `app/api/admin_matching.py`, `app/api/internal_events.py`; all included in
  `app/api/router.py`.
- **Interface (sketch):**

```python
# Candidate (require_role(Role.CANDIDATE); service applies the own-record rule)
@router.get("/matches/me")                                  -> list[MatchSelf]            # open jobs with own score (3.1)
@router.get("/matches/me/jobs/{job_id}")                    -> MatchSelf | NotConfirmedOut
@router.get("/guidance/me")                                 -> CvGuidanceSelf | NotConfirmedOut
@router.get("/guidance/me/jobs/{job_id}")                   -> CvGuidanceSelf | NotConfirmedOut

# HL_Admin (require_role(Role.HL_ADMIN))
@router.get("/admin/jobs/{job_id}/ranking")                 -> list[MatchAdmin]           # ordered, ?band= filter (4.1, 4.2)
@router.post("/admin/jobs/{job_id}/ranking/recompute")      -> 202                        # (4.8)
@router.post("/admin/jobs/{job_id}/shortlist")              -> ShortlistEntryOut | 409 BelowThresholdOut   # (4.4, 4.5)
@router.get("/admin/jobs/{job_id}/shortlist")               -> list[ShortlistEntryOut]
@router.post("/admin/search")                               -> SearchResultPageOut       # body: filters + query (5.x)
@router.get("/admin/candidates/{record_id}/matches")        -> list[MatchAdmin]          # all jobs for one candidate

# Internal (require_internal_key); ingress must not route /internal/* publicly
@router.post("/internal/profile-events", status_code=202)   # C3
@router.post("/internal/job-events", status_code=202)       # C5
```

### candidate-service — internal matching contract (C1, C6)

- **Responsibility:** Expose eligible confirmed profiles and accept the override
  timeline event. AI-usable notes are not served here: C2 is spec 6's
  AI_Notes_Contract (`app/api/internal_ai_notes.py`). Erased records are absent
  from both C1 and C6.
- **Location:** `app/api/internal_matching.py` (new router, prefix `/internal/
  matching`), `app/services/matching_export.py` (builds `EligibleProfile` from
  `CandidateRecord` + `CvService.current_confirmed_facts`, excluding contact
  fields), `TimelineEventType.MATCH_OVERRIDE_RECOMMENDED` in `app/models/enums.py`.
  `app/clients/ai_matching.py` gains `notify_profile_confirmed` (C3), called at
  the end of `CvService.confirm` after commit, errors logged.
- **Interface:**

```python
class MatchingExportService:
    async def list_eligible(self, *, since: datetime | None, cursor: str | None, limit: int) -> EligibleProfilePage: ...
    async def get_eligible(self, *, record_id: UUID) -> EligibleProfile | None: ...
    async def append_override_event(self, *, event: TimelineEventIn) -> None: ...  # idempotent on idempotency_key

class AiMatchingClient(Protocol):            # existing, extended
    async def notify_profile_confirmed(self, *, record_id: UUID, facts_version_id: UUID) -> None: ...
```

### Frontend

- **Responsibility:** Three pages and their hooks, all strings via i18n keys in
  `en.json`, `ar.json`, `he.json`, RTL-safe; no authoritative gate in the UI.
- **Location:** `frontend/src/pages/CandidateMatchesPage.tsx` (route
  `/candidate/matches`, Candidate guard): list of open Jobs with own score, Band
  badge, expandable Match_Explanation (reason, Strengths, Gaps, Uncertainties),
  a CV_Guidance panel (general and per Job); `frontend/src/pages/
  AdminJobRankingPage.tsx` (route `/admin/jobs/:jobId/ranking`): ordered table,
  Band filter, Stale label with recompute button, "Recommend" action with the
  soft-confirmation dialog on 409; `frontend/src/pages/AdminSearchPage.tsx`
  (route `/admin/search`): Filters form + query box, results with
  Search_Explanation, "no match" state. API module `frontend/src/lib/matching/
  matchingApi.ts` (base `/ai`), hooks `useMatching.ts`. Components `BandBadge`,
  `ExplanationList`, `GuidanceList`, `BelowThresholdDialog`.
- **Depends on:** the `/api/ai` proxy already configured in `vite.config.ts`.

### Security

- User-facing routers authenticate through identity-service exactly as
  `candidate-service` does (bearer token → `GET /auth/me`); 401 precedes 403.
- The AI_Notes_Contract (C2) keeps the guard spec 6 gave it: the
  `X-Internal-Credential` header equal to `INTERNAL_AI_NOTES_TOKEN`, with no code
  default, so the contract is disabled until the token is configured.
- The internal routers this spec adds (`/internal/matching/*` in
  `candidate-service`, `/internal/*-events` in `ai-matching-service`) require the
  `X-Internal-Key` header equal to `INTERNAL_SERVICE_KEY` (constant-time compare),
  a shared local secret with a dev default documented in both `.env.example`s;
  infra-baseline replaces it with network policy and SSM. Production ingress must
  not route `/internal/*` publicly (same rule as the existing `/internal/` and
  `/parse-jobs` paths).
- A Natural_Language_Query is bounded (≤ 500 characters), stored only in the
  invocation log as a hash, and never interpolated into an instruction string.

## Data Models

### ai-matching-service (own schema; one additive Alembic revision `0004_matching`)

```python
# app/models/candidate_snapshot.py
class CandidateSnapshot(Base):
    record_id: Mapped[str]                 # PK; candidate-service id, opaque
    account_identifier: Mapped[str]        # indexed; row-level rule for Candidate endpoints
    lifecycle_state: Mapped[str]
    eligible: Mapped[bool]                 # not Declined AND facts_version_id present (4.3, 5.9)
    facts_version_id: Mapped[str | None]   # input identifier (7.4)
    profile: Mapped[dict]                  # JSONB: name, location, years, desired_title, key_skills, languages, summary; NO contact fields
    facts: Mapped[dict]                    # JSONB: Confirmed_CV_Facts.facts verbatim
    skills: Mapped[list[str]]              # ARRAY(Text), canonical tokens; GIN index (exhaustive list queries)
    location_norm: Mapped[str | None]      # canonical city token
    years_experience: Mapped[int | None]
    search_text: Mapped[str]               # profile + facts + ai-usable note texts, flattened
    search_tsv                              # tsvector GENERATED from search_text ('simple'); GIN index
    embedding: Mapped[list[float]]         # Vector(EMBEDDING_DIMENSION); pgvector cosine index (ivfflat) when rows > 1000, else seq scan
    notes_fingerprint: Mapped[str]         # "none" until spec 6
    synced_at: Mapped[datetime]

# app/models/job_snapshot.py
class JobSnapshot(Base):
    job_id: Mapped[str]                    # PK
    version: Mapped[int]                   # input identifier (7.4)
    status: Mapped[str]                    # Open / Paused / Closed
    title, company_name, location, remote, employment_type, seniority, description
    required_skills: Mapped[list[str]]     # canonical tokens
    nice_to_have_skills: Mapped[list[str]]
    embedding: Mapped[list[float]]         # Vector(EMBEDDING_DIMENSION)
    synced_at: Mapped[datetime]

# app/models/match_result.py
class MatchResult(Base):
    id: Mapped[UUID]
    record_id: Mapped[str]; job_id: Mapped[str]          # UniqueConstraint(record_id, job_id)
    score: Mapped[int]                                   # CHECK 0..100
    band: Mapped[Band]                                   # enum: Recommended / Possible_Fit / Stretch
    explanation: Mapped[dict]                            # JSONB {reason, strengths[], gaps[], uncertainties[]}, every item carries evidence{kind,key,snippet}
    components: Mapped[dict]                             # JSONB score breakdown (reproducibility, NFR 2.2)
    facts_version_id: Mapped[str]; job_version: Mapped[int]; notes_fingerprint: Mapped[str]   # inputs (7.4)
    stale: Mapped[bool]
    computed_at: Mapped[datetime]
    failure_count: Mapped[int]                           # bounded retries (7.6)
    # Invariant: (facts_version_id, job_version, notes_fingerprint) equal to the snapshots' current values <=> stale = false

# app/models/cv_guidance.py
class CvGuidance(Base):
    id: Mapped[UUID]
    record_id: Mapped[str]; job_id: Mapped[str | None]   # UniqueConstraint(record_id, job_id) (NULLS NOT DISTINCT)
    items: Mapped[list[dict]]                            # JSONB ≤ 7 items {priority, title, why, evidence}
    facts_version_id: Mapped[str]; job_version: Mapped[int | None]
    stale: Mapped[bool]; computed_at: Mapped[datetime]

# app/models/shortlist.py
class JobShortlist(Base):
    id: Mapped[UUID]; job_id: Mapped[str]; record_id: Mapped[str]   # UniqueConstraint(job_id, record_id)
    actor_account_identifier: Mapped[str]; created_at: Mapped[datetime]

class OverrideLog(Base):
    id: Mapped[UUID]; job_id: Mapped[str]; record_id: Mapped[str]
    actor_account_identifier: Mapped[str]; score: Mapped[int]; band: Mapped[Band]
    created_at: Mapped[datetime]                         # append-only; no update/delete path (NFR 2.1)

# app/models/match_task.py  (same shape as ParseJob)
class MatchTask(Base):
    id: Mapped[UUID]; kind: Mapped[MatchTaskKind]       # candidate_changed / job_changed / pair / reconcile
    record_id: Mapped[str | None]; job_id: Mapped[str | None]
    status: Mapped[MatchTaskStatus]                      # queued / processing / done / failed
    attempts: Mapped[int]; created_at; updated_at
    # UniqueConstraint(kind, record_id, job_id, status) WHERE status in (queued, processing): one pending task per target (7.7)

# app/models/model_invocation.py
class ModelInvocation(Base):
    id: Mapped[UUID]; purpose: Mapped[str]              # explain / guide / parse_query / embed
    input_ids: Mapped[dict]                              # JSONB identifiers only (record_id, job_id, query_hash); no personal data (8.4)
    duration_ms: Mapped[int]; outcome: Mapped[str]       # ok / grounded_dropped:n / error
    created_at: Mapped[datetime]
```

Dependency named by this design: `pgvector` (Python package, MIT) for the
`Vector` SQLAlchemy type. No other new runtime dependency; the local embedding and
full-text search use the standard library and Postgres built-ins.

### candidate-service (additive)

```python
# app/models/enums.py  (ADDED)
TimelineEventType.MATCH_OVERRIDE_RECOMMENDED = "match_override_recommended"
# detail JSONB carries job_id, job_title, score, band, idempotency_key; actor_id = the HL_Admin
```
No new table in `candidate-service` for this spec. Notes are spec 6's two
separate tables (`admin_note_ai_usable`, `admin_note_human_only`); this spec
reads neither directly and reaches AI-usable notes only through C2.

### Pydantic schemas (ai-matching-service `app/schemas/matching.py`)

```python
class EvidenceOut(BaseModel): kind: Literal["fact","profile","note"]; key: str; snippet: str
class StrengthOut(BaseModel): requirement: str; evidence: EvidenceOut
class GapOut(BaseModel): requirement: str; severity: Literal["required","nice_to_have"]
class UncertaintyOut(BaseModel): requirement: str; evidence: EvidenceOut
class ExplanationSelf(BaseModel): reason: str; strengths: list[StrengthOut]; gaps: list[GapOut]; uncertainties: list[UncertaintyOut]
class ExplanationAdmin(ExplanationSelf): components: dict[str, float]                      # breakdown, admin only
class JobSummaryOut(BaseModel): job_id: str; title: str; company_name: str; location: str | None; remote: str | None; status: str
class MatchSelf(BaseModel): job: JobSummaryOut; score: int; band: Band; explanation: ExplanationSelf; stale: bool; computed_at: datetime
class MatchAdmin(BaseModel): record_id: str; full_name: str; lifecycle_state: str; score: int; band: Band; explanation: ExplanationAdmin; stale: bool; computed_at: datetime; job: JobSummaryOut | None = None  # set by GET /admin/candidates/{record_id}/matches (18.1)
class NotConfirmedOut(BaseModel): status: Literal["cv_not_confirmed"]
class GuidanceItemOut(BaseModel): priority: int; title: str; why: str; evidence: EvidenceOut | None
class CvGuidanceSelf(BaseModel): job: JobSummaryOut | None; items: list[GuidanceItemOut]; stale: bool
class ShortlistIn(BaseModel): record_id: str; confirm_below_threshold: bool = False
class BelowThresholdOut(BaseModel): error: ErrorBody  # code "below_threshold_confirmation_required", detail {score, band}
class SearchFiltersIn(BaseModel): skills: list[str] = []; education: str | None; location: str | None; lifecycle_state: str | None; min_years: int | None; available: bool | None
class SearchIn(BaseModel): filters: SearchFiltersIn; query: str | None = Field(max_length=500); page: int = 1; page_size: int = Field(default=25, le=100)
class SearchExplanationOut(BaseModel): matched_filters: list[str]; matched_facts: list[EvidenceOut]; job_band: Band | None
class SearchHitOut(BaseModel): record_id: str; full_name: str; lifecycle_state: str; rank_score: float; explanation: SearchExplanationOut
class SearchResultPageOut(BaseModel): items: list[SearchHitOut]; total: int; intent: Literal["filter","list","rank"]; no_match: bool
```
Candidate-facing schemas contain no `record_id` of other Candidates, no notes,
no components and no ranking position (3.7, NFR 1.3). Error responses use the
spec-2 envelope `{ "error": { "code", "message", "field?" , "detail?" } }`.

## Sequence / Data Flow

### Confirm → recompute → Candidate sees the score

```mermaid
sequenceDiagram
    participant C as Candidate
    participant CS as candidate-service
    participant AM as ai-matching API
    participant Q as JobQueue
    participant W as MatchWorker
    participant M as ModelClient (stub/bedrock)
    C->>CS: POST /candidates/me/cv/versions/{v}/confirm
    CS->>CS: ConfirmedCvFacts persisted, timeline entry, commit (spec 4)
    CS-)AM: POST /internal/profile-events {record_id, facts_version_id}   (C3; failure logged)
    AM->>Q: enqueue MatchTask(candidate_changed)
    AM-->>CS: 202
    Q->>W: handle(task)
    W->>CS: GET /internal/matching/profiles/{record_id}  (C1) + GET /internal/candidates/{record_id}/ai-notes (C2)
    W->>W: SnapshotSync.sync_candidate -> embedding, skills, search_text; mark old results Stale
    loop every open Job_Snapshot
        W->>W: MatchScorer.score -> breakdown
        W->>M: explain(breakdown, lang)
        M-->>W: ExplanationDraft
        W->>W: ground_explanation -> drop ungrounded items; persist MatchResult (stale=false)
    end
    W->>M: guide(profile, gaps)  -> ground_guidance -> persist CvGuidance
    C->>AM: GET /matches/me
    AM->>AM: resolve session (identity), own-record rule, eligible only
    AM-->>C: list[MatchSelf]  (stored rows; no model call)
```

### Admin recommend below threshold

```mermaid
sequenceDiagram
    participant A as HL_Admin
    participant AM as ai-matching API
    participant CS as candidate-service
    A->>AM: POST /admin/jobs/{job}/shortlist {record_id}
    AM->>AM: band = Possible_Fit, confirm_below_threshold = false
    AM-->>A: 409 below_threshold_confirmation_required {score: 61, band}
    A->>AM: POST ... {record_id, confirm_below_threshold: true}
    AM->>AM: insert JobShortlist + OverrideLog (one transaction)
    AM->>CS: POST /internal/matching/timeline-events (C6, idempotency_key = override_log.id)
    CS-->>AM: 204
    AM-->>A: 201 ShortlistEntryOut
```

### Admin search, list intent

1. `POST /admin/search {filters:{}, query:"which candidates know Kubernetes and live in Haifa?"}`
2. `parse_query` (query as data) → `QueryIntent(kind="list", skills=["kubernetes"], locations=["haifa"])`.
3. `SearchService` runs `SELECT ... WHERE eligible AND skills @> '{kubernetes}' AND location_norm = 'haifa'` → every match (5.3).
4. Each hit gets `Search_Explanation(matched_facts=[evidence for kubernetes from facts.skill_3 ...])`.
5. No hits → `{items: [], no_match: true}` (5.7).

### Admin search, rank intent

Full-text rank (`ts_rank` over `search_tsv`) and vector similarity
(`embedding <=> query_embedding`) each produce a top-50; reciprocal-rank fusion
(k = 60) orders them; when `QueryIntent.job_id` is set the order is the
Match_Result score for that Job and the Band is attached (5.4). A hit is kept only
if it has at least one lexical or skill match or a similarity above
`SEARCH_MIN_SIMILARITY` (default 0.25); otherwise `no_match` (5.7).

## Error Handling

All API errors use the spec-2 envelope; 401 precedes 403 (auth-before-authz).

| Situation | Detection | Response | Requirement |
|---|---|---|---|
| Candidate asks score/guidance before any Confirmed version | snapshot `facts_version_id` null | 200 `NotConfirmedOut{status: cv_not_confirmed}` with a localized hint | 1.9, 3.5 |
| Candidate not Approved_Active asks for job scores | lifecycle in snapshot | 403 forbidden; nothing about Jobs returned | 3.8 |
| Candidate requests another Candidate's match or guidance | own-record rule (account_identifier) | 404 not-found (existence undisclosed) | 3.6 |
| Job not Open at compute time | `JobSnapshot.status` | no new Match_Result; existing one served `stale=true` | 1.10 |
| Model output cites unknown evidence or names an unknown skill/employer/date | `ground_explanation` / `ground_guidance` | item dropped; `outcome=grounded_dropped:n` logged | 2.2 |
| Recommend below Recommended without confirmation | `ShortlistService` band check | 409 `below_threshold_confirmation_required` with score + band; nothing written | 4.4, 4.6 |
| Recommend with confirmation | same | 201; shortlist + override log in one transaction; C6 posted | 4.5 |
| C6 timeline post fails | `CandidateServiceUnavailableError` | shortlist + override kept; event retried by a `MatchTask(kind=timeline_retry)` up to `MATCH_MAX_ATTEMPTS`; failure logged | 4.5, NFR 2.1 |
| Non-admin calls Admin_Search or ranking | `require_role` | 403 | 5.10 |
| Query longer than 500 chars | schema | 422 naming the field | 5.8 |
| Query text looks like an instruction | none needed: query is data, structured output only | normal search behaviour | 5.8 |
| No candidate matches filters/query | empty result set / below similarity floor | 200 `no_match=true`, empty items | 5.7 |
| Peer unavailable during snapshot sync | client `...UnavailableError` | previous snapshot kept; affected results marked Stale; task retried, bounded | 7.5, 7.6 |
| Model/embedding call fails during compute | exception in worker | last good Match_Result kept Stale; `failure_count += 1`; retry ≤ `MATCH_MAX_ATTEMPTS`; then logged and left Stale | 7.6 |
| Duplicate event / reconcile overlap | partial unique index on pending `MatchTask` + input-identifier equality check | no second compute for unchanged inputs | 7.7 |
| Unknown `MODEL_CLIENT_KIND`, `EMBEDDING_CLIENT_KIND`, `JOB_SOURCE_KIND`, `NOTES_SOURCE_KIND` | factory at startup | process fails to start naming supported values | 8.6 |
| Internal endpoint without valid `X-Internal-Key` | `require_internal_key` | 401; nothing processed | Security |
| `NOTES_SOURCE_KIND=http` without `INTERNAL_AI_NOTES_TOKEN` | settings validation at startup | process fails to start naming the missing key | 8.6 |
| C2 refused (401/403) or unavailable | `CandidateServiceUnavailableError` in `HttpNotesClient` | snapshot keeps its previous notes and fingerprint; sync retried by the reconcile | 6.4, 7.6 |
| Any attempt to pass a note not from C2 into a model input | type system: `NotesRead` is the only notes type and is produced only by `NotesClient` | not constructible; guarded by test 6.5/6.6 | 6.1, 6.6 |

The frontend maps 401 → sign-in, 403 → not-authorized, 404 on self endpoints →
"not available", 409 `below_threshold_confirmation_required` → the confirmation
dialog, `stale=true` → the Stale label with a recompute button (admin) or a
"being updated" note (candidate).

## Testing Strategy

Per-service commands from each affected service directory
(`backend/services/ai-matching-service/`, `backend/services/candidate-service/`):
`uv run ruff check . && uv run ruff format --check . && uv run mypy . && uv run
pytest`. Frontend from `frontend/`: `npm run lint && npm run format:check && npm
run typecheck && npm run test && npm run build`.

**Unit tests (no database).**
- `band_for`: boundaries 69/70, 49/50 with default and custom thresholds (1.2).
- `MatchScorer.score`: required gap lowers score and appears with severity
  `required` (1.5); nice-to-have gap (1.6); listed-without-context →
  Uncertainty (1.7); academic/project evidence counts as Strength and years are
  never subtractive (1.8); range 0–100 (1.1); determinism (1.11).
- `SkillNormalizer`: aliases, EN/AR/HE equivalents, whole-word detection (2.6).
- `ground_explanation` / `ground_guidance`: items citing unknown evidence or
  naming unknown skills/employers/dates are dropped (2.2, 2.3); every surviving
  Strength/Uncertainty carries Evidence (2.1).
- `StubModelClient.parse_query`: list vs rank intent in three languages, skill
  and location extraction, job reference; instruction-like text yields a plain
  intent (5.8).
- Guidance: ≤ 7 items, each with `why`; job-specific guidance prioritises that
  Job's gaps (3.3, 3.4).
- Schemas: `MatchSelf` has no components, notes, record ids or ranking;
  `MatchAdmin` has components (3.7, NFR 1.2, NFR 1.3).
- Config: unknown kinds fail startup; every key has a default (8.5, 8.6).
- Clients: fixed error strings never contain the base URL.

**Property-based tests (Hypothesis, ≥ 100 examples each, tagged
`# Feature: matching-and-scoring, Property n`).**
- P1 score ∈ [0,100] and band consistent with thresholds for any snapshot pair.
- P2 same inputs → identical `ScoreBreakdown` (1.11).
- P3 every Required_Skill is exactly one of Strength / Gap(required) /
  Uncertainty (1.5, 1.7).
- P4 adding years of experience never lowers the score (1.8).
- P5 any ExplanationDraft, after grounding, cites only input evidence keys (2.1, 2.2).
- P6 for any human-only text injected into a fake `candidate-service`, that text
  is absent from `search_text`, `facts`, `profile`, the embedding input and every
  recorded model input (6.1, 6.5).
- P7 list-intent search returns exactly the set of eligible snapshots satisfying
  the predicates (5.1, 5.3).

**Integration tests (marked `integration`, skipped when `DATABASE_URL` unset).**
- Snapshot sync from a fake C1/C2/C4 → compute → `GET /matches/me` and ranking
  ordering (Band then score) (4.1); Declined / no-facts candidates excluded (4.3,
  5.9); not-Approved candidate gets 403 (3.8).
- Event → task → recompute; previous result Stale during recompute; job edit
  recomputes all pairs; no recompute when inputs unchanged (7.1, 7.2, 7.5, 7.7).
- Failure injection in `ModelClient`: last good result kept Stale, bounded
  retries (7.6).
- Shortlist: 409 then 201 with confirmation; `OverrideLog` row; C6 posted with
  idempotency key; declined confirmation writes nothing (4.4–4.6).
- Admin search: filters-only, list intent exhaustive, rank intent with job
  reference uses match scores, `no_match` path, 403 for non-admin (5.x).
- Read endpoints never call the model: a counting `ModelClient` fake asserts zero
  invocations across `GET` requests (7.3).
- Alembic `upgrade head` applies `0004_matching`; the `vector` type resolves
  against the compose database.
- candidate-service: C1 excludes contact fields, unconfirmed facts and erased
  records; the export module imports no note model; C6 idempotent 204;
  `confirm` calls `notify_profile_confirmed` and still succeeds when ai-matching
  is down. C2 is covered by spec 6's own contract tests.

**Contract tests.** Each typed client against a stub of the peer's published
contract with fault fixtures (timeout, 5xx, connection refused): `CandidateProfileClient`
(C1), `HttpNotesClient` (C2), `HttpJobClient` (C4), `post_timeline_event` (C6),
`notify_profile_confirmed` (C3); `FixtureJobClient` serves the invented jobs
file and validates it against `JobRead`.

**Evaluation set (8.7).** `tests/evals/matching_eval.json`: at least ten invented
Candidate–Job pairs with expected Band, expected `required` Gaps and five
Natural_Language_Queries with expected result sets; `tests/evals/test_eval_set.py`
runs them with the stub model and fails on any regression. Printed as a
scoreboard so a scoring change is measured before merge.

**Frontend (Vitest + Testing Library).** `CandidateMatchesPage`: score, band
badge, explanation lists, not-confirmed state, guidance panel; `AdminJobRankingPage`:
order, band filter, stale label + recompute, 409 → dialog → confirm → success;
`AdminSearchPage`: filters, query, results with explanation, no-match state. All
strings from the three locale files; RTL render check with `dir="rtl"`.

**Manual acceptance.** PRD A1 (unconfirmed CV absent from search), A5 (human-only
note never matches), A7 (below-70 recommend shows confirmation and logs with the
admin's name) run on the local stack with `docker compose up`.

## Requirements Traceability

| Requirement | Design element(s) |
|---|---|
| 1.1 | `MatchService.compute`, `MatchScorer.score`, `MatchSelf`/`MatchAdmin` |
| 1.2 | `band_for`, `BandThresholds` config (70/50 defaults) |
| 1.3 | `MatchScorer` inputs: `CandidateSnapshot` (profile + facts), `JobSnapshot`, `NotesRead` only |
| 1.4 | `Explanation*` schemas; `explain()` reason ≤ 3 sentences enforced by `ground_explanation` |
| 1.5 | `MatchScorer` gap classification `required` |
| 1.6 | `MatchScorer` gap classification `nice_to_have` |
| 1.7 | `SkillEvidence.strength == "listed"` → Uncertainty |
| 1.8 | scorer weights (no subtractive years), `strength == "academic"` counts as evidence |
| 1.9 | `NotConfirmedOut` path in `MatchService.get_self` |
| 1.10 | `JobSnapshot.status` check; Stale served |
| 1.11 | deterministic scorer; P2 |
| 2.1 | `EvidenceRef` on Strength/Uncertainty; `ground_explanation` |
| 2.2 | `ground_explanation`, `ground_guidance`, `ModelInvocation.outcome` |
| 2.3 | gaps never written to snapshots; `MatchScorer` read-only over snapshots |
| 2.4 | no write client to records/facts/jobs except C6 timeline event; data-ownership section |
| 2.5 | `language` parameter on `explain`/`guide`; templates in en/ar/he |
| 2.6 | `SkillNormalizer` multilingual aliases |
| 3.1 | `GET /matches/me`, `GET /matches/me/jobs/{job_id}`, Approved_Active rule |
| 3.2 | no score gate anywhere; frontend shows no warning (apply flow is spec 8) |
| 3.3 | `GuidanceService` ≤ 7 items with `why` |
| 3.4 | `GuidanceService.compute(job_id)` prioritises that Job's gaps |
| 3.5 | `NotConfirmedOut` on guidance endpoints |
| 3.6 | own-record rule by `account_identifier`; 404 |
| 3.7 | `MatchSelf` / `CvGuidanceSelf` shapes; timeline event admin-only |
| 3.8 | lifecycle check → 403 |
| 4.1 | `MatchService.ranking` ordering; `GET /admin/jobs/{job_id}/ranking` |
| 4.2 | `MatchAdmin` fields; `?band=` filter; frontend re-sort |
| 4.3 | `CandidateSnapshot.eligible` |
| 4.4 | `ShortlistService.recommend` → 409 `BelowThresholdOut` |
| 4.5 | `JobShortlist` + `OverrideLog` transaction; C6 |
| 4.6 | no write without confirmation |
| 4.7 | no state-changing path on scores; ownership section |
| 4.8 | `stale` on `MatchAdmin`; `POST .../ranking/recompute` |
| 5.1 | `SearchService` filter predicates over snapshot columns |
| 5.2 | hybrid rank + `SearchExplanationOut` |
| 5.3 | list intent → exhaustive SQL over `skills` / `location_norm` |
| 5.4 | `QueryIntent.job_id` → order by Match_Result, `job_band` |
| 5.5 | `parse_query` and normaliser in EN/AR/HE; `search_tsv` 'simple' config |
| 5.6 | `SearchExplanationOut.matched_filters/matched_facts` with Evidence |
| 5.7 | `no_match` and similarity floor |
| 5.8 | query as data in `parse_query`; length bound; rule-based stub |
| 5.9 | `eligible` flag; C1 returns null facts until Confirmed |
| 5.10 | `require_role(Role.HL_ADMIN)` on `/admin/search` |
| 6.1 | C2 reads only the AI-usable note table at the owner (spec 6); `NotesRead` the only notes type |
| 6.2 | P6; integration test with injected human-only text |
| 6.3 | notes in `search_text`/scorer; `EvidenceOut.kind == "note"` only in admin shapes |
| 6.4 | `notes_fingerprint` change → `mark_stale_for_candidate` + resync |
| 6.5 | P6 automated check, runnable without a cloud account |
| 6.6 | type-level impossibility + test that constructing a model input from raw note text is rejected |
| 7.1 | C3 → `MatchTask(candidate_changed)` → recompute all open jobs; Stale meanwhile |
| 7.2 | C5 / reconcile → `MatchTask(job_changed)` |
| 7.3 | read endpoints serve stored rows; counting-fake test |
| 7.4 | input identifiers on `MatchResult` and `CvGuidance` |
| 7.5 | `stale` flag served with label |
| 7.6 | `failure_count`, `MATCH_MAX_ATTEMPTS`, last good kept |
| 7.7 | pending-task unique index + input-identifier equality check |
| 7.8 | indexed snapshot columns (GIN on `skills`, `search_tsv`); eval harness timing |
| 8.1 | `ModelClient` + `EmbeddingClient` factories selected by config |
| 8.2 | `StubModelClient`, `LocalEmbeddingClient`, `FixtureJobClient`, `NoNotesClient` |
| 8.3 | kinds switch; business logic unaware of implementation |
| 8.4 | `ModelInvocation` log without personal data |
| 8.5 | config table below; `.env.example` entries |
| 8.6 | factories raise at startup |
| 8.7 | `tests/evals/` set + runner |
| 8.8 | `app/fixtures/jobs.json` and test data invented; no real CV |
| NFR 1.1 | router role dependency + service row-level rule |
| NFR 1.2 | `MatchSelf` vs `MatchAdmin`, `CvGuidanceSelf` |
| NFR 1.3 | C1 excludes contacts; schemas carry no internal addresses |
| NFR 2.1 | `OverrideLog` append-only; C6 timeline entry |
| NFR 2.2 | `components` + input identifiers on `MatchResult` |
| NFR 3 | i18n keys in three locale files; RTL tests |
| NFR 4 | stored reads, indexes; integration timing assertion |

### New configuration keys

**`ai-matching-service`** (every key has a local default; documented in `.env.example`):

| Key | Purpose | Local default |
|---|---|---|
| `IDENTITY_SERVICE_BASE_URL` | session resolution | `http://localhost:8001` |
| `IDENTITY_CLIENT_TIMEOUT_SECONDS` | ≤ 10 | `5` |
| `INTERNAL_SERVICE_KEY` | `X-Internal-Key` on C1, C3, C5, C6 | `dev-internal-key` |
| `JOB_SOURCE_KIND` | `fixture` / `http` | `fixture` |
| `JOB_SERVICE_BASE_URL` | C4 base | `http://localhost:8003` |
| `JOB_SERVICE_INTERNAL_API_KEY` | C4 credential sent as `X-Internal-Api-Key`; must equal job-service's `JOB_INTERNAL_API_KEY` | `local-dev-job-internal-key` |
| `JOB_FIXTURE_PATH` | invented jobs file | `app/fixtures/jobs.json` |
| `NOTES_SOURCE_KIND` | `none` / `http` | `none` |
| `INTERNAL_AI_NOTES_TOKEN` | C2 credential sent as `X-Internal-Credential`; required when `NOTES_SOURCE_KIND=http`; no code default | (empty) |
| `EMBEDDING_CLIENT_KIND` | `local` / `bedrock` | `local` |
| `EMBEDDING_DIMENSION` | vector width | `1024` |
| `BAND_RECOMMENDED_MIN` | Recommended threshold | `70` |
| `BAND_POSSIBLE_MIN` | Possible_Fit threshold | `50` |
| `MATCH_RECONCILE_INTERVAL_SECONDS` | reconcile cadence; `0` disables | `300` |
| `MATCH_MAX_ATTEMPTS` | bounded retries | `3` |
| `SEARCH_MIN_SIMILARITY` | no-match floor for rank intent | `0.25` |
| `SEARCH_PAGE_SIZE_MAX` | cap | `100` |

**`candidate-service`:** `INTERNAL_SERVICE_KEY` (default `dev-internal-key`).
`MODEL_CLIENT_KIND` keeps `stub`; `bedrock` remains the infra-baseline switch.
