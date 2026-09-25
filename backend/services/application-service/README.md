# application-service

Applications and referrals, application lifecycle, tracking, nudges, outcomes
and the application-related timeline for Hasoub Talent Bridge. Independently
runnable FastAPI service.

## Commands

Run from this directory (`backend/services/application-service/`).

```bash
# install / resolve the environment
uv sync

# run the service locally (application-service listens on :8004)
uv run uvicorn app.main:app --reload --port 8004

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
