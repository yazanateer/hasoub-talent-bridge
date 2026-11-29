# syntax=docker/dockerfile:1.7
# The ai-matching-service Service_Image (infra-baseline 1.2).
#
# Build from backend/, because backend/shared is a path dependency:
#   docker build -f services/ai-matching-service/Dockerfile --build-arg GIT_SHA=$(git rev-parse HEAD) backend
# BuildKit reads services/ai-matching-service/Dockerfile.dockerignore for this build.

FROM python:3.12-slim AS build

COPY --from=ghcr.io/astral-sh/uv:0.13.0 /uv /bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

WORKDIR /srv/backend/services/ai-matching-service

# backend/shared, at the same relative path the lockfile names.
COPY shared /srv/backend/shared

# Dependencies first, so a code change reuses this layer.
COPY services/ai-matching-service/pyproject.toml services/ai-matching-service/uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-editable --no-install-project

COPY services/ai-matching-service/ ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-editable


FROM python:3.12-slim AS runtime

# OCR fallback for scanned CVs: Tesseract with the Hebrew and Arabic packs (tech.md).
RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-heb tesseract-ocr-ara \
    && rm -rf /var/lib/apt/lists/*

RUN useradd --system --uid 10001 --user-group --no-create-home app

WORKDIR /srv/backend/services/ai-matching-service
COPY --from=build --chown=app:app /srv/backend/services/ai-matching-service /srv/backend/services/ai-matching-service

# The commit this image was built from; /health/live reports it (infra-baseline 1.1).
ARG GIT_SHA=local
ENV GIT_SHA=$GIT_SHA \
    PYTHONUNBUFFERED=1 \
    PATH="/srv/backend/services/ai-matching-service/.venv/bin:$PATH"

USER app
EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
