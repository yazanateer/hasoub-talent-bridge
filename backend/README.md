# Hasoub Talent Bridge — Backend

Five independently runnable FastAPI services (Python 3.12, SQLAlchemy 2 async +
asyncpg, Alembic, [uv](https://docs.astral.sh/uv/)). Each service owns its code,
tests, migrations, database and Docker image, and is run and checked from its
own directory. Ownership rules: `.kiro/steering/structure.md`.

| Service | Port | Database / role | Owns |
|---------|------|-----------------|------|
| [`identity-service`](services/identity-service/) | 8001 | `identity` / `identity_svc` | user identity, roles, account metadata, Cognito |
| [`candidate-service`](services/candidate-service/) | 8002 | `candidate` / `candidate_svc` | candidates, lifecycle, profiles, CV metadata, one-on-ones, candidate file, notes, timeline |
| [`job-service`](services/job-service/) | 8003 | `job` / `job_svc` | jobs, referral jobs, job lifecycle, referrer job operations, job browsing |
| [`application-service`](services/application-service/) | 8004 | `application` / `application_svc` | applications, referrals, tracking, nudges, outcomes, application timeline |
| [`ai-matching-service`](services/ai-matching-service/) | 8005 | `ai_matching` / `ai_matching_svc` | CV parsing, embeddings, semantic search, matching/scoring, CV guidance |

`shared/` is reserved for cross-cutting technical code; see its README.

## Local development

```sh
# from the repo root: Postgres 17 + pgvector with the five databases and roles
docker compose up -d

# from a service directory, e.g. backend/services/candidate-service/
cp .env.example .env
uv sync
uv run alembic upgrade head
uv run uvicorn app.main:app --reload --port 8002
```

Every service serves `GET /health/live` and `GET /health/ready`. The frontend
dev server reaches them at `/api/<domain>/...` (see `frontend/README.md`).

## Checks (per service, from its directory)

```sh
uv run ruff check .
uv run ruff format --check .
uv run mypy .
uv run pytest
```

Integration tests run only when `DATABASE_URL` is set.
