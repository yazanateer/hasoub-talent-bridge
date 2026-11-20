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
| `EMBEDDING_CLIENT_KIND` | `local`: hashed n-grams, lexical, no network | a real embedding model (`infra-baseline`, spec 12) |
| `MODEL_CLIENT_KIND` | `stub`: deterministic wording | Bedrock (`infra-baseline`, spec 12) |
| `QUEUE_KIND` | `local`: in-process queue | SQS (`infra-baseline`) |

With the local values the service makes no call outside localhost.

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

## Configuration

Every setting the service reads is documented in `.env.example`; copy it to
`.env` and fill in local values. No secrets are committed to the repository.

The `vector` (pgvector) extension in the `ai_matching` database is created by
the local Postgres bootstrap, not by this service's migrations.
