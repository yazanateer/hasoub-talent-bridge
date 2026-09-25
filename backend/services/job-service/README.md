# job-service

Jobs and referral jobs, job lifecycle and status, referrer job operations and
candidate job browsing for Hasoub Talent Bridge. Independently runnable FastAPI
service.

## Commands

Run from this directory (`backend/services/job-service/`).

```bash
# install / resolve the environment
uv sync

# run the service locally (job-service listens on :8003)
uv run uvicorn app.main:app --reload --port 8003

# Backend Check Chain (a task is done only when all four pass)
uv run ruff check .
uv run ruff format --check .
uv run mypy .
uv run pytest

# apply migrations
uv run alembic upgrade head
```

## Configuration

Every setting the service reads is documented in `.env.example`; copy it to
`.env` and fill in local values. No secrets are committed to the repository.
