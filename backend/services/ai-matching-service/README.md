# ai-matching-service

CV parsing and extraction, embeddings, semantic search, matching and scoring,
CV guidance and AI-assisted candidate search for Hasoub Talent Bridge.
Independently runnable FastAPI service.

AI-extracted candidate facts are derived artifacts; they become canonical only
after they are confirmed and persisted through candidate-service.

## Commands

Run from this directory (`backend/services/ai-matching-service/`).

```bash
# install / resolve the environment
uv sync

# run the service locally (ai-matching-service listens on :8005)
uv run uvicorn app.main:app --reload --port 8005

# Backend Check Chain (a task is done only when all four pass)
uv run ruff check .
uv run ruff format --check .
uv run mypy .
uv run pytest

# apply migrations
uv run alembic upgrade head
```

## Matching and scoring (matching-and-scoring)

Scores, explanations, CV guidance, the recommendation shortlist and admin search,
all computed in the background and read from storage. A page view never calls a
model. Spec: `.kiro/specs/matching-and-scoring/`.

### Routes (behind `/api/ai` in the SPA's origin)

| Route | Who | What |
|---|---|---|
| `GET /matches/me`, `GET /matches/me/jobs/{job_id}` | Candidate | the Candidate's own score, Band and explanation (never the breakdown or a note) |
| `GET /guidance/me`, `GET /guidance/me/jobs/{job_id}` | Candidate | CV tips, general or for one job |
| `GET /admin/jobs/{job_id}/ranking[?band=]` | HL_Admin | candidates ordered by score, with the breakdown |
| `POST /admin/jobs/{job_id}/ranking/recompute` | HL_Admin | 202; marks results Stale and schedules the recompute |
| `POST`, `GET /admin/jobs/{job_id}/shortlist` | HL_Admin | recommend (409 below Recommended until confirmed), list |
| `GET /admin/candidates/{record_id}/matches` | HL_Admin | one candidate's result for every job |
| `POST /admin/search` | HL_Admin | filters and a free-text question over the confirmed pool |
| `POST /internal/profile-events`, `POST /internal/job-events` | other services | C3 and C5, 202, `X-Internal-Key` |

The answer language is `?lang=`, then `Accept-Language`, then English.

### Contracts with the other services

| | From to | What | Guard |
|---|---|---|---|
| C1 | ai-matching to candidate-service | `GET /internal/matching/profiles[/{record_id}]`: confirmed profiles, no contact detail | `X-Internal-Key` |
| C2 | ai-matching to candidate-service | `GET /internal/candidates/{record_id}/ai-notes`: AI-usable notes only (candidate-file-and-admin-notes) | `X-Internal-Credential` |
| C3 | candidate-service to ai-matching | `POST /internal/profile-events`: a CV version was confirmed | `X-Internal-Key` |
| C4 | ai-matching to job-service | the Job_Read_Contract v1: `GET /internal/v1/jobs?status=Open&is_open=true`, `GET /internal/v1/jobs/{id}` (no `updated_since`; adapted to `JobRead`) | `X-Internal-Api-Key` (`JOB_SERVICE_INTERNAL_API_KEY`) |
| C5 | job-service to ai-matching | `POST /internal/job-events`: a job was created, edited or closed | `X-Internal-Key` |
| C6 | ai-matching to candidate-service | `POST /internal/matching/timeline-events`: an override on the candidate's timeline, idempotent | `X-Internal-Key` |

job-service does not send C5 yet; the reconciler compares every open job on each pass, so a job
that was edited, paused, closed or expired is found within one interval either way.

An event only schedules a task. A lost event costs nothing but time: the
reconciler (every `MATCH_RECONCILE_INTERVAL_SECONDS`) finds what changed, re-sends
waiting tasks and, on every 12th pass, what the owners no longer list.

### Local providers, and what replaces them

| Setting | Local value | Replaced by |
|---|---|---|
| `JOB_SOURCE_KIND` | `fixture`: invented jobs from `JOB_FIXTURE_PATH` | `http`: job-service itself (set `JOB_SERVICE_BASE_URL` and `JOB_SERVICE_INTERNAL_API_KEY` = job-service's `JOB_INTERNAL_API_KEY`) |
| `NOTES_SOURCE_KIND` | `none`: no AI-usable notes | `http` with `INTERNAL_AI_NOTES_TOKEN` equal to candidate-service's |
| `EMBEDDING_CLIENT_KIND` | `local`: hashed n-grams, lexical, no network | `bedrock`, in the cloud Environment |
| `MODEL_CLIENT_KIND` | `stub`: deterministic wording | `bedrock`, in the cloud Environment |
| `QUEUE_KIND` | `local`: in-process queue | `sqs`, in the cloud Environment |

With the local values the service makes no call outside localhost. The cloud values are
described in `.kiro/specs/infra-baseline/design.md`.

### Tests

```bash
uv run pytest                 # tests that need a database are skipped without DATABASE_URL
```

CI has no database service, so the `integration`-marked tests run locally only:
start PostgreSQL 17 with pgvector (`docker compose up -d` at the repo root), set
`DATABASE_URL`, run `uv run alembic upgrade head`, then `uv run pytest`.

- **Evaluation set** (`tests/evals/`): invented candidates, jobs, expected Bands and
  Gaps, and questions in English, Arabic and Hebrew, with a printed scoreboard. Run
  it before merging a change to scoring or search:
  `uv run pytest tests/evals -s`. The pair part needs no database.
- **Cross-service flow** (`tests/integration/test_cross_service_flow.py`): a real
  candidate-service and ai-matching-service (and, in one test, the real job-service) over HTTP, each on a throwaway database,
  with a fake identity-service. Opt-in, because it creates databases: set
  `CROSS_SERVICE_ADMIN_URL` to a superuser URL such as
  `postgresql://postgres@localhost:5432/postgres` (and `CROSS_SERVICE_DB_PASSWORD` if
  the service roles' password is not `changeme`), with `uv` on the PATH.

## Help assistant (ai-help-assistant)

An in-app assistant: each signed-in Role asks short questions in English, Arabic
or Hebrew and gets an answer built only from data that Role can already see, plus
help text, with links to the pages it came from. It explains; it never acts.
Spec: `.kiro/specs/ai-help-assistant/`.

### Routes (behind `/api/ai` in the SPA's origin)

| Route | Who | What |
|---|---|---|
| `GET /assistant/status` | any signed-in | `enabled`, `daily_limit`, `question_max_chars`, `remaining_today`; never calls the model |
| `POST /assistant/questions` | any signed-in | `{question, language}` → the Answer, its source links and today's remaining count |

Errors use the service's envelope: `assistant_disabled` (404), `question_empty` and
`question_too_long` (422), `daily_limit_reached` (429, `detail.retry_after` is the
next local midnight), `assistant_unavailable` (503, model failure or timeout),
`dependency_unavailable` (503).

### How an answer is built

1. The gate checks the switch, the length and the daily count (`assistant_usage`).
2. The model routes the Question to topics; topics outside the Asker's Role are dropped.
3. The context builder reads each topic **with the Asker's own token** through the
   other services' public APIs, so it sees exactly what the Asker could open. An
   HL_Admin's question about a Candidate reads the file through
   `GET /admin/candidates/{id}/file`, which records the read in the file-view audit
   log with the admin as actor.
4. The model words the Answer from those facts and the help library
   (`app/data/help/`); grounding keeps only sentences that cite a fact or a help entry, and source
   links are built from the facts' routes, never from model text.
5. One `model_invocation` row is written per model call, with ids only: no
   Question, no Answer, no fact.

Human-only notes never reach this path: no client or projection declares a notes
field, and candidate-service's admin file response is read into a shape that drops
them. Questions and Answers are not stored (`ASSISTANT_KEEP_CONVERSATIONS=false`).

### Settings

| Setting | Local value | What |
|---|---|---|
| `ASSISTANT_ENABLED` | `true` | `false` hides the button and rejects Questions |
| `ASSISTANT_DAILY_LIMIT` | `20` | Questions per account per local day (1 to 500) |
| `ASSISTANT_QUESTION_MAX_CHARS` | `500` | longest Question (20 to 2000) |
| `ASSISTANT_MODEL_TIMEOUT_SECONDS` | `20` | one model call (1 to 60) |
| `ASSISTANT_SOURCE_TIMEOUT_SECONDS` | `5` | one source call; a slow source is left out and the Answer says so |
| `ASSISTANT_KEEP_CONVERSATIONS` | `false` | must stay `false` until task group 6 is built |
| `ASSISTANT_RETENTION_DAYS` | `30` | used only when keeping is on |
| `MODEL_CLIENT_KIND` | `stub` | deterministic routing and wording from `app/data/templates/`; `bedrock` in the cloud Environment |

The peer base URLs (`IDENTITY_`, `CANDIDATE_`, `JOB_`, `APPLICATION_SERVICE_BASE_URL`)
must point at the running services: the Assistant reads them over HTTP.

### Try it locally

With the full local demo running (repository README, "Run the full local demo"),
sign in as any demo account and choose **Ask the assistant** in the header. The stub
answers without any network call: it routes by the keywords of all three languages
and words each fact with a fixed sentence. Example questions per demo account are
in `docs/demo/demo-script.md`, "Flow 5". The stub answers what it can route; an
Question it cannot route to a topic of the Role gets "I can't share that
information.", the same text as a Question about data outside the Role.

### Tests

- `tests/services/test_assistant_*.py`, `tests/api/test_assistant*.py`: the gate,
  routing, projections per Role, grounding, leaks into prompts, logs and
  `model_invocation`, role claims, limits and failures (requirement 9).
- `tests/services/test_assistant_examples.py`: every example Question the Frontend
  offers reaches a topic of its Role.
- End to end, no Human_Only_Note in any Answer and the admin read audited:
  `DATABASE_URL=1 uv run pytest ../../tests/e2e/assistant -m e2e` (see
  `backend/tests/e2e/threads/README.md` for the `*_e2e` databases).

## Configuration

Every setting the service reads is documented in `.env.example`; copy it to
`.env` and fill in local values. No secrets are committed to the repository.

The `vector` (pgvector) extension in the `ai_matching` database is created by
the local Postgres bootstrap, not by this service's migrations.
