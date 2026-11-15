# syntax=docker/dockerfile:1
# Build context is backend/ (not this directory) so the image can vendor the
# shared package that pyproject.toml names as the path source ../../shared.
# From backend/:  docker build -f services/application-service/Dockerfile -t application-service .
# Only shared/ and this service's directory are copied; backend/.dockerignore
# keeps every other service out of the context.
FROM python:3.12-slim AS builder

COPY --from=ghcr.io/astral-sh/uv:0.12 /uv /uvx /bin/

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=0

# The image mirrors the repo layout under /app, so the path source ../../shared
# in pyproject.toml and uv.lock resolves exactly as it does locally.
WORKDIR /app/services/application-service

COPY shared/ /app/shared/

COPY services/application-service/pyproject.toml services/application-service/uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project

COPY services/application-service/ ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev


FROM python:3.12-slim AS runtime

ENV PYTHONUNBUFFERED=1 \
    PATH="/app/services/application-service/.venv/bin:$PATH"

RUN groupadd --system app && useradd --system --gid app --home-dir /app app

COPY --from=builder --chown=app:app /app /app
WORKDIR /app/services/application-service

USER app
EXPOSE 8004

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8004"]
