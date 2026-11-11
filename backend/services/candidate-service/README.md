# candidate-service

Candidate registration and review, lifecycle, profiles, CV metadata, confirmed
CV-derived candidate facts, one-on-one records, the candidate file, notes and
the candidate timeline for Hasoub Talent Bridge. Independently runnable FastAPI
service.

## Commands

Run from this directory (`backend/services/candidate-service/`).

```bash
# install / resolve the environment
uv sync

# run the service locally (candidate-service listens on :8002)
uv run uvicorn app.main:app --reload --port 8002

# Backend Check Chain (a task is done only when all four pass)
uv run ruff check .
uv run ruff format --check .
uv run mypy .
uv run pytest

# apply migrations
uv run alembic upgrade head
```

## One-on-one scheduling (one-on-one-scheduling)

Endpoints (thin routers in `app/api/`; rules in `app/services/scheduling_rules.py`):

| Method and path | Role |
|---|---|
| `POST /admin/candidates/{record_id}/scheduling-requests` | HL_Admin: propose 2 to 5 slots; against a confirmed Meeting this is the reschedule. The response carries `notification_delivered` |
| `GET /admin/candidates/{record_id}/scheduling-requests` | HL_Admin: request history, oldest first |
| `POST /admin/scheduling-requests/{id}/withdraw` | HL_Admin |
| `POST /admin/scheduling-requests/{id}/counter-proposal/accept` / `reject` | HL_Admin |
| `POST /admin/meetings/{id}/outcome` | HL_Admin: approve or decline with an internal write-up |
| `GET /admin/meetings/pending-outcome` | HL_Admin: started Meetings awaiting a write-up |
| `GET /admin/meetings?day=YYYY-MM-DD&utc_offset_minutes=N` | HL_Admin: Meetings starting that day at that UTC offset |
| `GET /candidates/me/scheduling-request` | Candidate: the open request, else the latest |
| `POST /candidates/me/scheduling-requests/{id}/select` / `counter-proposal` | Candidate |
| `POST /candidates/me/meetings/{id}/reschedule-request` | Candidate |
| `POST /meetings/{id}/cancel` | HL_Admin, or the linked Candidate |

Candidate responses use separate `*Self` schemas with no outcome or write-up
field; the write-up lives in its own `meeting_outcome` table, read only on
HL_Admin paths.

**Notifications.** Every scheduling email goes through the shared
Email_Capability, selected by the same `NOTIFIER` setting as the decline email
(`logging` logs the intent only). Recipients are resolved through
identity-service's service-to-service `GET /internal/accounts/{id}/contact`,
authenticated by `IDENTITY_INTERNAL_API_KEY` (must equal identity-service's
value; outside `APP_ENV=dev` the placeholder key refuses to start).

**Reminders.** A Reminder row per party is planned when a Meeting is confirmed
or moved (`meeting_reminder`), due `REMINDER_LEAD_TIME_MINUTES` (default 1440)
before the start. The `ReminderTrigger` selected by `REMINDER_TRIGGER` calls the
dispatcher: `local` ticks at startup and then every
`REMINDER_POLL_INTERVAL_SECONDS` (claiming up to `REMINDER_BATCH_SIZE` rows),
`disabled` dispatches nothing. A Reminder is sent at most once; a cancelled,
completed, moved or started Meeting gets none. A cloud scheduler is a future
configuration switch (infra-baseline); no AWS resource is used.

**Inspecting `.ics` invitations locally.** With `NOTIFIER=email` and
`EMAIL_LOCAL_SINK_MODE=console`, each message is logged with one line per
attachment (`meeting.ics`, `text/calendar`, `method=REQUEST|CANCEL`); the full
bytes are kept in `LocalEmailSink.recorded`. With `EMAIL_LOCAL_SINK_MODE=smtp`
and a local catcher such as Mailpit at `EMAIL_LOCAL_SMTP_URL`, the invitation
arrives as a real attachment you can open in a calendar application.

## Configuration

Every setting the service reads is documented in `.env.example`; copy it to
`.env` and fill in local values. No secrets are committed to the repository.
