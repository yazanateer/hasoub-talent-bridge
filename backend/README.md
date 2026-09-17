# Hasoub Talent Bridge — Backend

FastAPI service for Hasoub Talent Bridge (HasoubLabs). Python 3.12, SQLAlchemy 2 (async) + asyncpg,
Alembic migrations, managed with [uv](https://docs.astral.sh/uv/).

## Setup

```sh
uv sync
cp .env.example .env
```

Postgres is provided by the root `docker-compose.yml` at
`postgresql://hasoub:hasoub@localhost:5432/hasoub`.

## Run

```sh
uv run uvicorn app.main:app --reload
```

Health check: `GET http://localhost:8000/api/health` -> `{"status": "ok"}`.

## Checks

```sh
uv run ruff check .
uv run ruff format --check .
uv run mypy app tests
uv run pytest
```

Tests do not require a database.

## Migrations

```sh
uv run alembic revision --autogenerate -m "describe change"
uv run alembic upgrade head
```

`alembic/env.py` reads the connection URL from `Settings.database_url` (`DATABASE_URL` in `.env`)
and autogenerates against `app.db.base.Base.metadata`. Import new models in `app/db/base.py` (or a
models module imported from there) so autogenerate can see them.

## Docker

```sh
docker build -t hasoub-api .
docker run --rm -p 8000:8000 -e DATABASE_URL=... hasoub-api
```
