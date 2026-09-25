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

## Configuration

Every setting the service reads is documented in `.env.example`; copy it to
`.env` and fill in local values. No secrets are committed to the repository.

The `vector` (pgvector) extension in the `ai_matching` database is created by
the local Postgres bootstrap, not by this service's migrations.
