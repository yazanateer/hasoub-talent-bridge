# Design Document

**Status:** approved (2026-11-27)

## Overview

This design adds Skill_Insights for a Candidate and Community_Insights for HL_Admin to
`ai-matching-service`, which already owns every input they need: the stored Match_Results with
their Gaps, the Job and Candidate snapshots, and the deterministic scorer. It adds no new kind of
AI output and never calls the Model_Client_Interface (requirements 6.1, 3.1).

Key decisions, each with the alternative it replaced:

1. **Built from stored Match_Results, not from a new analysis.** Every Skill_Gap is a Gap that
   `app/services/scorer.py` already wrote into `match_result.explanation`. Re-reading CVs or Jobs
   was rejected: it could disagree with the Gaps the Candidate sees on the matches page.
2. **Band_Lift_Estimate from the stored score breakdown.** The scorer is pure and stores its
   `components` (points per component) on each row. Showing one more skill changes exactly two
   components by a known amount (see "Band_Lift_Estimate"), so the estimate is arithmetic over
   stored values with the scorer's own constants and `band_for`. Re-running `score()` with an
   injected skill was rejected: about 2,500 scorer runs per page view for 500 jobs is too slow for
   NFR 1 and needs the embeddings in memory.
3. **Candidate view computed on read; community view precomputed.** One Candidate has at most one
   row per Open_Job, so aggregating on read is fast and always current. Community_Insights spans
   every Candidate and Job (up to 500,000 rows), so a worker task stores it in a small table and
   the page reads that table. Aggregating community-wide on every page view was rejected for NFR 1.
4. **Small groups are hidden by the server.** A Candidate count below the Small_Group_Threshold
   leaves the service as "under threshold" with no number (4.4), so no client can reveal it.
5. **Course_Links live in `ai-matching-service`** next to the skill vocabulary they are keyed by.
   A separate service was rejected: AGENTS.md allows no new service without an approved
   architecture change, and the links are only read by these two views.
6. **Wording lives in the Frontend's i18n files.** The API returns numbers, skill tokens, Bands and
   Job summaries only; no sentence is generated, so no text can claim acceptance (2.5, 3.2).

## Architecture

```mermaid
graph TD
    FE[Frontend: CandidateSkillInsightsPage, AdminSkillInsightsPage]
    API[ai-matching-service api/insights.py]
    SIS[SkillInsightService]
    LIFT[band_lift pure functions]
    CSS[CommunityStatsService]
    CLS[CourseLinkService]
    W[match_worker: INSIGHTS_REFRESH task]
    R[Reconciler]
    MR[(match_result)]
    JS[(job_snapshot)]
    CS[(candidate_snapshot)]
    ST[(community_skill_stat + insights_run)]
    CL[(course_link + course_link_event)]

    FE --> API
    API --> SIS
    API --> CSS
    API --> CLS
    SIS --> MR
    SIS --> JS
    SIS --> CS
    SIS --> LIFT
    SIS --> CLS
    CSS --> ST
    W --> CSS
    R --> W
    CSS --> MR
    CSS --> JS
    CSS --> CS
    CLS --> CL
```

Everything stays inside `ai-matching-service` and the Frontend. No other service changes, no new
cross-service contract. The snapshots are already filled through the existing typed clients
(`app/clients/candidate.py`, `app/clients/jobs.py`).

## Components and Interfaces

### Band_Lift_Estimate (pure functions)

- **Responsibility:** the Band a stored Match_Result would reach if the Confirmed_Profile showed
  one more skill in practice.
- **Location:** `backend/services/ai-matching-service/app/services/insights/band_lift.py`
- **Interface:**

```python
def requirement_counts(job: JobSnapshot) -> tuple[int, int]:
    """(R, N): distinct required and nice-to-have skills, deduplicated exactly as the scorer does."""

def lifted_band(
    components: Mapping[str, float], severity: GapSeverity, counts: tuple[int, int],
    bands: BandThresholds,
) -> Band | None:
    """The Band with that one Gap shown in practice; None when the inputs cannot give one."""
```

- **Rule:** with `R` required and `N` nice-to-have skills, a `required` Gap shown in practice adds
  `WEIGHT_REQUIRED / R` to `required` and `WEIGHT_EVIDENCE / R` to `evidence`; a `nice_to_have`
  Gap adds `WEIGHT_NICE_TO_HAVE / N` to `nice_to_have`. The new score is
  `max(0, min(100, int(sum(components) + delta + 0.5)))` and the Band is `band_for(score, bands)`.
  "In practice" (work, study, project or volunteering) is the case that earns full credit; it
  matches the advice in 3.2 to add a skill only after real experience.
- **Reuses:** `WEIGHT_*`, `band_for` and the deduplication of `_requirements` from
  `app/services/scorer.py`. `_requirements` becomes public as `requirement_pairs` with no
  behaviour change, so both use one rule (2.3).
- **Returns None when** `components` lacks a key or `R`/`N` is 0 for the Gap's severity (2.4).
- **Known limit:** `components` are stored rounded to two decimals, so a result within 0.02 points
  of rounding at a Band edge can differ from a full re-score. The UI labels the value an estimate
  (2.1); a property test bounds the disagreement to that case.

### SkillInsightService

- **Responsibility:** build one Candidate's Skill_Insights from their own current Match_Results.
- **Location:** `backend/services/ai-matching-service/app/services/insights/candidate.py`
- **Interface:**

```python
class SkillInsightService:
    def __init__(self, db: AsyncSession, bands: BandThresholds, links: CourseLinkService) -> None: ...
    async def for_self(self, *, session: Session) -> SkillInsightsView | NotConfirmed | NotApproved: ...
```

- **Behaviour:** finds the caller's own snapshot exactly as `MatchService._own_snapshot` does
  (by `session.account_identifier`; there is no identifier in the path, 1.8). No confirmed CV →
  `NotConfirmed` (1.6). Lifecycle not `Approved_Active` → `NotApproved` (1.5). Otherwise reads
  `match_result` joined to `job_snapshot` where `status = Open` for that `record_id`, groups the
  Gaps by skill token, counts `required` and `nice_to_have` Jobs (1.2), computes
  `lifted_band` per Gap and Job, attaches Course_Links, and orders by required count, total count,
  then token (1.1).
  Within a skill, Jobs are ordered required first, then by the Candidate's score, highest first.
  `band_lift` is the number of those Jobs whose Band would rise, or None when any of them has no
  estimate, so a partial count is never shown as the whole (2.4). A stored Gap with a severity
  other than `required` or `nice_to_have` is skipped, never guessed at.
- **Depends on:** `match_result`, `job_snapshot`, `candidate_snapshot`, `band_lift`,
  `CourseLinkService`.

### CommunityStatsService

- **Responsibility:** compute and store Community_Insights; serve them with small counts hidden.
- **Location:** `backend/services/ai-matching-service/app/services/insights/community.py`
- **Interface:**

```python
class CommunityStatsService:
    async def refresh(self) -> InsightsRun: ...
    async def read(self, *, session: Session) -> CommunityInsightsView: ...
    async def jobs_for_skill(self, *, session: Session, skill: str) -> list[JobSummary]: ...
```

- **`refresh`:** in one transaction, replaces every `community_skill_stat` row and writes one
  `insights_run` row. Eligible_Candidates are `candidate_snapshot` rows with `eligible = true` and
  `lifecycle_state = Approved_Active`. Per skill token it counts: Open_Jobs listing it in
  `required_skills` and in `nice_to_have_skills`; Eligible_Candidates with a current
  `match_result` for an Open_Job that has it as a `required` Gap, and as any Gap; and
  Eligible_Candidates whose `skills` array contains it (4.1). The rows are the skills Open_Jobs
  ask for, counted per Job by the scorer's `requirement_pairs` (a skill in both lists is
  required); a stored Gap on a skill no Open_Job asks for any more is not counted, and a stored
  Gap with an unknown severity is skipped. Each Candidate counts once per skill. An advisory lock
  keeps two refreshes from interleaving.
- **`read`:** HL_Admin only (4.6). Replaces every Candidate count `c` with `0 < c <
  SMALL_GROUP_THRESHOLD` by `{value: null, below_threshold: true}` before the view is built (4.4).
  Default order: candidates with a `required` Gap, highest first: exact counts at or above the
  threshold, then hidden counts, then 0 (4.2). Hidden counts tie among themselves and fall back
  to the Job counts and the token, never to the hidden value, so the order reveals nothing.
  `updating` is true while an `INSIGHTS_REFRESH` task is queued or processing (6.3). Before the
  first refresh the view is empty with `open_jobs` and `eligible_candidates` 0 and
  `computed_at` null.
- **`jobs_for_skill`:** HL_Admin only. The Open_Jobs whose required or nice-to-have list holds the
  skill by the same `requirement_pairs` rule, ordered by title then id (4.5).
- **Depends on:** the same tables; `Settings.insights_small_group_threshold`.

### Refresh scheduling

- **Location:** `app/models/matching_enums.py` (new `MatchTaskKind.INSIGHTS_REFRESH`),
  `app/worker/match_worker.py`, `app/worker/reconciler.py`, `app/services/tasks.py`.
- **Rule:** after the worker completes a `CANDIDATE_CHANGED`, `JOB_CHANGED` or `PAIR` task it
  enqueues one `INSIGHTS_REFRESH`, unless one is already pending (deduplicated through the existing
  task store). `Reconciler.run_once` enqueues one as well, so a missed trigger heals (6.2, 6.4).
  The worker handles `INSIGHTS_REFRESH` by calling `CommunityStatsService.refresh()`.
  "Completes" means the task finished: `DONE`, or `FAILED` after its last attempt (some of its
  pairs may still have changed); a retry does not schedule one. "Pending" is queued or processing,
  as in the existing one-pending-task rule, so a match task that finishes while a refresh is
  running schedules none, and the next reconcile pass catches that up. If scheduling the refresh
  fails, the error is logged and the finished task stays finished. A failed refresh rolls back,
  so the last counts stay served, and is retried like any task.
- **Alternative rejected:** refreshing inside every match task would rebuild the whole table once
  per Candidate–Job pair.

### CourseLinkService

- **Responsibility:** store, change and remove Course_Links, with an append-only history.
- **Location:** `backend/services/ai-matching-service/app/services/insights/course_links.py`
- **Interface:**

```python
class CourseLinkService:
    async def list_all(self) -> list[CourseLink]: ...
    async def for_skills(self, skills: Collection[str]) -> dict[str, list[CourseLink]]: ...
    async def create(self, *, session: Session, skill: str, title: str, url: str) -> CourseLink: ...
    async def update(self, *, session: Session, link_id: UUID, title: str, url: str) -> CourseLink: ...
    async def remove(self, *, session: Session, link_id: UUID) -> None: ...
```

- **Rules:** HL_Admin only for create, update, remove (5.6). `skill` is normalized with
  `skills.normalize()`; when that returns None the folded token must appear in some Open_Job's
  requirements, else `unknown_skill`. `url` must parse as `https` with a host, no user or password
  part, at most 2,048 characters (5.3). `title` is 1 to 120 characters. At most 3 links per skill.
  Every change writes a `course_link_event` row with actor, action and time (5.5). Reads need no
  cache, so a change shows from the next page view (5.2).

### API

- **Location:** `backend/services/ai-matching-service/app/api/insights.py`, included in
  `app/api/router.py`. Thin routes, as in `app/api/matches.py`.

```python
# Candidate (require_role(Role.CANDIDATE)); the payload goes through self_checked().
GET  /insights/me                          -> SkillInsightsSelf | NotConfirmedOut | NotApprovedOut

# HL_Admin (require_role(Role.HL_ADMIN))
GET    /admin/insights/skills              -> CommunityInsightsOut
GET    /admin/insights/skills/{skill}/jobs -> list[JobSummaryOut]
GET    /admin/insights/course-links        -> list[CourseLinkOut]
POST   /admin/insights/course-links        -> CourseLinkOut          (201)
PUT    /admin/insights/course-links/{id}   -> CourseLinkOut
DELETE /admin/insights/course-links/{id}   -> 204
```

- A Candidate has no route that takes another Candidate's identifier, so 1.8 holds by
  construction; any other role gets the existing `403` from `require_role` (4.6, 5.6).
- Errors reuse `app/api/errors.py` and `ErrorResponse`. The routes carry the `insights` tag, which
  like `matching` answers request validation errors in the envelope.
- `{skill}` is a path parameter that may hold a slash, since tokens such as `ci/cd` exist.
- Request bodies: `CourseLinkIn {skill, title, url}` and `CourseLinkUpdateIn {title, url}`, plain
  strings, so the service names the broken rule. `CourseLinkService.list_all` takes the session
  and checks the role again, like every other service read behind an admin route.

### Frontend

- **Pages:** `frontend/src/pages/CandidateSkillInsightsPage.tsx` at `/candidate/skills`
  (navId `candidate.skills`, access Candidate) and `frontend/src/pages/AdminSkillInsightsPage.tsx`
  at `/admin/skills` (navId `admin.skills`, access HL_Admin), registered in
  `frontend/src/lib/routes/routes.ts`, `frontend/src/lib/nav/navConfig.ts` and `App.tsx` like
  `CandidateMatchesPage`.
- **Components** (one per file in `frontend/src/components/`): `SkillGapList`, `SkillGapRow`
  (expands to its Jobs, each with score, Band and lifted Band, linking to `/candidate/jobs/:jobId`),
  `CourseLinkList`, `CommunitySkillTable` (sortable by any count; hidden counts sort as below the
  threshold), `CourseLinkForm`, `InsightsFreshness` (how many Jobs, when computed, "being updated").
- **Data:** `frontend/src/lib/insights/insightsApi.ts`, `useInsights.ts` (TanStack Query hooks),
  `paths.ts`.
- **Text:** keys under `insights.*` in `frontend/src/i18n/{en,ar,he}.json`. Counts are always
  text; any bar is decoration next to the number (NFR 2). Skill names come from the new labels in
  `skills.json` (see Data Models) and fall back to the token as the Job wrote it (3.3).

## Data Models

```python
# app/schemas/insights.py (Pydantic, the API contract)

class JobLiftOut(_Shape):
    job: JobSummaryOut
    severity: Literal["required", "nice_to_have"]
    score: int
    band: BandOut
    band_if_shown: BandOut | None        # None: estimate not available (2.4)

class CourseLinkOut(_Shape):
    id: UUID
    skill: str
    title: str
    url: HttpUrl

class SkillGapOut(_Shape):
    skill: str                            # canonical token, or the folded name as the Job wrote it
    label: str                            # display name in the request language
    required_jobs: int
    nice_to_have_jobs: int
    band_lift: int | None                 # Jobs whose Band would rise; None if any Job has no estimate
    jobs: list[JobLiftOut]
    course_links: list[CourseLinkOut]

class SkillInsightsSelf(_Shape):
    status: Literal["ok"] = "ok"
    skills: list[SkillGapOut]             # empty list means "no missing skills" (1.7)
    open_jobs: int                        # Open_Jobs the view was built from (1.4)
    computed_at: datetime | None          # newest computed_at among the rows used (1.4)
    updating: bool                        # any row used is Stale (6.3)

class NotApprovedOut(_Shape):
    status: Literal["not_approved"] = "not_approved"

class CountOut(_Shape):
    value: int | None                     # None when below_threshold
    below_threshold: bool = False

class CommunitySkillOut(_Shape):
    skill: str
    label: str
    jobs_required: int
    jobs_nice_to_have: int
    candidates_required_gap: CountOut
    candidates_any_gap: CountOut
    candidates_have: CountOut

class CommunityInsightsOut(_Shape):
    skills: list[CommunitySkillOut]
    open_jobs: int
    eligible_candidates: int
    computed_at: datetime | None
    updating: bool                        # an INSIGHTS_REFRESH is pending (6.3)
    small_group_threshold: int
```

```python
# app/models/insights.py (SQLAlchemy), one Alembic revision

class CommunitySkillStat(Base):           # table community_skill_stat
    skill: str                            # PK, canonical token
    jobs_required: int
    jobs_nice_to_have: int
    candidates_required_gap: int          # exact; hidden only on the way out
    candidates_any_gap: int
    candidates_have: int

class InsightsRun(Base):                  # table insights_run, newest row is current
    id: UUID
    computed_at: datetime
    open_jobs: int
    eligible_candidates: int

class CourseLink(Base):                   # table course_link
    id: UUID
    skill: str                            # indexed; at most 3 rows per skill (service rule)
    title: str                            # 1..120
    url: str                              # https, <= 2048
    created_at: datetime
    updated_at: datetime
    actor_account_identifier: str         # last editor, like updated_at; history keeps all

class CourseLinkEvent(Base):              # table course_link_event, append-only
    id: UUID
    link_id: UUID                         # no FK, so history outlives the link
    action: Literal["created", "updated", "removed"]
    skill: str
    title: str
    url: str
    actor_account_identifier: str
    created_at: datetime
```

`CourseLinkEvent` rejects ORM updates and deletes with the same listener pattern as
`OverrideLog` in `app/models/shortlist.py`. The `match_task_kind` enum gains
`insights_refresh` in the same revision.

`app/data/skills.json` gains an optional `labels` block, `{"python": {"en": "Python", "ar":
"بايثون", "he": "פייתון"}, ...}`, read by a new `skills.label(token, lang) -> str` that falls back
to the token. It is display only: matching ignores it, so no score changes.

New setting `INSIGHTS_SMALL_GROUP_THRESHOLD` (default 5) in `app/core/config.py` and
`.env.example`.

## Sequence / Data Flow

```mermaid
sequenceDiagram
    participant C as Candidate (Frontend)
    participant A as api/insights.py
    participant S as SkillInsightService
    participant D as Postgres
    C->>A: GET /insights/me
    A->>S: for_self(session)
    S->>D: own candidate_snapshot
    alt no confirmed CV / not Approved_Active
        S-->>A: NotConfirmed / NotApproved
    else eligible
        S->>D: own match_result rows for Open jobs + job_snapshot
        S->>S: group Gaps, counts, lifted_band, order
        S->>D: course_link for those skills
        S-->>A: SkillInsightsView
    end
    A-->>C: self_checked(payload)
```

The community path is the same shape with `CommunityStatsService.read()` over
`community_skill_stat`, which the worker refreshes after match recomputes.

## Error Handling

| Situation | Detection | Response | Requirement |
|-----------|-----------|----------|-------------|
| Candidate not Approved_Active | snapshot lifecycle | `200 {status: "not_approved"}`, page explains review | 1.5 |
| No confirmed CV | `facts_version_id` is null | `200 {status: "cv_not_confirmed"}`, page links to CV review | 1.6 |
| No Gap at all | empty grouping | `200` with `skills: []`, page shows "no missing skills" | 1.7 |
| Another Candidate's data | no such route; own snapshot only | nothing to request; other roles `403` | 1.8, 6.6 |
| Estimate not computable | `lifted_band` returns None | `band_if_shown: null`, `band_lift: null`, counts still shown | 2.4 |
| Some rows Stale | `match_result.stale` | data shown with `updating: true` | 6.3 |
| Community refresh pending or failed | pending task / last `insights_run` | last stored stats with `updating: true`; failure logged, retried by reconciler | 6.2, 6.3 |
| Non-admin on admin routes | `require_role` | `403 forbidden`, no body data | 4.6, 5.6 |
| Bad course link address | URL validation | `422 invalid_course_url`, `detail.reason` one of `not_https`, `no_host`, `has_user_info`, `too_long`, `malformed` | 5.3 |
| Unknown skill for a link | normalize and Open_Job check | `422 unknown_skill` | 5.1 |
| Empty or long course link title | title check | `422 validation_error`, field `title` | 5.1 |
| Fourth link for a skill | count check | `409 too_many_course_links` | 5.1 |
| Link not found | lookup | `404 not_found` | 5.2 |

## Testing Strategy

- **Unit (no database):**
  - `band_lift`: required and nice-to-have deltas, clamping at 100, Band edges, `None` for missing
    keys or zero counts (2.1, 2.3, 2.4). A property test: for random scorer inputs, adding the skill
    in practice and re-running `score()` gives the same Band as `lifted_band`, except within 0.02
    points of a rounding edge.
  - Grouping and ordering of Gaps, required and nice-to-have split, ties by name (1.1, 1.2).
  - Small-group hiding: 0 shown as 0, 1 to 4 hidden, 5 shown; the exact value is absent from the
    serialized payload (4.4).
  - Course link validation: `http`, missing host, user-info, too long, title length, fourth link
    (5.3).
  - `skills.label` fallbacks (3.3); unknown names are never merged (3.4, 3.5).
  - `self_checked` on `SkillInsightsSelf` (6.6).
- **Integration (Postgres, marked, skipped without `DATABASE_URL`):**
  - `/insights/me` for an eligible Candidate with seeded Jobs and Match_Results: counts, Job lists,
    lifted Bands, Course_Links; a closed Job drops out (1.1 to 1.4, 2.2, 6.4).
  - Not approved, no CV, no Gaps (1.5 to 1.7). Two Candidates: neither payload mentions the other
    (1.8, 6.6).
  - `refresh()` counts against a hand-computed fixture; only Eligible_Candidates count (4.1).
  - Admin routes refuse Candidate and Referrer sessions (4.6, 5.6); the jobs-for-skill list
    (4.5); course link create, update, remove with `course_link_event` rows and no update or delete
    on events (5.1, 5.2, 5.5).
  - The worker enqueues one `INSIGHTS_REFRESH` after match tasks and none while one is pending;
    the reconciler enqueues one (6.2).
  - A spy Model_Client_Interface records zero calls across every insights route (6.1).
  - Human_Only_Notes: the insights code reads no notes table or client; a test asserts the module
    imports nothing from `app/clients/notes.py` (6.5).
  - Performance: 1,000 Candidates and 500 Jobs seeded; `/insights/me` under 2 s and
    `/admin/insights/skills` under 3 s on a development laptop (NFR 1). The 500,000 stored
    results are generated inside Postgres, then one refresh runs. Generating them takes far
    longer than the checks, so the test is marked `performance` and runs only with
    `RUN_PERFORMANCE_TESTS=1` (`uv run pytest -m performance -s`), not on every CI run.
- **Frontend (Vitest):** pages render the four candidate states and the admin table; hidden
  counts show the "under 5" text; sorting; course link form errors; every count is text; a test
  over `insights.*` in all three languages fails if a string promises acceptance, an interview, a
  referral or a hire, or tells the Candidate to add a skill without experience (2.5, 3.2, 3.3).
  RTL snapshot in Arabic and Hebrew; layout at 360 px (NFR 2).
- **Manual:** run in Local_Mode with the demo seed and check both pages in Arabic on a phone
  width (NFR 2, NFR 3).
- **Demo seed** (`backend/demo`, public contracts only): the demo CV shows every skill of the
  HL demo Job, so the referral demo Job asks for Kubernetes and AWS (and Terraform as a plus),
  which gives demo Candidates real gaps. The seed adds two example Course_Links for those skills
  through `POST /admin/insights/course-links`. No public route runs a refresh, so the seed waits
  for the one the match worker schedules after the seed's match tasks, and asks for a ranking
  recompute once if none has run within the wait.

## Requirements Traceability

| Requirement | Design element(s) |
|-------------|-------------------|
| 1.1 | SkillInsightService grouping and order; SkillGapList |
| 1.2 | SkillGapOut `required_jobs`, `nice_to_have_jobs` |
| 1.3 | SkillGapOut `jobs`; SkillGapRow links to job detail |
| 1.4 | SkillInsightsSelf `open_jobs`, `computed_at`; InsightsFreshness |
| 1.5 | NotApprovedOut; Error Handling |
| 1.6 | NotConfirmedOut; Error Handling |
| 1.7 | empty `skills`; page empty state |
| 1.8 | own-snapshot lookup, no identifier in path; `self_checked` |
| 2.1 | `band_lift`; "estimate" label in i18n |
| 2.2 | JobLiftOut `band`, `band_if_shown` |
| 2.3 | `lifted_band` reuses scorer weights, `band_for`, `requirement_pairs` |
| 2.4 | `lifted_band` returns None; `band_if_shown: null` |
| 2.5 | wording only in i18n; forbidden-phrase test |
| 2.6 | no blocking UI; apply flow untouched |
| 3.1 | built from `match_result.explanation` Gaps only |
| 3.2 | i18n wording; forbidden-phrase test |
| 3.3 | `insights.*` in en, ar, he; `skills.label` with token fallback |
| 3.4 | unknown tokens kept as written, never merged |
| 3.5 | merging only through `skills.json` aliases (`normalize`) |
| 4.1 | CommunityStatsService.refresh; CommunitySkillOut |
| 4.2 | default order in `read`; CommunitySkillTable sorting |
| 4.3 | counts only; no per-Candidate field in any schema |
| 4.4 | CountOut hiding in `read`; `INSIGHTS_SMALL_GROUP_THRESHOLD` |
| 4.5 | `/admin/insights/skills/{skill}/jobs`; Candidate counts not links |
| 4.6 | `require_role(Role.HL_ADMIN)` |
| 4.7 | CommunityInsightsOut `open_jobs`, `eligible_candidates`, `computed_at` |
| 5.1 | CourseLinkService.create; links attached in SkillGapOut |
| 5.2 | update/remove, no cache |
| 5.3 | URL validation, `422 invalid_course_url` |
| 5.4 | empty `course_links`; no suggestion source exists |
| 5.5 | `course_link_event` append-only |
| 5.6 | `require_role(Role.HL_ADMIN)` on write routes |
| 6.1 | read paths touch only tables; spy model client test |
| 6.2 | INSIGHTS_REFRESH after match tasks; candidate view on read |
| 6.3 | `updating` flags |
| 6.4 | Open-status filters; refresh drops closed Jobs |
| 6.5 | no notes input; import test |
| 6.6 | own rows only; no community data in the Candidate payload |
| NFR 1 | on-read candidate view; precomputed community table; performance test |
| NFR 2 | text counts, RTL and 360 px tests |
| NFR 3 | Local_Mode; no new external dependency |
