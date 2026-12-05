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

## External job feed: the Ingestion_Entrypoint

The external job feed (spec `external-job-feed`) reads approved company career
pages (Greenhouse, plus a local `fixture` Provider in `APP_ENV=dev`), normalizes
each job through ai-matching-service and puts it in the HL_Admin Review_Queue.
Nothing is published until an HL_Admin approves it.

A run is started by one operator command:

```bash
uv run python -m app.cli run-external-job-ingestion              # every due Enabled Source
uv run python -m app.cli run-external-job-ingestion --source-id <uuid>   # one Source
```

It prints one summary line (run id, outcome, Sources read and the job counts)
and exits with:

| Status | Meaning |
|--------|---------|
| `0` | The run finished. Per-Source failures are recorded on the run's Source_Runs; they do not change the status. |
| `2` | `--source-id` is not a valid id. |
| `3` | Another run holds the external job ingestion advisory lock; nothing was read. |

**Advisory lock.** Every run, whether scheduled, started from this command or
from the HL_Admin "Run now" button (`EXTERNAL_JOB_MANUAL_TRIGGER`), takes one
PostgreSQL advisory lock first. Two runs never overlap. A second scheduled
start exits `3`, and a second "Run now" gets `409 ingestion_in_progress` naming
the active run. A Source is also read at most once every
`EXTERNAL_JOB_MIN_INTERVAL_HOURS`, so starting the command more often than
needed reads nothing new.

**Schedule.** Run it **once a day**. The infra-baseline spec (roadmap spec 12)
only has to schedule this command against the service's image and environment.
This service adds no scheduler, infrastructure file or cloud resource. Locally,
run it by hand. With `JOB_NORMALIZATION_CLIENT_KIND=unavailable` the command
still reads Sources, and every new version waits as Pending until
ai-matching-service is reachable.

Every setting it reads (`EXTERNAL_JOB_*`, `JOB_NORMALIZATION_CLIENT_KIND`,
`AI_MATCHING_SERVICE_BASE_URL`, `AI_MATCHING_CLIENT_TIMEOUT_SECONDS`,
`JOB_NORMALIZATION_INTERNAL_API_KEY`) is documented in `.env.example`.
